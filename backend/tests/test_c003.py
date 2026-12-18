"""C003 수집 잡(B1): 전체 행 수 기록, 증분 재실행 멱등, 호출 한도 재개. 모의 API, 실제 DB."""

import datetime as dt
import re

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend.c003 import collect, incremental_since
from probiofit_backend.foodsafety import FoodSafetyClient, FoodSafetyError
from probiofit_backend.ingest_gate import IngestDenied

TODAY = dt.date(2026, 12, 9)


class FakeApi:
    """total건의 행을 가진 C003. version을 바꾸면 해당 행 내용이 바뀐다."""

    def __init__(self, total: int):
        self.total = total
        self.changed: set[int] = set()
        self.urls: list[str] = []

    def __call__(self, url: str):
        self.urls.append(url)
        start, end = map(int, re.search(r"/json/(\d+)/(\d+)", url).groups())
        rows = [
            {
                "PRDLST_REPORT_NO": f"2020{i:06d}",
                "RAWMTRL_NM": f"원료{i}{'*' * (i in self.changed)}",
            }
            for i in range(start, min(end, self.total) + 1)
        ]
        result = {"CODE": "INFO-000" if rows else "INFO-200"}
        return {"C003": {"total_count": str(self.total), "row": rows, "RESULT": result}}


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE raw_record, ingest_run"))
        c.execute(sa.text("UPDATE source_registry SET ingest_allowed = 'unverified'"))
    eng.dispose()


def client(api, max_calls=90):
    return FoodSafetyClient("k", "C003", transport=api, max_calls=max_calls, sleep=lambda s: None)


def raw_count(eng) -> int:
    with eng.connect() as c:
        return c.execute(sa.text("SELECT count(*) FROM raw_record")).scalar_one()


def test_full_records_total_and_rerun_is_idempotent(engine):
    api = FakeApi(2500)
    res = collect(engine, client(api), "full", page_size=1000)
    assert (res.status, res.api_total_count, res.calls) == ("completed", 2500, 3)
    assert (res.fetched, res.inserted) == (2500, 2500) and raw_count(engine) == 2500
    with engine.connect() as c:
        run = c.execute(sa.text("SELECT * FROM ingest_run WHERE id = :i"), {"i": res.run_id}).one()
    assert (run.status, run.api_total_count, run.inserted) == ("completed", 2500, 2500)
    assert run.finished_at is not None

    again = collect(engine, client(api), "full", page_size=1000)
    assert (again.fetched, again.inserted) == (2500, 0) and raw_count(engine) == 2500


def test_incremental_rerun_is_idempotent_and_keeps_changes(engine):
    collect(engine, client(FakeApi(30)), "full", page_size=10)
    api = FakeApi(30)
    api.changed = {3, 7}
    res = collect(engine, client(api), "incremental", page_size=10, today=TODAY)
    assert res.inserted == 2 and all("/CHNG_DT=20261203" in u for u in api.urls)
    assert collect(engine, client(api), "incremental", page_size=10, today=TODAY).inserted == 0
    assert raw_count(engine) == 32  # 바뀐 내용은 새 행으로 보관


def test_budget_partial_then_resume(engine):
    api = FakeApi(2500)
    first = collect(engine, client(api, max_calls=2), "full", page_size=1000)
    assert (first.status, first.next_start, first.inserted) == ("partial", 2001, 2000)
    rest = collect(engine, client(api), "full", start=first.next_start, page_size=1000)
    assert (rest.status, rest.inserted) == ("completed", 500) and raw_count(engine) == 2500


def test_api_error_marks_run_failed(engine):
    def err(url):
        return {"C003": {"total_count": "0", "RESULT": {"CODE": "ERROR-500", "MSG": "x"}}}

    with pytest.raises(FoodSafetyError):
        collect(engine, client(err), "full")
    with engine.connect() as c:
        row = c.execute(sa.text("SELECT status, error FROM ingest_run")).one()
    assert row.status == "failed" and "ERROR-500" in row.error


def test_gate_blocks_before_any_call(engine):
    with engine.begin() as c:
        c.execute(
            sa.text("UPDATE source_registry SET ingest_allowed = 'denied' WHERE source_id = 'S3'")
        )
    api = FakeApi(10)
    with pytest.raises(IngestDenied):
        collect(engine, client(api), "full")
    assert api.urls == [] and raw_count(engine) == 0


def test_incremental_since_window():
    assert incremental_since(TODAY, None) == "20261203"
    assert incremental_since(TODAY, "20261202") == "20261202"
    with pytest.raises(ValueError):
        incremental_since(TODAY, "20261201")  # 8일 전


def test_i0040_uses_same_loop_with_own_source_and_key(engine):
    """B3: I-0040(S4)도 같은 루프. 같은 인정번호의 다른 원료도 보관한다."""

    def api(url):
        rows = [
            {"HF_FNCLTY_MTRAL_RCOGN_NO": "2007-10", "APLC_RAWMTRL_NM": "글루코사민"},
            {"HF_FNCLTY_MTRAL_RCOGN_NO": "2007-10", "APLC_RAWMTRL_NM": "콩발효추출물"},
        ]
        return {"I-0040": {"total_count": "2", "row": rows, "RESULT": {"CODE": "INFO-000"}}}

    i_client = FoodSafetyClient("k", "I-0040", transport=api, sleep=lambda s: None)
    res = collect(engine, i_client, "full", source_id="S4", id_key="HF_FNCLTY_MTRAL_RCOGN_NO")
    assert (res.status, res.inserted) == ("completed", 2)
    with engine.connect() as c:
        got = c.execute(sa.text("SELECT DISTINCT source_id, external_id FROM raw_record")).all()
        run_src = c.execute(sa.text("SELECT source_id FROM ingest_run")).scalar_one()
    assert got == [("S4", "2007-10")] and run_src == "S4"
