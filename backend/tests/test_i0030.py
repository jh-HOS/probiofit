"""I0030 제품 상세 수집(S11): 유산균 행만 적재, 재실행 멱등, C003과 합치기. 모의 API, 실제 DB."""

import re

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend.c003 import collect
from probiofit_backend.foodsafety import FoodSafetyClient
from probiofit_backend.i0030 import is_probiotic
from probiofit_backend.ingest_gate import store_raw

ROWS = [
    {"PRDLST_REPORT_NO": "1", "PRDLST_NM": "락토핏 생유산균", "NTK_MTHD": "1일 1회"},
    {"PRDLST_REPORT_NO": "2", "PRDLST_NM": "홍삼정", "RAWMTRL_NM": "홍삼농축액"},
    {"PRDLST_REPORT_NO": "3", "PRDLST_NM": "장건강", "STDR_STND": "Bifidobacterium 1억 CFU/g"},
]


def fake_api(url: str):
    start, end = map(int, re.search(r"/json/(\d+)/(\d+)", url).groups())
    rows = ROWS[start - 1 : end]
    result = {"CODE": "INFO-000" if rows else "INFO-200"}
    return {"I0030": {"total_count": str(len(ROWS)), "row": rows, "RESULT": result}}


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE raw_record, ingest_run"))
    eng.dispose()


def run(engine):
    client = FoodSafetyClient("k", "I0030", transport=fake_api, sleep=lambda s: None)
    return collect(engine, client, "full", page_size=2, source_id="S11", keep=is_probiotic)


def test_is_probiotic_checks_name_rawmtrl_function_standard():
    assert [is_probiotic(r) for r in ROWS] == [True, False, True]


def test_keeps_probiotic_rows_only_and_rerun_is_idempotent(engine):
    res = run(engine)
    assert (res.status, res.fetched, res.inserted) == ("completed", 3, 2)
    assert run(engine).inserted == 0


def test_product_detail_joins_c003_rawmtrl(engine):
    run(engine)
    with engine.begin() as c:
        store_raw(c, "S3", "1", {"PRDLST_REPORT_NO": "1", "RAWMTRL_NM": "L. rhamnosus GG"})
    with engine.connect() as c:
        rows = c.execute(
            sa.text(
                "SELECT report_no, detail->>'NTK_MTHD', c003_rawmtrl FROM product_detail "
                "ORDER BY report_no"
            )
        ).all()
    assert [tuple(r) for r in rows] == [("1", "1일 1회", "L. rhamnosus GG"), ("3", None, None)]


def test_other_unverified_sources_still_denied(engine):
    with engine.connect() as c:
        assert c.execute(sa.text("SELECT ingest_gate('S11')")).scalar_one() is None
        assert "unverified" in c.execute(sa.text("SELECT ingest_gate('S6')")).scalar_one()
