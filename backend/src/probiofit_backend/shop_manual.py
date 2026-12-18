"""쇼핑 링크 반수동 경로: 검색 URL 표를 만들고, 사람이 브라우저에서 옮겨 적은 제품을 읽는다.

두 사이트가 자동 접속을 막으므로(2026-12-15) 사람이 직접 열어 보는 경로를 API와 함께 둔다.
1) `python -m probiofit_backend.shop_manual urls` → docs/handoff/shop-search-urls.csv(원료별
   네이버쇼핑·쿠팡 검색 URL)와 빈 입력 양식 docs/handoff/shop-manual-entries.csv(있으면 보존).
2) 사람이 검색 결과에서 제품을 골라 입력 양식에 적는다(출처 naver|coupang, 인정번호 = URL 표의 값).
3) `shop_links`가 양식을 읽어 API 결과와 같은 규칙으로 중복 제거해 한 표로 합친다.

사람이 고른 제품이라 제목 판정에 걸려도 버리지 않고 경고만 낸다. 링크는 네이버·쿠팡 도메인의
https만 받고, 추적용 쿼리 문자열은 지운다(쿠팡은 /vp/products/<번호>로 고친다).
"""

import argparse
import csv
import re
import sys
import urllib.parse
from pathlib import Path

from probiofit_backend.shop_strains import STRAINS, StrainQuery, title_matches

URLS_OUT = Path("docs/handoff/shop-search-urls.csv")
MANUAL = Path("docs/handoff/shop-manual-entries.csv")
URL_COLUMNS = ("인정번호", "균주 원료", "도메인", "검색어", "네이버쇼핑 검색 URL", "쿠팡 검색 URL")
MANUAL_COLUMNS = (
    "출처(naver|coupang)",
    "인정번호",
    "제품명",
    "판매원",
    "제조원",
    "링크",
    "가격",
    "메모",
)
SOURCE_ALIAS = {
    "naver": "naver",
    "nav": "naver",
    "n": "naver",
    "네이버": "naver",
    "coupang": "coupang",
    "cp": "coupang",
    "c": "coupang",
    "쿠팡": "coupang",
}
# 인정번호 없이 적은 제품(고시형 등): 버리지 않고 균주 미확인으로 둔다.
UNKNOWN = StrainQuery("미확인", "균주 미확인(인정번호 없음)", "", "미확인", (), ())
HOSTS = {"naver": ("naver.com", "naver.me"), "coupang": ("coupang.com",)}
COUPANG_ID = re.compile(r"/vp/products/(\d+)")
NAVER_ID = re.compile(r"/(?:products|catalog)/(\d+)")


def search_rows() -> list[dict]:
    rows = []
    for s in STRAINS:
        for q in s.queries:
            enc, plus = urllib.parse.quote(q), urllib.parse.quote_plus(q)
            rows.append(
                dict(
                    zip(
                        URL_COLUMNS,
                        (
                            s.key,
                            s.label,
                            s.domain,
                            q,
                            f"https://search.shopping.naver.com/ns/search?query={enc}",
                            f"https://www.coupang.com/np/search?component=&q={plus}&channel=user",
                        ),
                        strict=True,
                    )
                )
            )
    return rows


def write_urls(urls_out: Path = URLS_OUT, manual: Path = MANUAL) -> None:
    urls_out.parent.mkdir(parents=True, exist_ok=True)
    with urls_out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=URL_COLUMNS)
        w.writeheader()
        w.writerows(search_rows())
    if not manual.exists():
        with manual.open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerow(MANUAL_COLUMNS)


def clean_link(source: str, link: str) -> tuple[str, str] | None:
    """(정리된 링크, 제품 ID). 허용 도메인의 https가 아니면 None."""
    u = urllib.parse.urlsplit(link.strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in HOSTS[source]):
        return None
    if source == "coupang":
        m = COUPANG_ID.search(u.path)
        if not m:
            return None
        return f"https://www.coupang.com/vp/products/{m.group(1)}", m.group(1)
    m = NAVER_ID.search(u.path)
    cleaned = urllib.parse.urlunsplit(("https", host, u.path, "", ""))
    return cleaned, (m.group(1) if m else cleaned)


def load_manual(path: Path = MANUAL) -> tuple[list[dict], list[str]]:
    """입력 양식 → shop_links.merge가 받는 hit 목록과 경고."""
    if not path.exists():
        return [], []
    by_key = {s.key: s for s in STRAINS}
    by_approval = {a.strip(): s for s in STRAINS for a in s.approvals.split(",")}
    hits, notes = [], []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for n, r in enumerate(csv.DictReader(f), start=2):
            r = {**r, "제조원": r.get("제조원") or r.get("제조사") or ""}  # 예전 양식 호환
            vals = [r.get(c, "") or "" for c in MANUAL_COLUMNS]
            if not any(v.strip() for v in vals):
                continue
            source, key, title, seller, maker, link, price, _ = (v.strip() for v in vals)
            source = SOURCE_ALIAS.get(source.lower(), source.lower())
            key = re.sub(r"^제|호$", "", key.replace(" ", ""))  # "제2017-6호" → "2017-6"
            strain = by_key.get(key) or by_approval.get(key) or (None if key else UNKNOWN)
            if strain is UNKNOWN:
                notes.append(f"{path.name}:{n} 인정번호 없음: 균주 미확인으로 포함(라벨 확인)")
            if source not in HOSTS or strain is None or not title:
                notes.append(f"{path.name}:{n} 건너뜀(출처·인정번호·제품명 확인)")
                continue
            cleaned = clean_link(source, link)
            if cleaned is None:
                notes.append(f"{path.name}:{n} 건너뜀(링크는 {source} https 상품 주소만)")
                continue
            if strain is not UNKNOWN and not title_matches(strain, title):
                notes.append(
                    f"{path.name}:{n} 경고: 제품명에 {strain.label} 코드 없음(그대로 포함)"
                )
            digits = re.sub(r"[^0-9]", "", price)
            hits.append(
                {
                    "source": source,
                    "title": title,
                    "link": cleaned[0],
                    "maker": maker,
                    "brand": seller,
                    "price": int(digits) if digits else 0,
                    "id": cleaned[1],
                    "strain": strain,
                }
            )
    return hits, notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["urls", "check"])
    ap.add_argument("--manual", type=Path, default=MANUAL)
    a = ap.parse_args(argv)
    if a.command == "urls":
        write_urls(manual=a.manual)
        print(f"검색 URL {len(search_rows())}행 → {URLS_OUT}, 입력 양식 → {a.manual}")
        return 0
    hits, notes = load_manual(a.manual)
    for note in notes:
        print(note, file=sys.stderr)
    print(f"입력 {len(hits)}건 읽음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
