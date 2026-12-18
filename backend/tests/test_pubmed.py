"""PubMed 클라이언트(B6): 속도 제한(3·10 req/s), tool·email, 메타데이터 화이트리스트, 키 숨김."""

import datetime as dt

import pytest
from probiofit_backend.foodsafety import CallBudgetExceeded
from probiofit_backend.pubmed import (
    META_KEYS,
    PubMedClient,
    PubMedError,
    design_suggestion,
    is_off_peak,
    to_metadata,
)

DOC = {
    "uid": "12345678",
    "pubdate": "2020 Mar",
    "sortpubdate": "2020/03/01 00:00",
    "title": "Lacticaseibacillus rhamnosus GG in IBS: an RCT.",
    "fulljournalname": "Gut Microbes",
    "source": "Gut Microbes",
    "pubtype": ["Journal Article", "Randomized Controlled Trial"],
    "articleids": [{"idtype": "pubmed", "value": "12345678"}, {"idtype": "doi", "value": "10.1/x"}],
    "authors": [{"name": "Kim J"}],
    "abstract": "초록 본문",  # ESummary에는 없지만 들어와도 버려야 한다
}


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.starts: list[float] = []

    def sleep(self, s: float) -> None:
        self.t += s

    def __call__(self) -> float:
        return self.t


def summary_body(*docs):
    return {"result": {"uids": [d["uid"] for d in docs], **{d["uid"]: d for d in docs}}}


def make(transport, clock=None, key=None, **kw):
    clock = clock or FakeClock()
    return PubMedClient(
        "probiofit",
        "dev@example.org",
        key,
        transport=transport,
        sleep=clock.sleep,
        clock=clock,
        **kw,
    )


@pytest.mark.parametrize(("key", "rate"), [(None, 3), ("k", 10)])
def test_rate_limit_per_second(key, rate):
    clock = FakeClock()

    def api(url, data):
        clock.starts.append(clock.t)
        return summary_body(DOC)

    c = make(api, clock, key, max_calls=30)
    for _ in range(30):
        c.esummary(["12345678"])
    assert c.rate == rate
    for i, t in enumerate(clock.starts):  # 어떤 1초 구간에도 요청 시작이 rate개 이하
        assert sum(t <= u < t + 1 for u in clock.starts[i:]) <= rate


def test_tool_email_and_key_sent_and_required():
    seen = []
    make(lambda u, d: seen.append((u, d)) or summary_body(DOC), key="k").esummary(["12345678"])
    url, data = seen[0]
    assert url.endswith("/esummary.fcgi")
    assert (data["tool"], data["email"], data["api_key"], data["id"]) == (
        "probiofit",
        "dev@example.org",
        "k",
        "12345678",
    )
    with pytest.raises(ValueError):
        PubMedClient("probiofit", "")


def test_metadata_whitelist_drops_abstract_and_authors():
    meta = to_metadata(DOC)
    assert tuple(meta) == META_KEYS
    assert meta == {
        "pmid": "12345678",
        "title": DOC["title"],
        "journal": "Gut Microbes",
        "year": 2020,
        "doi": "10.1/x",
        "pubtypes": ["Journal Article", "Randomized Controlled Trial"],
        "design_suggestion": "rct",
    }


def test_design_suggestion_priority():
    assert design_suggestion(["Randomized Controlled Trial", "Meta-Analysis"]) == "sr_ma"
    assert design_suggestion(["Clinical Trial, Phase II", "Clinical Trial"]) == "non_randomized"
    assert design_suggestion(["Review"]) is None  # 서술 리뷰·동물 연구는 제안하지 않음


def test_esearch_dates_and_limit():
    seen = []

    def api(url, data):
        seen.append(data)
        return {"esearchresult": {"count": "2", "idlist": ["2", "1"]}}

    c = make(api)
    assert c.esearch("x", "2026/11/10", "2026/12/10") == (2, ["2", "1"])
    assert (seen[0]["datetype"], seen[0]["mindate"], seen[0]["retmax"]) == (
        "edat",
        "2026/11/10",
        "10000",
    )
    with pytest.raises(ValueError):
        c.esearch("x", "2026/11/10", None)
    big = make(lambda u, d: {"esearchresult": {"count": "10001", "idlist": []}})
    with pytest.raises(PubMedError):
        big.esearch("x")


def test_errors_hide_key_and_budget():
    def boom(url, data):
        raise OSError(f"failed {url}?api_key={data['api_key']}")

    with pytest.raises(PubMedError) as err:
        make(boom, key="secret-key").esummary(["1"])
    assert "secret-key" not in str(err.value)
    with pytest.raises(PubMedError):
        make(lambda u, d: {"error": "API rate limit exceeded"}).esummary(["1"])
    c = make(lambda u, d: summary_body(DOC), max_calls=1)
    c.esummary(["12345678"])
    with pytest.raises(CallBudgetExceeded):
        c.esummary(["12345678"])
    with pytest.raises(ValueError):
        c.esummary(["0123"])


def test_off_peak_eastern_time():
    utc = dt.UTC
    assert is_off_peak(dt.datetime(2026, 12, 10, 3, 0, tzinfo=utc))  # 목 22:00 ET
    assert not is_off_peak(dt.datetime(2026, 12, 10, 15, 0, tzinfo=utc))  # 목 10:00 ET
    assert is_off_peak(dt.datetime(2026, 12, 12, 15, 0, tzinfo=utc))  # 토
