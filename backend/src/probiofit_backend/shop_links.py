"""개별인정 균주가 든 제품을 네이버·쿠팡 공식 API로 찾아 중복 없는 링크 표로 만든다.

두 사이트 모두 자동 접속(크롤링)을 차단하므로 공식 API와 반수동 입력만 쓴다(2026-12-15 결정).
- 네이버: 개발자센터 검색 API `openapi.naver.com/v1/search/shop.json`(API HUB에는 쇼핑 검색 없음).
  env NAVER_CLIENT_ID, NAVER_CLIENT_SECRET.
- 쿠팡: 쿠팡 파트너스 Open API 상품 검색(HMAC). env COUPANG_ACCESS_KEY, COUPANG_SECRET_KEY.
  검색 호출은 시간당 한도가 있어 --coupang-per-hour(기본 10)로 막고, 응답은 캐시해서 다시
  실행하면 이어서 한다. 링크는 제휴 링크 대신 상품 번호로 만든 일반 상품 URL을 쓴다.

판정: 제목에 균주 코드가 있어야 한다(shop_strains.title_matches). 중복 제거는 제조사와
수량·판촉 문구를 뺀 제목으로 한다(shop_strains.same_product). 두 사이트의 같은 제품은 한 행.

반수동: 입력 양식·브라우저 수집 CSV(--manual, 여러 개)도 같은 규칙으로 합친다. 키 없어도 동작.
실행: uv run --env-file .env python -m probiofit_backend.shop_links [--out 경로] [--wait]
"""

import argparse
import csv
import datetime as dt
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from probiofit_backend.shop_manual import MANUAL, load_manual
from probiofit_backend.shop_strains import (
    STRAINS,
    StrainQuery,
    display_title,
    product_key,
    same_product,
    title_matches,
)

NAVER_URL = "https://openapi.naver.com/v1/search/shop.json"
COUPANG_HOST = "https://api-gateway.coupang.com"
COUPANG_PATH = "/v2/providers/affiliate_open_api/apis/openapi/products/search"
CACHE = Path(".omc/shop-cache")
OUT = Path("docs/handoff/shop-product-links.csv")
COLUMNS = (
    "제품명",
    "제조사(제조원)",
    "브랜드·판매원",
    "균주 원료",
    "인정번호",
    "도메인",
    "네이버 링크",
    "네이버 최저가",
    "네이버 판매처 수",
    "쿠팡 링크",
    "쿠팡 가격",
    "확인일(YYYY-MM-DD)",
)

Fetch = Callable[[str, dict[str, str]], Any]


class QuotaWait(Exception):
    """쿠팡 시간당 한도 도달. 캐시가 남으니 나중에 다시 실행하면 이어진다."""


def _fetch(url: str, headers: dict[str, str]) -> Any:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode("utf-8"))


def _cached(source: str, query: str, call: Callable[[], Any]) -> Any:
    path = CACHE / source / (hashlib.sha256(query.encode()).hexdigest()[:16] + ".json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["data"]
    data = call()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"query": query, "at": dt.datetime.now(dt.UTC).isoformat(), "data": data}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return data


def naver_search(query: str, cid: str, secret: str, start: int, fetch: Fetch = _fetch) -> list:
    params = {
        "query": query,
        "display": "100",
        "start": str(start),
        "exclude": "used:rental:cbshop",
    }
    url = NAVER_URL + "?" + urllib.parse.urlencode(params)
    data = fetch(url, {"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": secret})
    return [
        {
            "source": "naver",
            "title": it.get("title", ""),
            "link": it.get("link", ""),
            "maker": it.get("maker", ""),
            "brand": it.get("brand", ""),
            "price": int(it.get("lprice") or 0),
            "id": str(it.get("productId", "")),
        }
        for it in data.get("items", [])
    ]


def coupang_authorization(
    access: str, secret: str, method: str, path: str, query: str, now: dt.datetime | None = None
) -> str:
    signed = (now or dt.datetime.now(dt.UTC)).strftime("%y%m%dT%H%M%SZ")
    msg = signed + method + path + query
    sig = hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()
    return f"CEA algorithm=HmacSHA256, access-key={access}, signed-date={signed}, signature={sig}"


def coupang_search(query: str, access: str, secret: str, fetch: Fetch = _fetch) -> list:
    qs = urllib.parse.urlencode({"keyword": query, "limit": "10"}, quote_via=urllib.parse.quote)
    auth = coupang_authorization(access, secret, "GET", COUPANG_PATH, qs)
    data = fetch(f"{COUPANG_HOST}{COUPANG_PATH}?{qs}", {"Authorization": auth})
    if str(data.get("rCode")) != "0":
        raise RuntimeError(f"쿠팡 API 오류 rCode={data.get('rCode')} {data.get('rMessage')}")
    return [
        {
            "source": "coupang",
            "title": it.get("productName", ""),
            "link": f"https://www.coupang.com/vp/products/{it.get('productId')}",
            "maker": "",
            "brand": "",
            "price": int(it.get("productPrice") or 0),
            "id": str(it.get("productId", "")),
        }
        for it in (data.get("data") or {}).get("productData", [])
    ]


class CoupangThrottle:
    """실제 호출 시각을 파일에 남겨 실행이 바뀌어도 시간당 한도를 지킨다."""

    def __init__(self, per_hour: int, wait: bool, path: Path = CACHE / "coupang-calls.json"):
        self.per_hour, self.wait, self.path = per_hour, wait, path

    def acquire(self) -> None:
        while True:
            now = time.time()
            calls = json.loads(self.path.read_text()) if self.path.exists() else []
            calls = [t for t in calls if now - t < 3600]
            if len(calls) < self.per_hour:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps([*calls, now]))
                return
            delay = 3600 - (now - min(calls)) + 1
            if not self.wait:
                raise QuotaWait(f"쿠팡 시간당 {self.per_hour}회 도달, {int(delay)}초 뒤 재실행")
            print(f"쿠팡 한도 대기 {int(delay)}초", file=sys.stderr)
            time.sleep(delay)


def collect(
    strains: tuple[StrainQuery, ...],
    naver: tuple[str, str] | None,
    coupang: tuple[str, str] | None,
    throttle: CoupangThrottle | None,
    naver_pages: int = 2,
) -> tuple[list[dict], list[str]]:
    hits: list[dict] = []
    notes: list[str] = []
    for s in strains:
        if naver:
            for q in s.queries:
                for page in range(naver_pages):
                    start = 1 + page * 100
                    items = _cached(
                        "naver",
                        f"{q}|{start}",
                        lambda q=q, start=start: naver_search(q, *naver, start),
                    )
                    hits += [{**it, "strain": s} for it in items if title_matches(s, it["title"])]
                    if len(items) < 100:
                        break
        if coupang:
            q = s.queries[0]  # 한도가 작아 원료당 대표 검색어 하나

            def call(q=q):
                throttle.acquire()
                return coupang_search(q, *coupang)

            try:
                items = _cached("coupang", q, call)
            except QuotaWait as e:
                notes.append(f"{s.key} 쿠팡 미조회: {e}")
                continue
            hits += [{**it, "strain": s} for it in items if title_matches(s, it["title"])]
    return hits, notes


def merge(hits: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for h in sorted(hits, key=lambda h: (h["source"] != "naver", -len(h["maker"]))):
        h = {**h, "key": product_key(h["title"])}
        row = next((r for r in rows if r["id_" + h["source"]] & {h["id"]}), None)
        row = row or next((r for r in rows if same_product(r, h)), None)
        if row is None:
            row = {
                "key": h["key"],
                "title": h["title"],
                "maker": h["maker"],
                "brand": h["brand"],
                "strains": {},
                "id_naver": set(),
                "id_coupang": set(),
                "naver": [],
                "coupang": [],
            }
            rows.append(row)
        row["maker"] = row["maker"] or h["maker"]
        row["brand"] = row["brand"] or h["brand"]
        row["strains"][h["strain"].key] = h["strain"]
        row["id_" + h["source"]].add(h["id"])
        row[h["source"]].append(h)
    return rows


def to_csv_rows(rows: list[dict], today: str) -> list[dict]:
    out = []
    for r in rows:
        nv = min(r["naver"], key=lambda h: h["price"] or 10**12, default=None)
        cp = min(r["coupang"], key=lambda h: h["price"] or 10**12, default=None)
        ss = list(r["strains"].values())
        out.append(
            dict(
                zip(
                    COLUMNS,
                    (
                        display_title(r["title"]),
                        r["maker"],
                        r["brand"],
                        " / ".join(s.label for s in ss),
                        " / ".join(s.approvals for s in ss),
                        " / ".join(dict.fromkeys(s.domain for s in ss)),
                        nv["link"] if nv else "",
                        nv["price"] if nv else "",
                        len({h["link"] for h in r["naver"]}) or "",
                        cp["link"] if cp else "",
                        cp["price"] if cp else "",
                        today,
                    ),
                    strict=True,
                )
            )
        )
    return sorted(out, key=lambda c: (c["인정번호"], c["제조사(제조원)"], c["제품명"]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--coupang-per-hour", type=int, default=10)
    ap.add_argument("--wait", action="store_true", help="쿠팡 한도에 걸리면 기다렸다 이어서 한다")
    ap.add_argument("--naver-pages", type=int, default=2)
    ap.add_argument("--manual", type=Path, nargs="*", default=[MANUAL])
    a = ap.parse_args(argv)
    env = os.environ.get
    naver = (env("NAVER_CLIENT_ID"), env("NAVER_CLIENT_SECRET"))
    coupang = (env("COUPANG_ACCESS_KEY"), env("COUPANG_SECRET_KEY"))
    naver_ok, coupang_ok = all(naver), all(coupang)
    loaded = [load_manual(p) for p in a.manual]
    manual_hits, manual_notes = sum((h for h, _ in loaded), []), sum((n for _, n in loaded), [])
    if not naver_ok and not coupang_ok and not manual_hits:
        print("키·반수동 입력 없음: .env 키 또는 shop_manual urls 후 양식 작성", file=sys.stderr)
        return 2
    for name, ok in (("네이버", naver_ok), ("쿠팡", coupang_ok)):
        if not ok:
            print(f"{name} 키 없음: API 건너뜀", file=sys.stderr)
    throttle = CoupangThrottle(a.coupang_per_hour, a.wait)
    hits, notes = collect(
        STRAINS,
        naver if naver_ok else None,
        coupang if coupang_ok else None,
        throttle,
        a.naver_pages,
    )
    hits += manual_hits
    rows = to_csv_rows(merge(hits), dt.date.today().isoformat())
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"제품 {len(rows)}행(일치 {len(hits)}건, 반수동 {len(manual_hits)}건) → {a.out}")
    for n in manual_notes + notes:
        print(n, file=sys.stderr)
    return 0 if not notes else 3


if __name__ == "__main__":
    raise SystemExit(main())
