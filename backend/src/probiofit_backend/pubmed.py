"""PubMed E-utilities 클라이언트(SESSION_PLAN B6, PRD §4.1 S5, 부록 E.B).

ESearch(PMID 목록)와 ESummary(메타데이터)만 쓴다. EFetch는 초록이 섞여 오므로 쓰지 않는다(OQ-07).
ESummary 응답도 META_KEYS 화이트리스트로 줄여서 돌려주므로 초록·저자 등 다른 필드는 저장 경로에
들어오지 않는다. DB(raw_record S5)도 같은 키 목록을 CHECK로 강제한다(마이그레이션 0010).

속도 제한: 키 없으면 3 req/s, 키 있으면 10 req/s. 요청 시작 간격을 1/한도초 + 여유(RATE_MARGIN)
이상으로 벌린다(경계에서 1초에 한도+1회가 되지 않게).
NCBI 정책상 tool·email은 필수이고, 100회 초과 작업은 미 동부 야간(21~05시)·주말에만 한다.
api_key는 쿼리 문자열에 들어가므로 오류 메시지에 남기지 않는다.
"""

import datetime as dt
import json
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

from probiofit_backend.foodsafety import CallBudgetExceeded

BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
ESEARCH_MAX = 10_000  # PubMed ESearch는 앞 10,000건까지만 돌려준다
SUMMARY_BATCH = 200
PEAK_CALL_LIMIT = 100
RATE_MARGIN = 0.01  # 초
META_KEYS = ("pmid", "title", "journal", "year", "doi", "pubtypes", "design_suggestion")
PMID = re.compile(r"^[1-9][0-9]{0,8}$")
EASTERN = ZoneInfo("America/New_York")

# 출판 유형 → publication.design 제안(확정은 2인 검증, F-3). 앞에 있을수록 우선.
DESIGN_BY_PUBTYPE = (
    ("Meta-Analysis", "sr_ma"),
    ("Systematic Review", "sr_ma"),
    ("Randomized Controlled Trial", "rct"),
    ("Controlled Clinical Trial", "non_randomized"),
    ("Clinical Trial", "non_randomized"),
    ("Observational Study", "observational"),
)

Transport = Callable[[str, dict[str, str]], Any]


class PubMedError(Exception):
    pass


def _urllib_transport(url: str, data: dict[str, str]) -> Any:
    body = urllib.parse.urlencode(data).encode("ascii")
    with urllib.request.urlopen(url, data=body, timeout=60) as res:
        return json.loads(res.read().decode("utf-8"))


def is_off_peak(now: dt.datetime) -> bool:
    """미 동부 주말 또는 평일 21:00~05:00."""
    et = now.astimezone(EASTERN)
    return et.weekday() >= 5 or et.hour >= 21 or et.hour < 5


def design_suggestion(pubtypes: list[str]) -> str | None:
    for pubtype, design in DESIGN_BY_PUBTYPE:
        if pubtype in pubtypes:
            return design
    return None


def to_metadata(doc: dict[str, Any]) -> dict[str, Any]:
    """ESummary 문서 1건 → META_KEYS만 가진 dict. 초록 등 나머지는 버린다."""
    pmid = str(doc.get("uid", ""))
    if not PMID.fullmatch(pmid):
        raise PubMedError(f"PMID 형식 오류: {pmid!r}")
    year = re.match(r"\d{4}", doc.get("sortpubdate") or doc.get("pubdate") or "")
    doi = next((a["value"] for a in doc.get("articleids", []) if a.get("idtype") == "doi"), None)
    pubtypes = [str(p) for p in doc.get("pubtype", [])]
    return {
        "pmid": pmid,
        "title": doc.get("title") or "",
        "journal": doc.get("fulljournalname") or doc.get("source") or "",
        "year": int(year.group()) if year else None,
        "doi": doi or None,
        "pubtypes": pubtypes,
        "design_suggestion": design_suggestion(pubtypes),
    }


class PubMedClient:
    def __init__(
        self,
        tool: str,
        email: str,
        api_key: str | None = None,
        *,
        max_calls: int = PEAK_CALL_LIMIT,
        transport: Transport = _urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not tool or not email:
            raise ValueError("NCBI 정책상 tool·email이 필요합니다(NCBI_TOOL, NCBI_EMAIL).")
        self._base = {"tool": tool, "email": email}
        self._key = api_key or None
        if self._key:
            self._base["api_key"] = self._key
        self.rate = 10 if self._key else 3
        self.max_calls = max_calls
        self.calls = 0
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None

    @property
    def remaining(self) -> int:
        return self.max_calls - self.calls

    def esearch(
        self, term: str, mindate: str | None = None, maxdate: str | None = None
    ) -> tuple[int, list[str]]:
        """검색식의 전체 건수와 PMID 목록(최대 10,000). 날짜는 YYYY/MM/DD, 입력일(edat) 기준."""
        params = {"db": "pubmed", "term": term, "retmax": str(ESEARCH_MAX), "retmode": "json"}
        if mindate or maxdate:
            if not (mindate and maxdate):
                raise ValueError("mindate와 maxdate는 함께 줘야 합니다")
            params |= {"datetype": "edat", "mindate": mindate, "maxdate": maxdate}
        body = self._call("esearch.fcgi", params)
        try:
            res = body["esearchresult"]
            count, ids = int(res["count"]), [str(i) for i in res["idlist"]]
        except (KeyError, TypeError, ValueError):
            raise PubMedError(f"ESearch 응답 형식 오류: {str(body)[:200]}") from None
        if count > ESEARCH_MAX:
            raise PubMedError(f"검색 결과 {count}건 > {ESEARCH_MAX}: 검색식을 좁히세요")
        return count, ids

    def esummary(self, pmids: list[str]) -> list[dict[str, Any]]:
        if not 1 <= len(pmids) <= SUMMARY_BATCH:
            raise ValueError(f"ESummary 1회 PMID 1~{SUMMARY_BATCH}개")
        bad = [p for p in pmids if not PMID.fullmatch(p)]
        if bad:
            raise ValueError(f"PMID 형식 오류: {bad}")
        body = self._call(
            "esummary.fcgi", {"db": "pubmed", "id": ",".join(pmids), "retmode": "json"}
        )
        try:
            result = body["result"]
            docs = [result[uid] for uid in result["uids"]]
        except (KeyError, TypeError):
            raise PubMedError(f"ESummary 응답 형식 오류: {str(body)[:200]}") from None
        return [to_metadata(d) for d in docs if "error" not in d]

    def _call(self, endpoint: str, params: dict[str, str]) -> Any:
        if self.remaining <= 0:
            raise CallBudgetExceeded(f"호출 한도 {self.max_calls}회 사용")
        self._throttle()
        self.calls += 1
        try:
            body = self._transport(f"{BASE_URL}/{endpoint}", {**params, **self._base})
        except Exception as exc:
            msg = str(exc)
            if self._key:
                msg = msg.replace(self._key, "***")
            raise PubMedError(f"HTTP: {msg}") from None
        if isinstance(body, dict) and "error" in body and len(body) == 1:
            raise PubMedError(f"API 오류: {body['error']}")
        return body

    def _throttle(self) -> None:
        interval = 1.0 / self.rate + RATE_MARGIN
        now = self._clock()
        if self._last is not None and now - self._last < interval:
            self._sleep(interval - (now - self._last))
        self._last = self._clock()
