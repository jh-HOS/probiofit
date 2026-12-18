import json
from pathlib import Path

import pytest
from probiofit_backend import kb_budget as kbb
from probiofit_backend import kb_validate as kv

ROOT = kv.REPO_ROOT
KBS = [
    ROOT / "kb" / "examples" / "valid" / "minimal.kb.json",
    ROOT / "engine" / "golden" / "kb.json",
]
VALIDATOR = kv.load_validator()


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", KBS, ids=lambda p: p.name)
def test_examples_within_budget_off_and_on(path):
    errs, sizes = kbb.check(_load(path))
    assert errs == [], sizes


def test_on_form_is_schema_valid_and_has_max_products():
    on = kbb.on_form(_load(KBS[0]))
    assert len(on["products"]) == kbb.MAX_PRODUCTS
    raw = json.dumps(on, ensure_ascii=False).encode("utf-8")
    assert kv.validate_bytes(raw, VALIDATOR) == []


def test_off_form_has_no_product_keys():
    off = kbb.off_form(kbb.on_form(_load(KBS[0])))
    assert not any(k in off for k in kbb.PRODUCT_KEYS)
    assert off["feature_product_match"] is False


def test_on_is_larger_than_off():
    _, s = kbb.check(_load(KBS[0]))
    assert s["on"] > s["off"]


def test_projection_grows_with_target():
    kb = _load(KBS[1])
    assert kbb.project(kb, 80) > kbb.project(kb, 4) > 0


def test_projection_scales_strains_and_approvals_only():
    kb = _load(KBS[0])
    n = len(kb["strains"])
    fixed = {k: v for k, v in kb.items() if k not in kbb.RECORD_KEYS}
    scaled = {k: kb[k] for k in kbb.RECORD_KEYS if k in kb}
    assert kbb.RECORD_KEYS == ("strains", "approvals")
    assert kbb.project(kb, n) == kbb.gzip_size(fixed) + kbb.gzip_size(scaled)


def test_oversized_kb_fails_both_checks():
    kb = _load(KBS[0])
    kb["warnings"][0]["text"] = "x"  # 형태만 유지
    big = dict(kb)
    # 비압축성 큰 구간을 고정 구간에 넣어 예산을 넘긴다
    import random

    rng = random.Random(1)
    big["extra"] = "".join(chr(rng.randrange(0xAC00, 0xD7A4)) for _ in range(200_000))
    errs, _ = kbb.check(big)
    assert any("예산" in e and e.startswith("off") for e in errs)
    assert any("80%" in e for e in errs)


def test_cli_exit_codes(capsys, tmp_path):
    assert kbb.main([str(KBS[0])]) == 0
    assert kbb.main([str(tmp_path / "none.json")]) == 1
    assert "읽기·검사 실패" in capsys.readouterr().out
