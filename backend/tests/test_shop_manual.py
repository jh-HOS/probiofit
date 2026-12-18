"""쇼핑 링크 반수동 경로: 검색 URL 표, 링크 정리, 입력 양식 읽기와 shop_links 합치기."""

import csv

from probiofit_backend import shop_links as sl
from probiofit_backend import shop_manual as sm
from probiofit_backend.shop_strains import STRAINS


def test_search_rows_cover_every_query():
    rows = sm.search_rows()
    assert len(rows) == sum(len(s.queries) for s in STRAINS)
    bnr = next(r for r in rows if r["검색어"] == "BNR17")
    assert bnr["쿠팡 검색 URL"] == (
        "https://www.coupang.com/np/search?component=&q=BNR17&channel=user"
    )
    assert bnr["인정번호"] == "2014-5"


def test_clean_link():
    cp = "https://www.coupang.com/vp/products/123?itemId=9&vendorItemId=8&src=x"
    assert sm.clean_link("coupang", cp) == ("https://www.coupang.com/vp/products/123", "123")
    nv = "https://smartstore.naver.com/shop/products/555?NaPm=ct%3Dabc"
    assert sm.clean_link("naver", nv) == ("https://smartstore.naver.com/shop/products/555", "555")
    assert sm.clean_link("naver", "http://smartstore.naver.com/shop/products/1") is None
    assert sm.clean_link("naver", "https://evil-naver.com/products/1") is None
    assert sm.clean_link("coupang", "https://www.coupang.com/np/search?q=a") is None


def _write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(sm.MANUAL_COLUMNS)
        w.writerows(rows)


def test_load_manual_and_merge_into_output(tmp_path, monkeypatch):
    manual = tmp_path / "m.csv"
    _write(
        manual,
        [
            [
                "nav",
                "제2017-6호",
                "비에날씬 BNR17 유산균 30캡슐",
                "에이스바이옴",
                "(주)바이오니아",
                "https://smartstore.naver.com/a/products/1",
                "30,000원",
                "",
            ],
            [
                "쿠팡",
                "2014-5",
                "비에날씬 BNR17 유산균, 1개",
                "",
                "",
                "https://www.coupang.com/vp/products/77?itemId=1",
                "28000",
                "",
            ],
            [
                "coupang",
                "2014-5",
                "아무 제품",
                "",
                "",
                "https://www.coupang.com/vp/products/5",
                "",
                "",
            ],
            ["web", "2014-5", "x", "", "", "https://a.com", "", ""],
            [
                "naver",
                "",
                "듀오락 냠냠",
                "쎌바이오텍",
                "쎌바이오텍",
                "https://brand.naver.com/duolac/products/9?NaPm=x",
                "80000",
                "",
            ],
            [
                "naver",
                "9999-1",
                "없는 번호",
                "",
                "",
                "https://brand.naver.com/a/products/3",
                "",
                "",
            ],
            ["", "", "", "", "", "", "", ""],
        ],
    )
    hits, notes = sm.load_manual(manual)
    assert [h["id"] for h in hits] == ["1", "77", "5", "9"]
    assert hits[0]["price"] == 30000 and hits[0]["strain"].key == "2014-5"
    assert hits[0]["brand"] == "에이스바이옴" and hits[0]["maker"] == "(주)바이오니아"
    assert hits[3]["strain"] is sm.UNKNOWN
    assert hits[3]["link"] == "https://brand.naver.com/duolac/products/9"
    assert any("코드 없음" in n for n in notes) and any(":5 건너뜀" in n for n in notes)
    assert any(":7 건너뜀" in n for n in notes)

    for k in ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET", "COUPANG_ACCESS_KEY", "COUPANG_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)
    out = tmp_path / "out.csv"
    assert sl.main(["--manual", str(manual), "--out", str(out)]) == 0
    with out.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3  # BNR17 네이버·쿠팡 한 행 + 아무 제품 + 듀오락
    bnr = next(r for r in rows if "BNR17" in r["제품명"])
    assert bnr["쿠팡 링크"] == "https://www.coupang.com/vp/products/77"


def test_write_urls_keeps_existing_manual(tmp_path):
    manual = tmp_path / "m.csv"
    manual.write_text("keep", encoding="utf-8")
    sm.write_urls(tmp_path / "u.csv", manual)
    assert manual.read_text(encoding="utf-8") == "keep"
    assert (tmp_path / "u.csv").exists()
