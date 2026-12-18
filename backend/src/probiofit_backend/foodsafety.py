"""식품안전나라 Open API 클라이언트(C003·I-0040 공용, PRD 부록 E.B).

URL: https://openapi.foodsafetykorea.go.kr/api/{key}/{service}/json/{start}/{end}[/K=V&K=V]
응답: {service: {total_count: "N", row: [...], RESULT: {CODE, MSG}}}. 1회 최대 1,000건.
한도: 증분 파라미터 없이 시간당 100회, 06~19시 키·서비스당 300회. 키는 URL 경로에 들어가므로
오류 메시지·로그에 URL을 남기지 않는다.
"""

import json
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

BASE_URL = "https://openapi.foodsafetykorea.go.kr/api"
MAX_PAGE = 1000

Transport = Callable[[str], Any]


class FoodSafetyError(Exception):
    def __init__(self, code: str, msg: str) -> None:
        super().__init__(f"{code}: {msg}")
        self.code = code


class CallBudgetExceeded(Exception):
    """이번 실행에 허용한 호출 수를 다 썼다. 다음 실행에서 재개한다."""


@dataclass(frozen=True)
class Page:
    total: int
    rows: list[dict[str, Any]]


def _urllib_transport(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=60) as res:
        return json.loads(res.read().decode("utf-8"))


class FoodSafetyClient:
    def __init__(
        self,
        key: str,
        service: str,
        *,
        max_calls: int = 90,
        min_interval: float = 1.0,
        transport: Transport = _urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not key:
            raise ValueError("API 키가 비어 있습니다(FOODSAFETY_API_KEY).")
        self._key = key
        self.service = service
        self.max_calls = max_calls
        self.calls = 0
        self._min_interval = min_interval
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None

    @property
    def remaining(self) -> int:
        return self.max_calls - self.calls

    def fetch(self, start: int, end: int, params: dict[str, str] | None = None) -> Page:
        if not 1 <= start <= end or end - start + 1 > MAX_PAGE:
            raise ValueError(f"잘못된 범위 {start}-{end}(1회 최대 {MAX_PAGE}건)")
        if self.remaining <= 0:
            raise CallBudgetExceeded(f"호출 한도 {self.max_calls}회 사용")
        url = f"{BASE_URL}/{quote(self._key, safe='')}/{self.service}/json/{start}/{end}"
        if params:
            url += "/" + "&".join(f"{k}={quote(v, safe='')}" for k, v in params.items())
        self._throttle()
        self.calls += 1
        try:
            body = self._transport(url)
        except Exception as exc:  # 네트워크 오류 메시지에 키가 든 URL이 섞일 수 있다
            raise FoodSafetyError("HTTP", str(exc).replace(self._key, "***")) from None
        return self._parse(body)

    def _throttle(self) -> None:
        now = self._clock()
        if self._last is not None and now - self._last < self._min_interval:
            self._sleep(self._min_interval - (now - self._last))
        self._last = self._clock()

    def _parse(self, body: Any) -> Page:
        try:
            data = body[self.service]
            code, msg = data["RESULT"]["CODE"], data["RESULT"].get("MSG", "")
        except (KeyError, TypeError):
            raise FoodSafetyError("PARSE", "응답 형식이 예상과 다릅니다") from None
        if code == "INFO-200":
            return Page(total=0, rows=[])
        if code != "INFO-000":
            raise FoodSafetyError(code, msg)
        return Page(total=int(data["total_count"]), rows=list(data.get("row", [])))
