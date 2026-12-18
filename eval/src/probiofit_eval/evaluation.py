"""Score three offline M02 predictions against adjudicated blind gold."""

import argparse
import json
import math
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from random import Random
from statistics import NormalDist, mean

from pydantic import ValidationError

from probiofit_eval.blind_labeling import GoldRecord, require_links, validate_reviews
from probiofit_eval.evidence_fields import EvidenceProposal
from probiofit_eval.test_gate import PmidManifest, check_test_pmids, validate_scoring_runs

UNKNOWN = "unknown"
SCHEMA_FAILURE = "schema_failure"
CATEGORICAL = {
    "design",
    "population_sex",
    "pregnancy",
    "sponsor_type",
    "strain_specificity",
    "outcome_level",
    "direction",
}
ERROR_CAUSES = (
    "insufficient_abstract",
    "multi_arm_confusion",
    "subgroup_n_confusion",
    "taxonomic_reclassification",
    "other",
)
BOOTSTRAP_SAMPLES = 2000
BOOTSTRAP_SEED = 42
Value = str | int | tuple[int, int]
FieldKey = tuple[str, str | None, str]


@dataclass(frozen=True)
class Observation:
    key: FieldKey
    gold: Value
    reviewer_agreement: bool
    predictions: tuple[Value, ...]


def wilson_interval(correct: int, total: int) -> list[float] | None:
    if not total:
        return None
    z = NormalDist().inv_cdf(0.975)
    rate = correct / total
    weight = 1 + z**2 / total
    center = (rate + z**2 / (2 * total)) / weight
    margin = z * math.sqrt((rate * (1 - rate) + z**2 / (4 * total)) / total) / weight
    return [0.0 if correct == 0 else center - margin, 1.0 if correct == total else center + margin]


def flatten(labels: EvidenceProposal) -> dict[tuple[str | None, str], Value]:
    publication = labels.publication.model_dump()
    lower = publication.pop("population_age_min")
    upper = publication.pop("population_age_max")
    publication["population_age"] = UNKNOWN if lower == UNKNOWN else (lower, upper)
    fields = {(None, name): value for name, value in publication.items()}
    fields.update(
        ((link_id, name), value)
        for link_id, link in labels.links.items()
        for name, value in link.model_dump().items()
    )
    return fields


def _observations(
    gold: Sequence[GoldRecord], prediction_runs: Sequence[Mapping[str, object]]
) -> tuple[list[Observation], list[int]]:
    if len(prediction_runs) != 3:
        raise ValueError("Exactly three prediction runs are required")
    pmids = {record.task.pmid for record in gold}
    if not pmids or len(pmids) != len(gold):
        raise ValueError("Gold must contain at least one PMID and no duplicate PMIDs")
    if any(run.keys() != pmids for run in prediction_runs):
        raise ValueError("Every prediction run must cover exactly the gold PMIDs")

    observations = []
    violations = [0, 0, 0]
    for record in sorted(gold, key=lambda record: record.task.pmid):
        pmid = record.task.pmid
        require_links(record.task, record.labels)
        first, second = record.reviews
        validate_reviews(record.task, first, second, record.adjudicator)
        first_fields, second_fields = flatten(first.labels), flatten(second.labels)

        predicted = []
        for index, run in enumerate(prediction_runs):
            try:
                response = EvidenceProposal.model_validate(run[pmid])
                require_links(record.task, response)
            except ValueError:
                violations[index] += 1
                predicted.append({})
            else:
                predicted.append(flatten(response))
        for (link_id, name), expected in flatten(record.labels).items():
            key = (link_id, name)
            observations.append(
                Observation(
                    (pmid, link_id, name),
                    expected,
                    first_fields[key] == second_fields[key],
                    tuple(run.get(key, SCHEMA_FAILURE) for run in predicted),
                )
            )
    return observations, violations


def _categorical_metrics(rows: Sequence[Observation], repeat: int) -> dict:
    confusion = Counter((row.gold, row.predictions[repeat]) for row in rows)
    labels = sorted({value for pair in confusion for value in pair})
    actual = Counter(row.gold for row in rows)
    predicted = Counter(row.predictions[repeat] for row in rows)
    return {
        "macro_f1": mean(
            2 * confusion[label, label] / (actual[label] + predicted[label])
            for label in labels
            if label != SCHEMA_FAILURE
        ),
        "confusion_matrix": {
            expected: {value: confusion[expected, value] for value in labels}
            for expected in labels
            if expected != SCHEMA_FAILURE
        },
    }


def _field_metrics(name: str, rows: Sequence[Observation], repeat: int) -> dict:
    gold_unknown = sum(row.gold == UNKNOWN for row in rows)
    hallucinations = sum(
        row.gold == UNKNOWN and row.predictions[repeat] not in (UNKNOWN, SCHEMA_FAILURE)
        for row in rows
    )
    omissions = sum(row.gold != UNKNOWN and row.predictions[repeat] == UNKNOWN for row in rows)
    correct = sum(row.gold == row.predictions[repeat] for row in rows)
    count = len(rows)
    result = {
        "count": count,
        "gold_unknown": gold_unknown,
        "hallucinations": hallucinations,
        "hallucination_rate": hallucinations / gold_unknown if gold_unknown >= 10 else None,
        "omissions": omissions,
        "correct": correct,
        "accuracy": correct / count,
        "accuracy_ci95_wilson": wilson_interval(correct, count),
        "human_agreement": sum(row.reviewer_agreement for row in rows) / count,
    }
    if name in CATEGORICAL:
        result.update(_categorical_metrics(rows, repeat))
    return result


def _percentile(ordered: list[float], probability: float) -> float:
    index = probability * (len(ordered) - 1)
    lower = math.floor(index)
    return ordered[lower] + (index - lower) * (ordered[math.ceil(index)] - ordered[lower])


def _pooled(
    rows: Sequence[Observation], pmids: Sequence[str], repeat: int, samples: int, seed: int
) -> dict:
    totals = Counter(row.key[0] for row in rows)
    correct = Counter(row.key[0] for row in rows if row.gold == row.predictions[repeat])
    clusters = [(correct[pmid], totals[pmid]) for pmid in pmids]
    generator = Random(seed)
    rates = []
    if rows:
        for _ in range(samples):
            draw = generator.choices(clusters, k=len(clusters))
            hits, count = map(sum, zip(*draw, strict=True))
            if count:
                rates.append(hits / count)
    rates.sort()
    return {
        "count": len(rows),
        "correct": sum(correct.values()),
        "pmids_with_fields": len(totals),
        "accuracy": sum(correct.values()) / len(rows) if rows else None,
        "accuracy_ci95_pmid_bootstrap": [_percentile(rates, p) for p in (0.025, 0.975)]
        if rates
        else None,
        "bootstrap_draws_used": len(rates),
    }


def _error_table(
    rows: Sequence[Observation], annotations: Mapping[tuple[int, FieldKey], str]
) -> list[dict]:
    errors = {
        (index, row.key)
        for row in rows
        for index, value in enumerate(row.predictions, start=1)
        if value != row.gold
    }
    if annotations.keys() - errors or any(
        cause not in ERROR_CAUSES for cause in annotations.values()
    ):
        raise ValueError("Error annotations must identify a wrong field and a supported cause")
    counts = Counter(annotations.values())
    return [
        *({"cause": cause, "count": counts[cause]} for cause in ERROR_CAUSES),
        {"cause": "unclassified", "count": len(errors) - len(annotations)},
    ]


def _labeling_times(times: Mapping[str, Mapping[str, float]]) -> dict:
    conditions = ("with_suggestion", "without_suggestion")
    if times.keys() - set(conditions):
        raise ValueError("Unknown labeling-time condition")
    result = {}
    for condition in conditions:
        seconds = list(times.get(condition, {}).values())
        if any(
            type(value) not in (int, float) or not math.isfinite(value) or value < 0
            for value in seconds
        ):
            raise ValueError("Labeling times must be finite nonnegative seconds")
        result[condition] = {
            "pmids": len(seconds),
            "mean_seconds_per_pmid": mean(seconds) if seconds else None,
        }
    return result


def evaluate(
    gold: Sequence[GoldRecord],
    prediction_runs: Sequence[Mapping[str, object]],
    *,
    bootstrap_samples: int = BOOTSTRAP_SAMPLES,
    bootstrap_seed: int = BOOTSTRAP_SEED,
    error_annotations: Mapping[tuple[int, FieldKey], str] | None = None,
    labeling_times: Mapping[str, Mapping[str, float]] | None = None,
) -> dict:
    """Return JSON-ready D15 metrics, without predictions or source text."""
    if type(bootstrap_samples) is not int or bootstrap_samples < 1:
        raise ValueError("bootstrap_samples must be a positive integer")
    rows, violations = _observations(gold, prediction_runs)
    pmids = sorted(record.task.pmid for record in gold)
    scopes = {
        "publication": [row for row in rows if row.key[1] is None],
        "link": [row for row in rows if row.key[1] is not None],
    }
    fields = {
        scope: {
            name: [row for row in group if row.key[2] == name]
            for name in sorted({row.key[2] for row in group})
        }
        for scope, group in scopes.items()
    }

    return {
        "pmids": len(pmids),
        "bootstrap": {"samples": bootstrap_samples, "seed": bootstrap_seed},
        "runs": [
            {
                "repeat": index + 1,
                "schema_violations": count,
                "schema_violation_rate": count / len(pmids),
                "fields": {
                    scope: {
                        name: _field_metrics(name, group, index) for name, group in by_field.items()
                    }
                    for scope, by_field in fields.items()
                },
                "pooled": {
                    scope: _pooled(group, pmids, index, bootstrap_samples, bootstrap_seed)
                    for scope, group in (scopes | {"all": rows}).items()
                },
            }
            for index, count in enumerate(violations)
        ],
        "repeat_stability": {
            scope: {
                name: sum(
                    len(set(row.predictions)) == 1 and row.predictions[0] != SCHEMA_FAILURE
                    for row in group
                )
                / len(group)
                for name, group in by_field.items()
            }
            for scope, by_field in fields.items()
        },
        "error_analysis": _error_table(rows, error_annotations or {}),
        "labeling_time": _labeling_times(labeling_times or {}),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, nargs="+", required=True)
    parser.add_argument("--predictions", type=Path, nargs=3, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--run-records", type=Path, nargs=3, required=True)
    parser.add_argument(
        "--errors", type=Path, help="Optional JSON array of manual error annotations"
    )
    parser.add_argument("--labeling-times", type=Path, help="Optional development-set times JSON")
    args = parser.parse_args(argv)

    try:
        manifest = PmidManifest.model_validate_json(args.manifest.read_text(encoding="utf-8-sig"))
        manifest.check_leakage()
        records = [json.loads(path.read_text(encoding="utf-8-sig")) for path in args.run_records]
        validate_scoring_runs(args.freeze, records)
        gold = [
            GoldRecord.model_validate_json(path.read_text(encoding="utf-8-sig"))
            for path in args.gold
        ]
        check_test_pmids(manifest, [record.task.pmid for record in gold])
        predictions = [
            json.loads(path.read_text(encoding="utf-8-sig")) for path in args.predictions
        ]
        annotations = {}
        if args.errors:
            for row in json.loads(args.errors.read_text(encoding="utf-8-sig")):
                key = (row["repeat"], (row["pmid"], row.get("link_id"), row["field"]))
                if key in annotations:
                    raise ValueError("Duplicate error annotation")
                annotations[key] = row["cause"]
        times = (
            json.loads(args.labeling_times.read_text(encoding="utf-8-sig"))
            if args.labeling_times
            else None
        )
        report = evaluate(gold, predictions, error_annotations=annotations, labeling_times=times)
        report["exploratory"] = records[0]["exploratory"]
    except ValidationError:
        print("Invalid blind gold record or PMID manifest.", file=sys.stderr)
        return 2
    except (AttributeError, TypeError, KeyError):
        print("Invalid evaluation input structure.", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
