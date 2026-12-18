import copy
import json
import random
from collections.abc import Callable
from typing import Any

import pytest
from probiofit_backend import kb_validate as kv

EXAMPLES = kv.REPO_ROOT / "kb" / "examples"
VALIDATOR = kv.load_validator()


def _valid() -> dict[str, Any]:
    return json.loads((EXAMPLES / "valid" / "minimal.kb.json").read_text(encoding="utf-8"))


def _errors(kb: dict[str, Any]) -> list[str]:
    return kv.validate_bytes(json.dumps(kb, ensure_ascii=False).encode("utf-8"), VALIDATOR)


def _with_products(kb: dict[str, Any]) -> dict[str, Any]:
    kb["feature_product_match"] = True
    kb["products"] = [
        {
            "report_no": "2020001234567",
            "name": "예시 제품",
            "company": "예시 회사",
            "chng_dt": "2026-11-01",
            "strain_id_token_present": True,
        }
    ]
    kb["product_strain_links"] = [
        {
            "product_id": "2020001234567",
            "strain_id": "lrh-gg",
            "match_level": "L1",
            "publishable": True,
            "source": "C003_token",
            "status": "approved",
        }
    ]
    return kb


@pytest.mark.parametrize("path", sorted((EXAMPLES / "valid").glob("*.json")), ids=lambda p: p.name)
def test_valid_examples_pass(path):
    assert kv.validate_file(path, VALIDATOR) == []


@pytest.mark.parametrize(
    "path", sorted((EXAMPLES / "invalid").glob("*.json")), ids=lambda p: p.name
)
def test_invalid_examples_fail(path):
    assert kv.validate_file(path, VALIDATOR) != []


def test_product_on_build_passes():
    assert _errors(_with_products(_valid())) == []


def test_verified_strain_without_domains_warns_not_fails():
    kb = _valid()
    kb["strains"][0]["kb_status"] = "verified"
    for a in kb["approvals"]:
        a.pop("domains", None)
    assert _errors(kb) == []
    assert any(kb["strains"][0]["id"] in w for w in kv.soft_warnings(kb))
    kb["approvals"][0]["domains"] = ["D1"]
    assert not any(kb["strains"][0]["id"] in w for w in kv.soft_warnings(kb))


def _set(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(kb: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        node: Any = kb
        for key in parents:
            node = node[int(key)] if key.isdigit() else node[key]
        node[int(last) if last.isdigit() else last] = value

    return mutate


def _drop(path: str) -> Callable[[dict[str, Any]], None]:
    def mutate(kb: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        node: Any = kb
        for key in parents:
            node = node[int(key)] if key.isdigit() else node[key]
        del node[last]

    return mutate


def _dup(collection: str) -> Callable[[dict[str, Any]], None]:
    return lambda kb: kb[collection].append(copy.deepcopy(kb[collection][0]))


SCHEMA_CASES = {
    "missing top-level kb_version": _drop("kb_version"),
    "missing strain species": _drop("strains.0.species"),
    "missing warning citation": _drop("warnings.0.citation"),
    "unknown top-level key": _set("extra", 1),
    "backend-only source_ref leaked": _set("warnings.0.source_ref", "S6-12"),
    "DUR citation type": _set("warnings.0.citation.type", "dur"),
    "unknown rule_id": _set("warnings.0.rule_id", "HS-6"),
    "http citation url": _set("warnings.0.citation.url", "http://example.org"),
    "products in OFF build": _set("products", []),
    "bad schema_version": _set("schema_version", "2"),
    "old schema_version": _set("schema_version", "0"),
    "bad approval domain": _set("approvals.0.domains", ["D5"]),
    "rubric_version leaked": _set("rubric_version", "1.1"),
    "grades leaked": _set("grades", []),
    "publications leaked": _set("publications", []),
    "evidence_links leaked": _set("evidence_links", []),
}


@pytest.mark.parametrize("mutate", SCHEMA_CASES.values(), ids=SCHEMA_CASES.keys())
def test_schema_rejects(mutate):
    kb = _valid()
    mutate(kb)
    errs = _errors(kb)
    assert errs and all(e.startswith("schema ") for e in errs), errs


PRODUCT_CASES = {
    "L3 link": _set("product_strain_links.0.match_level", "L3"),
    "pending link": _set("product_strain_links.0.status", "pending"),
    "unpublishable link": _set("product_strain_links.0.publishable", False),
    "L1 from trgm": _set("product_strain_links.0.source", "trgm_candidate"),
    "manual without url": _set("product_strain_links.0.source", "manual"),
    "ON build without links": _drop("product_strain_links"),
}


@pytest.mark.parametrize("mutate", PRODUCT_CASES.values(), ids=PRODUCT_CASES.keys())
def test_schema_rejects_product_rules(mutate):
    kb = _with_products(_valid())
    mutate(kb)
    assert _errors(kb) != []


SEMANTIC_CASES = {
    "duplicate strain": (_dup("strains"), "duplicate strains.id"),
    "dangling approval": (_set("approvals.0.strain_ids", ["nope"]), "unknown strain_id nope"),
    "missing HS-5": (
        lambda kb: kb.update(warnings=[w for w in kb["warnings"] if w["rule_id"] != "HS-5"]),
        "no warning for rule_id HS-5",
    ),
}


@pytest.mark.parametrize("case", SEMANTIC_CASES.values(), ids=SEMANTIC_CASES.keys())
def test_semantic_rejects(case):
    mutate, expected = case
    kb = _valid()
    mutate(kb)
    errs = _errors(kb)
    assert any(expected in e for e in errs), errs


def test_dangling_product_refs():
    kb = _with_products(_valid())
    kb["product_strain_links"][0]["product_id"] = "000000"
    assert any("unknown product_id 000000" in e for e in _errors(kb))


def test_gzip_budget():
    assert kv.size_errors(b"{}") == []
    big = random.Random(0).randbytes(kv.GZIP_BUDGET_BYTES + 1024)  # 압축되지 않는 바이트
    assert kv.size_errors(big) != []


def test_parse_error():
    assert kv.validate_bytes(b"{not json", VALIDATOR)[0].startswith("parse:")


def test_cli_exit_codes(capsys):
    assert kv.main([str(EXAMPLES / "valid" / "minimal.kb.json")]) == 0
    assert kv.main([str(EXAMPLES / "invalid" / "missing-field.kb.json")]) == 1
    assert "species" in capsys.readouterr().out
