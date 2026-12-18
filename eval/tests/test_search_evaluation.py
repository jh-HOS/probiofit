import json
import subprocess
import sys
from pathlib import Path

import pytest
from probiofit_eval.search_evaluation import evaluate_search, render_report

QUERY_A = "a" * 64
QUERY_B = "b" * 64


def reference_links(count: int) -> list[dict[str, str]]:
    sources = ("wgo_seed", "manual", "nih_ods")
    return [{"pmid": str(i + 1), "provenance": sources[i % 3]} for i in range(count)]


def decision(pmid: str, result: str = "exclude", query: str = QUERY_A) -> dict[str, str]:
    return {
        "search_query_hash": query,
        "pmid": pmid,
        "title": "Example title",
        "decision": result,
        "reason": "Example reason",
    }


def test_known_search_metrics_and_provenance_deduplication() -> None:
    links = reference_links(10) + [
        {"pmid": "1", "provenance": "manual"},
        {"pmid": "1", "provenance": "pubmed_search"},
        {"pmid": "55", "provenance": "pubmed_search"},
    ]
    log = [
        decision("1", "include"),
        decision("2"),
        decision("3"),
        decision("55", "include"),
        decision("1", query=QUERY_B),
    ]
    first, second = evaluate_search(links, log)
    assert first.reference_pmids == 10
    assert first.retrieved_reference_pmids == 3
    assert first.recall == 0.3
    assert first.precision == 0.5
    assert first.titles_per_inclusion == 2
    assert second.recall == 0.1
    assert second.precision == 0
    assert second.titles_per_inclusion is None
    report = render_report([first, second])
    assert f"| `{QUERY_A}` | 10 | 3 | 30.00% | 4 | 2 | 50.00% | 2.00 |" in report
    assert evaluate_search(links[::-1], log[::-1]) == [first, second]


def test_small_reference_and_zero_results() -> None:
    metrics = evaluate_search(reference_links(9), [decision("1", "include")])
    assert metrics[0].recall is None
    assert "| 9 | 1 | 판정 불가 |" in render_report(metrics)

    metrics = evaluate_search(reference_links(10), [], query_hashes=[QUERY_A])
    assert metrics[0].recall == 0
    assert metrics[0].precision is None
    assert metrics[0].titles_per_inclusion is None
    assert "| 10 | 0 | 0.00% | 0 | 0 | 판정 불가 | 판정 불가 |" in render_report(metrics)


def test_rejects_duplicate_or_invalid_d16_rows() -> None:
    with pytest.raises(ValueError, match="Duplicate D16"):
        evaluate_search([], [decision("1"), decision("1", "include")])
    with pytest.raises(ValueError, match="Invalid D16"):
        evaluate_search([], [decision("1") | {"abstract": "Excluded payload"}])
    with pytest.raises(ValueError, match="PMID or provenance"):
        evaluate_search([{"pmid": "1", "provenance": "unknown"}], [])


def test_cli_generates_markdown_table(tmp_path: Path) -> None:
    links, log = tmp_path / "links.json", tmp_path / "screening.json"
    links.write_text(json.dumps(reference_links(10)), encoding="utf-8")
    log.write_text(json.dumps([decision("4", "include"), decision("5")]), encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "probiofit_eval.search_evaluation",
            "--evidence-links",
            str(links),
            "--screening-log",
            str(log),
        ],
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    assert "| 검색식 SHA-256 |" in result.stdout
    assert f"| `{QUERY_A}` | 10 | 2 | 20.00% | 2 | 1 | 50.00% | 2.00 |" in result.stdout
    assert "Example title" not in result.stdout
