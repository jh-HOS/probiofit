"""Generate a per-query M01 evaluation table from evidence links and D16 decisions."""

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from probiofit_eval.records import record_validator

INDEPENDENT = {"wgo_seed", "manual", "nih_ods"}
PROVENANCES = INDEPENDENT | {"pubmed_search"}
MIN_RECALL_REFERENCE = 10


@dataclass(frozen=True)
class SearchMetrics:
    query_hash: str
    reference_pmids: int
    retrieved_reference_pmids: int
    screened_titles: int
    included_pmids: int

    @property
    def recall(self) -> float | None:
        if self.reference_pmids >= MIN_RECALL_REFERENCE:
            return self.retrieved_reference_pmids / self.reference_pmids
        return None

    @property
    def precision(self) -> float | None:
        return self.included_pmids / self.screened_titles if self.screened_titles else None

    @property
    def titles_per_inclusion(self) -> float | None:
        return self.screened_titles / self.included_pmids if self.included_pmids else None


def evaluate_search(
    evidence_links: Iterable[Mapping[str, object]],
    screening_log: Iterable[Mapping[str, object]],
    *,
    query_hashes: Iterable[str] = (),
) -> list[SearchMetrics]:
    """Count distinct reference PMIDs and one complete D16 decision per retrieved PMID."""
    reference = set()
    for index, link in enumerate(evidence_links, 1):
        if not isinstance(link, Mapping):
            raise ValueError(f"Invalid evidence link at row {index}")
        pmid, provenance = link.get("pmid"), link.get("provenance")
        if (
            not isinstance(pmid, str)
            or re.fullmatch(r"[1-9][0-9]*", pmid) is None
            or not isinstance(provenance, str)
            or provenance not in PROVENANCES
        ):
            raise ValueError(f"Invalid evidence link PMID or provenance at row {index}")
        if provenance in INDEPENDENT:
            reference.add(pmid)

    decisions_by_query: dict[str, dict[str, str]] = {}
    for query_hash in query_hashes:
        if re.fullmatch(r"[0-9a-f]{64}", query_hash) is None:
            raise ValueError("Query hashes must contain 64 lowercase hex characters")
        decisions_by_query.setdefault(query_hash, {})
    validator = record_validator("screening-log.schema.json")
    for index, entry in enumerate(screening_log, 1):
        if not validator.is_valid(entry):
            raise ValueError(f"Invalid D16 screening decision at row {index}")
        query_hash, pmid = entry["search_query_hash"], entry["pmid"]
        decisions = decisions_by_query.setdefault(query_hash, {})
        if pmid in decisions:
            raise ValueError(f"Duplicate D16 query and PMID at row {index}")
        decisions[pmid] = entry["decision"]

    return [
        SearchMetrics(
            query_hash=query_hash,
            reference_pmids=len(reference),
            retrieved_reference_pmids=len(reference.intersection(decisions)),
            screened_titles=len(decisions),
            included_pmids=sum(decision == "include" for decision in decisions.values()),
        )
        for query_hash, decisions in sorted(decisions_by_query.items())
    ]


def _ratio(value: float | None, *, percent: bool = False) -> str:
    if value is None:
        return "판정 불가"
    return f"{value:.2%}" if percent else f"{value:.2f}"


def render_report(metrics: Sequence[SearchMetrics]) -> str:
    lines = [
        "| 검색식 SHA-256 | 기준 PMID | 검색된 기준 PMID | 재현율 | 스크리닝 제목 "
        "| 포함 PMID | 정밀도 | 포함 1편당 제목 수 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in metrics:
        lines.append(
            f"| `{row.query_hash}` | {row.reference_pmids} | {row.retrieved_reference_pmids} | "
            f"{_ratio(row.recall, percent=True)} | {row.screened_titles} | {row.included_pmids} | "
            f"{_ratio(row.precision, percent=True)} | {_ratio(row.titles_per_inclusion)} |"
        )
    return "\n".join(lines)


def _read_array(path: Path) -> list:
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError(f"Expected a JSON array in {path.name}")
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-links", type=Path, required=True)
    parser.add_argument("--screening-log", type=Path, required=True)
    parser.add_argument(
        "--query-hash", action="append", default=[], help="Add a query with no rows"
    )
    args = parser.parse_args(argv)
    try:
        metrics = evaluate_search(
            _read_array(args.evidence_links),
            _read_array(args.screening_log),
            query_hashes=args.query_hash,
        )
        if not metrics:
            raise ValueError("No query found. Supply --query-hash for searches with no results")
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(render_report(metrics))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
