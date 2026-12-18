"""PubMed 수집 잡(B6): 초록 미저장(코드·DB), 멱등, 증분, 재개, 게이트, 야간 규칙. 실제 DB."""

import datetime as dt

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend.ingest_gate import IngestDenied
from probiofit_backend.pubmed import EASTERN, PubMedClient
from probiofit_backend.pubmed_job import collect, wgo_pmids

TODAY = dt.date(2026, 12, 10)
PEAK = dt.datetime(2026, 12, 10, 15, 0, tzinfo=dt.UTC)  # 목 10:00 ET


class FakeApi:
    def __init__(self, n: int):
        self.ids = [str(10_000_000 + i) for i in range(n)]
        self.calls: list[dict[str, str]] = []

    def __call__(self, url, data):
        self.calls.append(data)
        if url.endswith("esearch.fcgi"):
            return {"esearchresult": {"count": str(len(self.ids)), "idlist": self.ids}}
        docs = {
            p: {
                "uid": p,
                "title": f"T{p}",
                "fulljournalname": "J",
                "pubdate": "2021",
                "pubtype": ["Randomized Controlled Trial"],
                "articleids": [],
                "abstract": "초록",
            }
            for p in data["id"].split(",")
        }
        return {"result": {"uids": list(docs), **docs}}


def client(api, max_calls=100):
    return PubMedClient(
        "t", "e@example.org", transport=api, sleep=lambda s: None, max_calls=max_calls
    )


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE raw_record, ingest_run, wgo_seed_row"))
        c.execute(sa.text("UPDATE source_registry SET ingest_allowed = 'unverified'"))
    eng.dispose()


def payloads(eng):
    with eng.connect() as c:
        sql = "SELECT payload FROM raw_record WHERE source_id = 'S5'"
        return c.execute(sa.text(sql)).scalars().all()


def test_search_stores_metadata_only_and_rerun_idempotent(engine):
    api = FakeApi(450)
    res = collect(engine, client(api), term="probiotic", today=TODAY, now=PEAK)
    assert (res.status, res.api_total_count, res.calls, res.inserted) == ("completed", 450, 4, 450)
    rows = payloads(engine)
    assert len(rows) == 450 and all("abstract" not in p for p in rows)
    assert rows[0]["design_suggestion"] == "rct"
    again = collect(engine, client(api), term="probiotic", today=TODAY, now=PEAK)
    assert (again.fetched, again.inserted) == (450, 0)


def test_db_rejects_abstract_in_s5_payload(engine, rejects):
    with engine.connect() as c:
        msg = rejects(
            c,
            "INSERT INTO raw_record (source_id, external_id, payload, content_sha256) "
            "VALUES ('S5', '1', CAST(:p AS jsonb), repeat('a', 64))",
            p='{"pmid": "1", "abstract": "x"}',
        )
        assert "raw_record_s5_meta_only" in msg
        rejects(
            c,
            "INSERT INTO raw_record (source_id, external_id, payload, content_sha256) "
            "VALUES ('S5', '2', CAST(:p AS jsonb), repeat('a', 64))",
            p='{"pmid": "1"}',
        )
        rejects(
            c,
            "INSERT INTO raw_record (source_id, external_id, payload, content_sha256) "
            "VALUES ('S5', '3', CAST(:p AS jsonb), repeat('a', 64))",
            p='{"title": "x"}',
        )


def test_incremental_uses_last_completed_date(engine):
    with pytest.raises(ValueError):
        collect(engine, client(FakeApi(1)), term="q", incremental=True, today=TODAY, now=PEAK)
    collect(engine, client(FakeApi(1)), term="q", today=TODAY, now=PEAK)
    api = FakeApi(1)
    res = collect(engine, client(api), term="q", incremental=True, today=TODAY, now=PEAK)
    assert res.status == "completed" and res.inserted == 0
    search = api.calls[0]
    assert (search["datetype"], search["maxdate"]) == ("edat", "2026/12/10")
    since = dt.datetime.now(EASTERN).date() - dt.timedelta(days=1)  # 실행일(ET) 하루 전
    assert search["mindate"] == f"{since:%Y/%m/%d}"


def test_budget_partial_then_resume(engine):
    api = FakeApi(450)
    ids = FakeApi(450).ids
    first = collect(engine, client(api, max_calls=2), pmids=ids, now=PEAK)
    assert (first.status, first.next_start, first.inserted) == ("partial", 401, 400)
    rest = collect(engine, client(api), pmids=ids, start=first.next_start, now=PEAK)
    assert (rest.status, rest.inserted) == ("completed", 50) and len(payloads(engine)) == 450
    with pytest.raises(ValueError):  # 검색식은 재검색 순서가 바뀔 수 있어 재개 대신 처음부터
        collect(engine, client(api), term="q", start=201, now=PEAK)
    part = collect(engine, client(api, max_calls=2), term="q", now=PEAK)
    assert (part.status, part.calls, part.inserted) == ("partial", 2, 0)


def test_wgo_pmids_input(engine):
    with engine.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO wgo_seed_row (strain_text, mapped_domain, cited_pmids) VALUES "
                "(NULL, 'D1', ARRAY['22222222']), (NULL, 'D1', ARRAY['11111111'])"
            )
        )
    with engine.connect() as c:
        ids = wgo_pmids(c)
    assert ids == ["11111111", "22222222"]
    api = FakeApi(0)
    res = collect(engine, client(api), pmids=ids + ids, now=PEAK)
    assert (res.api_total_count, res.calls, res.inserted) == (2, 1, 2)
    assert "esearch" not in str(api.calls)


def test_gate_and_peak_block_before_any_call(engine):
    api = FakeApi(1)
    with pytest.raises(ValueError):  # 100회 초과는 미 동부 업무 시간에 거부
        collect(engine, client(api, max_calls=101), term="q", now=PEAK)
    many = [str(10_000_000 + i) for i in range(101 * 200)]
    with pytest.raises(ValueError):  # 나눠 실행해도 총량 101회면 거부
        collect(engine, client(api, max_calls=50), pmids=many, now=PEAK)
    with engine.begin() as c:
        c.execute(
            sa.text("UPDATE source_registry SET ingest_allowed = 'denied' WHERE source_id = 'S5'")
        )
    with pytest.raises(IngestDenied):
        collect(engine, client(api), term="q", now=PEAK)
    assert api.calls == [] and payloads(engine) == []
