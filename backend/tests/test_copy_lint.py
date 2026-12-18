"""금칙어·위치 lint(E2): 코퍼스 recall 100%·오검출 0, 해시 예외, 위치 규칙."""

import json
from pathlib import Path

import pytest
from probiofit_backend import copy_lint
from probiofit_backend.copy_lint import check_allowlist, lint_kb, lint_text, sha256_text

ROOT = Path(__file__).resolve().parents[2]
CORPUS = json.loads((ROOT / "kb/lint/corpus.json").read_text(encoding="utf-8"))
FIXTURES = Path(__file__).parent / "fixtures"


def _rules(entry):
    return {rid for rid, _ in lint_text(entry["text"], entry.get("section", "general"))}


def test_corpus_size():
    assert len(CORPUS["should_flag"]) >= 30 and len(CORPUS["should_pass"]) >= 30
    flagged_rules = {e["rule"] for e in CORPUS["should_flag"]}
    assert flagged_rules == {
        r["id"]
        for r in json.loads((ROOT / "kb/lint/rules.json").read_text(encoding="utf-8"))["rules"]
    }  # 규칙마다 사례


def test_corpus_recall_100():
    missed = [e for e in CORPUS["should_flag"] if e["rule"] not in _rules(e)]
    assert missed == []


def test_corpus_no_false_positive():
    hits = [(e["text"], _rules(e)) for e in CORPUS["should_pass"] if _rules(e)]
    assert hits == []


def test_position_rule_only_in_product_section():
    assert lint_text("혈당케어 프로바이오틱스") == []
    assert [r for r, _ in lint_text("혈당케어 프로바이오틱스", "product")] == ["position"]
    # 제품 섹션에도 일반 규칙은 그대로
    assert "efficacy" in {r for r, _ in lint_text("특효 유산균", "product")}


def _kb_with(path, text):
    section, field = path.split("[].")
    return {section: [{field: text}]}


@pytest.mark.parametrize("case", CORPUS["allowlisted"], ids=lambda c: c["kind"])
def test_allowlist_hash_and_path_must_match(case):
    path, text = case["path"], case["text"]
    entry = {"sha256": sha256_text(text), "path": path, "kind": case["kind"], "note": "테스트"}
    assert check_allowlist([entry]) == []
    allow = {(path, entry["sha256"])}
    assert lint_kb(_kb_with(path, text), set())  # 예외 없으면 걸림
    assert lint_kb(_kb_with(path, text), allow) == []
    assert lint_kb(_kb_with(path, text + " "), allow)  # 한 글자만 달라도 걸림
    assert lint_kb(_kb_with("strains[].display_name", text), allow)  # 다른 경로


def test_product_section_cannot_be_allowlisted():
    text = "혈당케어 프로바이오틱스"
    kb = {"products": [{"name": text}]}
    errs = lint_kb(kb, {("products[].name", sha256_text(text))})
    assert len(errs) == 1 and "position" in errs[0] and sha256_text(text) in errs[0]
    bad = {
        "sha256": sha256_text(text),
        "path": "products[].name",
        "kind": "disclaimer",
        "note": "x",
    }
    assert "예외 불가" in check_allowlist([bad])[0]


@pytest.mark.parametrize(
    "entry,msg",
    [
        (
            {"sha256": "0" * 64, "path": "warnings[].text", "kind": "approval_raw", "note": "x"},
            "approvals[].",
        ),
        (
            {"sha256": "0" * 64, "path": "warnings[].text", "kind": "disclaimer", "note": " "},
            "note",
        ),
        (
            {"sha256": "A" * 64, "path": "warnings[].text", "kind": "disclaimer", "note": "x"},
            "sha256",
        ),
        ({"sha256": "0" * 64, "path": "warnings[].text", "kind": "other", "note": "x"}, "kind"),
    ],
)
def test_bad_allowlist_entries_rejected(entry, msg):
    assert msg in check_allowlist([entry])[0]


def test_url_fields_skipped_and_paths_reported():
    kb = {
        "warnings": [{"text": "괜찮은 문구", "citation": {"url": "https://x/100%25"}}],
        "strains": [{"display_name": "감기 예방 연구 대상자"}],
    }
    errs = lint_kb(kb, set())
    assert len(errs) == 1 and errs[0].startswith("금칙어 strains[].display_name: diagnosis")


def test_repo_allowlist_valid_and_kbs_clean():
    allow = copy_lint.load_allowlist()
    for rel in ("kb/examples/valid/minimal.kb.json", "engine/golden/kb.json"):
        kb = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        assert lint_kb(kb, allow) == [], rel
    kb = json.loads((FIXTURES / "publish_filter_kb.json").read_text(encoding="utf-8"))
    assert lint_kb(kb, allow) == []


def test_cli(tmp_path, capsys):
    good = ROOT / "engine/golden/kb.json"
    assert copy_lint.main([str(good)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"warnings": [{"text": "AI 약사 상담"}]}), encoding="utf-8")
    assert copy_lint.main([str(bad)]) == 1
    assert "virtual_expert" in capsys.readouterr().err
    assert copy_lint.main([str(tmp_path / "none.json")]) == 1


@pytest.mark.parametrize(
    "rule",
    [
        {"id": "x", "name": "x", "terms": ["a"], "then": ["b"]},  # window 없음
        {"id": "x", "name": "x", "terms": ["a"], "window": 5},  # then 없음
        {"id": "x", "name": "x", "terms": ["a"], "then": ["b"], "window": "5"},
        {"id": "x", "name": "x", "terms": []},
        {"id": "x", "name": "x", "terms": ["a"], "not_after": "]-^"},  # 문자 클래스 깨짐
        {"id": "x", "name": "x", "terms": ["a"], "section": "products"},
        {"id": "x", "name": "x", "terms": ["a"], "unknown": 1},
    ],
)
def test_bad_rule_shapes_rejected(rule):
    data = {"particles": "을를", "rules": [rule]}
    assert copy_lint.check_rules(data)
    with pytest.raises(ValueError):
        copy_lint.compile_rules(data)


def test_repo_rules_valid_and_section_of():
    data = json.loads((ROOT / "kb/lint/rules.json").read_text(encoding="utf-8"))
    assert copy_lint.check_rules(data) == []
    assert copy_lint.section_of("products.name") == "product"
    assert copy_lint.section_of("product_strain_links[].matched_source_string") == "product"
    assert copy_lint.section_of("warnings[].text") == "general"
    bad = {"sha256": "0" * 64, "path": "products.name", "kind": "disclaimer", "note": "x"}
    assert "예외 불가" in check_allowlist([bad])[0]
