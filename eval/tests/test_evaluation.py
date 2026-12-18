import json
import subprocess
import sys
from pathlib import Path

import pytest
from probiofit_eval.blind_labeling import adjudicate, prepare_task, submit_review
from probiofit_eval.evaluation import evaluate, wilson_interval
from probiofit_eval.evidence_fields import EvidenceProposal
from probiofit_eval.test_gate import PmidManifest, RunConfig, freeze_baseline, run_test_experiment


def make_gold(pmid: str, *, links: int = 1, disagree: bool = False):
    contexts = {str(i): {"strain": f"s{i}", "domain": "d"} for i in range(links)}
    task = prepare_task({pmid: "test"}, pmid, {"links": contexts})
    labels = EvidenceProposal.model_validate(
        {
            "publication": {
                "design": "rct",
                "n_randomized": 20,
                "population_age_min": 18,
                "population_age_max": 65,
                "population_sex": "both",
                "pregnancy": "unmentioned",
                "sponsor_type": "unknown",
            },
            "links": {
                key: {
                    "strain_specificity": "strain",
                    "outcome_level": "primary",
                    "direction": "benefit",
                }
                for key in contexts
            },
        }
    )
    first = submit_review(task, "A", labels, attest_blind=True)
    other = labels.model_copy()
    if disagree:
        other.publication = labels.publication.model_copy(update={"population_age_max": 60})
    second = submit_review(task, "B", other, attest_blind=True)
    return adjudicate({pmid: "test"}, task, first, second, "R2", labels)


def test_wilson_known_values() -> None:
    assert wilson_interval(20, 20) == pytest.approx([0.8388748419, 1])
    assert wilson_interval(0, 20) == pytest.approx([0, 0.1611251581])
    assert wilson_interval(5, 10) == pytest.approx([0.2365930905, 0.7634069095])
    assert wilson_interval(0, 0) is None


def test_known_field_metrics_and_schema_failure() -> None:
    gold = [make_gold(str(i), disagree=i == 1) for i in range(1, 11)]
    baseline = {record.task.pmid: record.labels for record in gold}
    first = baseline.copy()
    changed = baseline["1"].model_dump()
    changed["publication"].update(
        design="unknown", sponsor_type="independent", population_age_max=60
    )
    first["1"] = changed
    first["2"] = None
    metrics = evaluate(
        gold,
        [first, baseline, baseline],
        bootstrap_samples=40,
        error_annotations={(1, ("1", None, "design")): "insufficient_abstract"},
        labeling_times={"with_suggestion": {"21": 12, "22": 18}, "without_suggestion": {"23": 20}},
    )
    run = metrics["runs"][0]
    assert run["schema_violation_rate"] == 0.1
    fields = run["fields"]["publication"]
    assert fields["population_age"]["human_agreement"] == 0.9
    assert fields["population_age"]["accuracy"] == 0.8
    assert fields["design"]["omissions"] == 1
    assert fields["design"]["accuracy"] == 0.8
    assert fields["design"]["macro_f1"] == pytest.approx(4 / 9)
    assert fields["design"]["confusion_matrix"]["rct"] == {
        "rct": 8,
        "schema_failure": 1,
        "unknown": 1,
    }
    sponsor = fields["sponsor_type"]
    assert sponsor["hallucinations"] == 1
    assert sponsor["hallucination_rate"] == 0.1
    assert metrics["repeat_stability"]["publication"]["design"] == 0.8
    assert metrics["repeat_stability"]["publication"]["pregnancy"] == 0.9
    assert metrics["error_analysis"][0] == {"cause": "insufficient_abstract", "count": 1}
    assert metrics["error_analysis"][-1] == {"cause": "unclassified", "count": 11}
    assert metrics["labeling_time"]["with_suggestion"]["mean_seconds_per_pmid"] == 15
    small = evaluate(gold[:1], [{"1": changed}] * 3, bootstrap_samples=10)
    sponsor = small["runs"][0]["fields"]["publication"]["sponsor_type"]
    assert sponsor["gold_unknown"] == sponsor["hallucinations"] == 1
    assert sponsor["hallucination_rate"] is None


def test_bootstrap_keeps_links_clustered_and_counts_publications_once() -> None:
    first, second = make_gold("1", links=1), make_gold("2", links=9)
    changed = second.labels.model_dump()
    for link in changed["links"].values():
        link.update(strain_specificity="unknown", outcome_level="unknown", direction="unknown")
    run = {"1": first.labels, "2": changed}
    metrics = evaluate([first, second], [run] * 3)
    pooled = metrics["runs"][0]["pooled"]
    assert pooled["publication"]["count"] == 12
    assert pooled["publication"]["accuracy"] == 1
    assert pooled["link"]["accuracy"] == 0.1
    assert pooled["link"]["accuracy_ci95_pmid_bootstrap"] == [0.0, 1.0]
    assert pooled["all"]["accuracy"] == 15 / 42
    assert metrics == evaluate([second, first], [run] * 3)


def test_coverage_and_link_mismatch() -> None:
    gold = make_gold("1", links=0)
    run = {"1": gold.labels}
    with pytest.raises(ValueError, match="cover exactly"):
        evaluate([gold], [run, run, {}])
    report = evaluate([gold], [run] * 3, bootstrap_samples=10)
    assert report["runs"][0]["pooled"]["link"]["accuracy_ci95_pmid_bootstrap"] is None
    with pytest.raises(ValueError, match="wrong field"):
        evaluate([gold], [run] * 3, error_annotations={(1, ("1", None, "design")): "other"})
    with_extra_link = {"1": make_gold("1", links=1).labels}
    bad = evaluate([gold], [with_extra_link] * 3, bootstrap_samples=10)
    assert bad["runs"][0]["schema_violations"] == 1
    assert bad["repeat_stability"]["publication"]["design"] == 0


def test_cli_reads_i3_gold_and_repeat_files(tmp_path: Path) -> None:
    record = make_gold("1")
    gold, predictions = tmp_path / "gold.json", tmp_path / "predictions.json"
    gold.write_text(record.model_dump_json(), encoding="utf-8")
    predictions.write_text(json.dumps({"1": record.labels.model_dump()}), encoding="utf-8")
    manifest = PmidManifest(dev=("2",), test=("1",), few_shot=(), tuned=())
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(manifest.model_dump_json(), encoding="utf-8")
    frozen = tmp_path / "freeze.json"
    config = RunConfig("example", b"prompt", b"{}")
    freeze_baseline(frozen, config, manifest)
    run_files = []
    for repeat in (1, 2, 3):
        run, _ = run_test_experiment(
            frozen, config, manifest, ["1"], lambda *_: None, repeat=repeat
        )
        path = tmp_path / f"run-{repeat}.json"
        path.write_text(json.dumps(run), encoding="utf-8")
        run_files.append(str(path))
    command = [
        sys.executable,
        "-m",
        "probiofit_eval.evaluation",
        "--gold",
        str(gold),
        "--predictions",
        *([str(predictions)] * 3),
        "--manifest",
        str(manifest_file),
        "--freeze",
        str(frozen),
        "--run-records",
        *run_files,
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    metrics = json.loads(result.stdout)
    assert metrics["pmids"] == 1
    assert metrics["exploratory"] is False
    assert metrics["runs"][2]["fields"]["link"]["direction"]["accuracy"] == 1
    command[command.index("--freeze") + 1] = str(tmp_path / "missing-freeze.json")
    command[command.index("--gold") + 1] = str(tmp_path / "missing-gold.json")
    rejected = subprocess.run(command, check=False, capture_output=True, text=True)
    assert rejected.returncode == 2
    assert "freeze is required" in rejected.stderr
    assert rejected.stdout == ""
