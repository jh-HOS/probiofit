import json
import subprocess
import sys
from pathlib import Path

import pytest
from probiofit_eval.blind_labeling import adjudicate, prepare_task, submit_review
from probiofit_eval.evidence_fields import EvidenceProposal

ASSIGNMENTS = {"101": "test", "102": "dev"}
CATALOG_ENTRY = {
    "abstract": "private source text",
    "suggestions": {"publication": {"design": "private model output"}},
    "links": {
        "link-a": {"strain": "strain-a", "domain": "domain-a", "proposal": "hidden"},
        "link-b": {"strain": "strain-b", "domain": "domain-b", "direction": "harm"},
    },
}


def labels(n: int) -> dict:
    return {
        "publication": {
            "design": "rct",
            "n_randomized": n,
            "population_age_min": "unknown",
            "population_age_max": "unknown",
            "population_sex": "both",
            "pregnancy": "unmentioned",
            "sponsor_type": "unknown",
        },
        "links": {
            key: {
                "strain_specificity": "strain",
                "outcome_level": "primary",
                "direction": "unknown",
            }
            for key in CATALOG_ENTRY["links"]
        },
    }


def run_cli(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "probiofit_eval.blind_labeling", *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def write_json(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_cli_blind_task_and_preserved_reviews(tmp_path: Path) -> None:
    splits = write_json(tmp_path / "splits.json", ASSIGNMENTS)
    catalog = write_json(tmp_path / "catalog.json", {"101": CATALOG_ENTRY})
    task = tmp_path / "task.json"
    prepared = run_cli(
        "prepare", "--splits", splits, "--catalog", catalog, "--pmid", "101", "--out", task
    )
    assert prepared.returncode == 0, prepared.stderr
    assert prepared.stdout == ""
    assert json.loads(task.read_text()) == {
        "pmid": "101",
        "split": "test",
        "links": {
            "link-a": {"strain": "strain-a", "domain": "domain-a"},
            "link-b": {"strain": "strain-b", "domain": "domain-b"},
        },
    }

    first, second = tmp_path / "a.json", tmp_path / "b.json"
    for reviewer, n, output in (("A", 20, first), ("B", 25, second)):
        entry = write_json(tmp_path / f"labels-{reviewer}.json", labels(n))
        submitted = run_cli(
            "submit",
            "--task",
            task,
            "--reviewer",
            reviewer,
            "--labels",
            entry,
            "--attest-blind",
            "--out",
            output,
        )
        assert submitted.returncode == 0, submitted.stderr

    originals = [path.read_bytes() for path in (first, second)]
    final = write_json(tmp_path / "final.json", labels(30))
    gold = tmp_path / "gold.json"
    command = (
        "adjudicate",
        "--splits",
        splits,
        "--task",
        task,
        "--first",
        first,
        "--second",
        second,
        "--adjudicator",
        "R2",
        "--labels",
        final,
        "--out",
        gold,
    )
    adjudicated = run_cli(*command)
    assert adjudicated.returncode == 0, adjudicated.stderr
    gold_data = json.loads(gold.read_text())
    assert gold_data["labeled_blind"] is True
    assert gold_data["adjudicator"] == "R2"
    assert gold_data["reviews"] == [json.loads(entry) for entry in originals]
    assert gold_data["labels"] == labels(30)
    assert [path.read_bytes() for path in (first, second)] == originals
    initial_gold = gold.read_bytes()
    write_json(final, labels(31))
    assert run_cli(*command).returncode == 2
    assert gold.read_bytes() == initial_gold


@pytest.mark.parametrize("pmid", ["102", "103"])
def test_prepare_rejects_dev_and_unassigned_before_catalog_access(
    tmp_path: Path, pmid: str
) -> None:
    splits = write_json(tmp_path / "splits.json", ASSIGNMENTS)
    task = tmp_path / "task.json"
    result = run_cli(
        "prepare",
        "--splits",
        splits,
        "--catalog",
        tmp_path / "missing.json",
        "--pmid",
        pmid,
        "--out",
        task,
    )
    assert result.returncode == 2
    assert "test split" in result.stderr
    assert not task.exists()


def test_independent_reviews_and_task_binding() -> None:
    task = prepare_task(ASSIGNMENTS, "101", CATALOG_ENTRY)
    fields = EvidenceProposal.model_validate(labels(20))
    with pytest.raises(ValueError, match="attest"):
        submit_review(task, "A", fields, attest_blind=False)
    first = submit_review(task, "A", fields, attest_blind=True)
    duplicate = submit_review(task, " a ", fields, attest_blind=True)
    with pytest.raises(ValueError, match="distinct"):
        adjudicate(ASSIGNMENTS, task, first, duplicate, "R2", fields)
    second = submit_review(task, "B", fields, attest_blind=True)
    with pytest.raises(ValueError, match="separate"):
        adjudicate(ASSIGNMENTS, task, first, second, "b", fields)
    changed_task = prepare_task(
        ASSIGNMENTS,
        "101",
        {"links": CATALOG_ENTRY["links"] | {"link-b": {"strain": "new-b", "domain": "domain-b"}}},
    )
    with pytest.raises(ValueError, match="same task"):
        adjudicate(ASSIGNMENTS, changed_task, first, second, "R2", fields)
    with pytest.raises(ValueError, match="exactly"):
        submit_review(task, "A", fields.model_copy(update={"links": {}}), attest_blind=True)
