"""개별인정 approval 시드: id·빈 문구 처리, 최신 행 0·2개 거부, 멱등, 공유 인정번호 연결."""

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend import seed_approvals
from probiofit_backend.ingest_gate import store_raw
from probiofit_backend.seed_approvals import approval_id, build_approvals
from probiofit_backend.seed_strains import DEFAULT_CSV, SeedError, read_rows

ROWS = read_rows(DEFAULT_CSV)


def raw(no, name="Lactobacillus gasseri BNR17", fn="배변활동 원활", caution="-", bssh="가"):
    return {
        "HF_FNCLTY_MTRAL_RCOGN_NO": no,
        "APLC_RAWMTRL_NM": name,
        "FNCLTY_CN": fn,
        "IFTKN_ATNT_MATR_CN": caution,
        "BSSH_NM": bssh,
    }


def test_id_matches_check_regex():
    import re

    for r in ROWS:
        for no in r["recognition_nos"]:
            assert re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", approval_id(no))
    assert approval_id("2022-16") == "ind-2022-16"


def test_blank_text_becomes_null_and_no_domain():
    rows = [{"id": "x", "recognition_nos": ["1-1", "1-2"]}]
    latest = [
        raw("1-1", fn="-", caution="주의"),
        raw("1-2", fn="장 건강, 배변활동", caution=" "),
    ]
    a = {x["no"]: x for x in build_approvals(rows, latest)}
    assert (a["1-1"]["fn"], a["1-1"]["caution"], a["1-1"]["domains"]) == (None, "주의", [])
    assert a["1-2"]["caution"] is None
    assert a["1-2"]["domains"] == ["D1"]


@pytest.mark.parametrize(("latest", "msg"), [([], "0개"), ([raw("1-1"), raw("1-1")], "2개")])
def test_zero_or_many_latest_rows_rejected(latest, msg):
    with pytest.raises(SeedError, match=msg):
        build_approvals([{"id": "x", "recognition_nos": ["1-1"]}], latest)


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE approval, strain, raw_record CASCADE"))
    eng.dispose()


def _strain(c, sid, designation):
    c.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, strain_designation, display_name) "
            "VALUES (:id, 'Lactobacillus', 'gasseri', :d, :n) ON CONFLICT DO NOTHING"
        ),
        {"id": sid, "d": designation, "n": f"Lactobacillus gasseri {designation}"},
    )


def test_load_idempotent_shared_no_links_both_and_reports_no_domain(engine):
    rows = [
        {"id": "a1", "recognition_nos": ["9-1", "9-2"]},
        {"id": "a2", "recognition_nos": ["9-1"]},
    ]
    with engine.begin() as c:
        _strain(c, "a1", "A1")
        _strain(c, "a2", "A2")
        store_raw(c, "S4", "9-1", raw("9-1"))
        store_raw(c, "S4", "9-2", raw("9-2", fn="-"))
    with engine.begin() as c:
        first = seed_approvals.load(c, rows)
    with engine.begin() as c:
        again = seed_approvals.load(c, rows)
        n = c.execute(sa.text("SELECT count(*) FROM approval_strain")).scalar_one()
        shared = (
            c.execute(
                sa.text(
                    "SELECT strain_id FROM approval_strain WHERE approval_id = 'ind-9-1' ORDER BY 1"
                )
            )
            .scalars()
            .all()
        )
        row = c.execute(sa.text("SELECT * FROM approval WHERE id = 'ind-9-2'")).mappings().one()
    assert (
        first
        == again
        == {
            "approvals": 2,
            "links": 3,
            "stale_links_removed": 0,
            "strains_without_domain": [],
        }
    )
    assert n == 3 and shared == ["a1", "a2"]
    assert (row["type"], row["level"], row["source"]) == ("individual", "ingredient", "i0040")
    assert row["function_text_raw"] is None and row["domains"] == []
    with engine.begin() as c:  # CSV가 기준: 빠진 연결과 연결 없는 ind-* approval은 지운다
        c.execute(sa.text("INSERT INTO approval_strain VALUES ('ind-9-2', 'a2', 'manual')"))
        out = seed_approvals.load(c, [{"id": "a1", "recognition_nos": ["9-2"]}])
        links = c.execute(
            sa.text("SELECT approval_id, strain_id FROM approval_strain ORDER BY 1, 2")
        ).all()
        gone = c.execute(sa.text("SELECT count(*) FROM approval WHERE id = 'ind-9-1'")).scalar()
    assert out["stale_links_removed"] == 2 and gone == 0
    assert [tuple(x) for x in links] == [("ind-9-2", "a1"), ("ind-9-2", "a2")]


def test_missing_strain_rejected(engine):
    with engine.begin() as c, pytest.raises(SeedError, match="strain에 없는"):
        seed_approvals.load(c, [{"id": "nope", "recognition_nos": ["9-1"]}])
