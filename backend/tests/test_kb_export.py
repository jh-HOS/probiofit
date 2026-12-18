"""경고 시드(규칙 13개·고정 문구·멱등)와 KB v1 내보내기(스키마 통과·NULL 생략·연결된 verified만)."""

import json
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend import kb_export, seed_warnings
from probiofit_backend.kb_validate import REQUIRED_RULE_IDS

ROWS = seed_warnings.read_seed(seed_warnings.DEFAULT_CSV)
GOLDEN = json.loads(Path("engine/golden/kb.json").read_text(encoding="utf-8"))["warnings"]


def test_real_seed_covers_every_rule_and_matches_golden_texts():
    seed_warnings.validate(ROWS)
    assert {r["rule_id"] for r in ROWS} == REQUIRED_RULE_IDS
    assert {r["id"]: r["text"] for r in ROWS} == {w["id"]: w["text"] for w in GOLDEN}


@pytest.mark.parametrize(
    ("change", "msg"),
    [
        (lambda rs: rs[:-1], "PREG_NOTICE 행 없음"),
        (lambda rs: [*rs, {**rs[0], "id": "w-ag-2"}], "AG 행이 2개"),
        (
            lambda rs: [{**r, "text": "다른 문구"} if r["rule_id"] == "SW-2" else r for r in rs],
            "고정 문구",
        ),
    ],
)
def test_invalid_seed_rejected(change, msg):
    with pytest.raises(seed_warnings.SeedError, match=msg):
        seed_warnings.validate(change(list(ROWS)))


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE approval, strain, warning CASCADE"))
    eng.dispose()


def test_warning_load_is_idempotent(engine):
    with engine.begin() as c:
        first = seed_warnings.load(c, ROWS)
    with engine.begin() as c:
        again = seed_warnings.load(c, ROWS)
        n, url = c.execute(sa.text("SELECT count(*), max(citation_url) FROM warning")).one()
    assert first == {"input": 13, "inserted": 13, "updated": 0}
    assert again == {"input": 13, "inserted": 0, "updated": 13}
    assert (n, url) == (13, None)


def _strain(c, sid, status="verified", desig="X1"):
    c.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, strain_designation, display_name, kb_status) "
            "VALUES (:id, 'Lactobacillus', 'gasseri', :d, :n, :s)"
        ),
        {"id": sid, "d": desig, "n": f"Lactobacillus gasseri {desig}", "s": status},
    )


def _approval(c, aid, strains, fn="배변활동 원활", caution=None, domains=("D1",)):
    c.execute(
        sa.text(
            "INSERT INTO approval (id, type, recognition_no, ingredient_name, function_text_raw, "
            "caution_text_raw, level, source, domains) VALUES (:id, 'individual', NULL, 'name', "
            ":fn, :ca, 'ingredient', 'i0040', :d)"
        ),
        {"id": aid, "fn": fn, "ca": caution, "d": list(domains)},
    )
    for s in strains:
        c.execute(
            sa.text("INSERT INTO approval_strain VALUES (:a, :s, 'test')"), {"a": aid, "s": s}
        )


def test_export_schema_valid_only_linked_verified_strains(engine):
    with engine.begin() as c:
        seed_warnings.load(c, ROWS)
        _strain(c, "s-b")
        _strain(c, "s-a", desig="A1")
        _strain(c, "s-cand", status="candidate", desig="C1")
        _strain(c, "s-unlinked", desig="U1")
        _approval(c, "ind-2", ["s-b", "s-a", "s-cand"], domains=("D3", "D1"))
        _approval(c, "ind-1", ["s-a"], caution="주의")
        _approval(c, "ind-only-cand", ["s-cand"])
    with engine.connect() as c:
        data, errs, notes = kb_export.export(c, "0.1.0", "2026-12-17T18:00:00+09:00")
    assert errs == [] and notes == []
    kb = json.loads(data)
    assert kb["feature_product_match"] is False
    assert "products" not in kb and "product_strain_links" not in kb
    assert [s["id"] for s in kb["strains"]] == ["s-a", "s-b"]
    assert [a["id"] for a in kb["approvals"]] == ["ind-1", "ind-2"]
    ind1, ind2 = kb["approvals"]
    assert ind2["strain_ids"] == ["s-a", "s-b"] and ind2["domains"] == ["D1", "D3"]
    assert "function_text_raw" in ind1 and ind1["caution_text_raw"] == "주의"
    assert "caution_text_raw" not in ind2  # NULL이면 키를 뺀다
    assert ind1["recognition_no"] is None
    assert len(kb["warnings"]) == 13


def test_export_order_is_codepoint_not_db_collation(engine):
    with engine.begin() as c:
        seed_warnings.load(c, ROWS)
        for sid in ("sp-lc-lactis", "sp-l-reuteri"):
            _strain(c, sid, desig=sid[-3:].upper())
        _approval(c, "ind-x", ["sp-lc-lactis", "sp-l-reuteri"])
    with engine.connect() as c:
        data, errs, _ = kb_export.export(c, "0.1.0", "2026-12-17T18:00:00+09:00")
    kb = json.loads(data)
    assert errs == [] and [s["id"] for s in kb["strains"]] == ["sp-l-reuteri", "sp-lc-lactis"]
    assert [w["id"] for w in kb["warnings"]] == sorted(w["id"] for w in kb["warnings"])


def test_export_reports_verified_strain_without_domain_and_fails_on_missing_warnings(engine):
    with engine.begin() as c:
        _strain(c, "s-a")
        _approval(c, "ind-1", ["s-a"], domains=())
    with engine.connect() as c:
        _, errs, _ = kb_export.export(c, "0.1.0", "2026-12-17T18:00:00+09:00")
    assert any("no warning for rule_id" in e for e in errs)  # warning 테이블이 비어 있음
    with engine.begin() as c:
        seed_warnings.load(c, ROWS)
    with engine.connect() as c:
        _, errs, notes = kb_export.export(c, "0.1.0", "2026-12-17T18:00:00+09:00")
    assert errs == [] and len(notes) == 1 and "s-a" in notes[0]
