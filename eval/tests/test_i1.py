import json
from hashlib import sha256
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from probiofit_eval.splits import SPLIT_SEED, assign_splits

PMIDS = [str(i) for i in range(1, 101)]
SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schema"


def test_seed_and_hash_order_are_reproducible() -> None:
    assert SPLIT_SEED == "probiofit-i1-v1:"
    ordered = sorted(PMIDS, key=lambda pmid: sha256(f"probiofit-i1-v1:{pmid}".encode()).digest())
    expected_test = {
        pmid for pmid in ordered if sha256((SPLIT_SEED + pmid).encode()).digest()[0] % 2 == 0
    }
    expected = [pmid for pmid in ordered if pmid in expected_test][:20]
    assignments = assign_splits(PMIDS)
    assert {pmid for pmid, split in assignments.items() if split == "test"} == set(expected)
    assert list(assignments.items()) == list(assign_splits(PMIDS[::-1] + PMIDS).items())


def test_minimum_uses_only_unexposed_pmids() -> None:
    ranked = sorted(PMIDS, key=lambda pmid: sha256((SPLIT_SEED + pmid).encode()).digest())
    odd = [pmid for pmid in ranked if sha256((SPLIT_SEED + pmid).encode()).digest()[0] % 2]
    assignments = assign_splits(odd, llm_exposed=odd[:1], few_shot=odd[1:2], tuned=odd[2:3])
    assert {pmid for pmid, split in assignments.items() if split == "test"} == set(odd[3:23])
    assert set(assign_splits(odd[:3], llm_exposed=odd[:3]).values()) == {"dev"}


def test_blind_membership_stays_fixed() -> None:
    saved = assign_splits(PMIDS[:40])
    updated = assign_splits(PMIDS[40:], blind_assignments=saved)
    assert {pmid: updated[pmid] for pmid in saved} == saved
    assert set(updated[pmid] for pmid in PMIDS[40:]) == {"dev"}
    assert assign_splits(PMIDS, blind_assignments=updated) == updated
    with pytest.raises(ValueError, match="overlap"):
        assign_splits([], blind_assignments={"1": "test"}, few_shot=["1"])


def validator(filename: str) -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def test_experiment_record_schema() -> None:
    validate = validator("experiment-run.schema.json")
    record = {
        "run_id": "freeze-1",
        "experiment": "M02",
        "executed_at": "2026-12-11T00:00:00Z",
        "model": "model-version",
        "prompt_sha256": "a" * 64,
        "schema_sha256": "b" * 64,
        "package_versions": {"probiofit-eval": "0.0.0"},
        "split_seed": SPLIT_SEED,
        "repeat": 0,
        "metrics": {},
        "frozen_baseline": True,
        "exploratory": False,
    }
    assert validate.is_valid(record)
    assert not validate.is_valid(record | {"exploratory": True})
    assert not validate.is_valid(record | {"prompt_sha256": None})
    assert not validate.is_valid(record | {"executed_at": "yesterday"})
    assert not validate.is_valid(record | {"predictions": []})
    assert validate.is_valid(
        record
        | {
            "experiment": "M01",
            "model": None,
            "prompt_sha256": None,
            "schema_sha256": None,
            "repeat": 1,
            "frozen_baseline": False,
        }
    )


def test_screening_record_schema() -> None:
    validate = validator("screening-log.schema.json")
    record = {
        "search_query_hash": "a" * 64,
        "pmid": "123",
        "title": "Example title",
        "decision": "exclude",
        "reason": "Outside study scope",
    }
    assert validate.is_valid(record)
    assert not validate.is_valid(record | {"abstract": "Example abstract"})
    assert not validate.is_valid(record | {"pmid": "123\n"})
    assert not validate.is_valid(record | {"reason": ""})
