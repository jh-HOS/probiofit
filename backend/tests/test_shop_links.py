"""쇼핑 링크 수집: 균주 제목 판정, 제품 중복 제거, 쿠팡 HMAC, 네이버 응답 변환(네트워크 없음)."""

import datetime as dt

from probiofit_backend import shop_links as sl
from probiofit_backend.shop_strains import STRAINS, product_key, same_product, title_matches

BY = {s.key: s for s in STRAINS}


def test_title_match_code_and_probiotic_word():
    bnr = BY["2014-5"]
    assert title_matches(bnr, "비에날씬 <b>BNR17</b> 유산균 30캡슐")
    assert not title_matches(bnr, "BNR17 텀블러")  # 유산균 단어 없음
    assert not title_matches(BY["2021-23"], "Q1800 유산균")  # 숫자 뒤 숫자
    assert title_matches(BY["2025-5"], "LB-P9 프로바이오틱스")
    assert not title_matches(BY["2023-2"], "비타민B3 유산균")  # B-3은 브레브와 함께


def test_product_key_drops_quantity_and_promo():
    a = product_key("[본사정품] 비에날씬 BNR17 유산균 30캡슐 x 3박스 (3개월분)")
    b = product_key("비에날씬 BNR17 유산균 60캡슐")
    assert a == b == "비에날씬bnr17유산균"


def test_same_product_respects_maker():
    a = {"key": "비에날씬bnr17유산균", "maker": "(주)바이오니아"}
    assert same_product(a, {"key": "비에날씬bnr17유산균", "maker": "바이오니아"})
    assert same_product(a, {"key": "비에날씬bnr17유산균다이어트", "maker": ""})
    assert not same_product(a, {"key": "비에날씬bnr17유산균", "maker": "다른회사"})


def test_merge_joins_naver_and_coupang():
    s = BY["2014-5"]
    hits = [
        {
            "source": "naver",
            "title": "비에날씬 BNR17 유산균 30캡슐",
            "link": "n1",
            "maker": "바이오니아",
            "brand": "비에날씬",
            "price": 30000,
            "id": "1",
            "strain": s,
        },
        {
            "source": "naver",
            "title": "비에날씬 BNR17 유산균 2박스",
            "link": "n2",
            "maker": "바이오니아",
            "brand": "",
            "price": 25000,
            "id": "2",
            "strain": s,
        },
        {
            "source": "coupang",
            "title": "비에날씬 BNR17 유산균, 30정, 1개",
            "link": "c1",
            "maker": "",
            "brand": "",
            "price": 28000,
            "id": "9",
            "strain": s,
        },
        {
            "source": "naver",
            "title": "다른 BNR17 유산균 젤리",
            "link": "n3",
            "maker": "타사",
            "brand": "",
            "price": 1000,
            "id": "3",
            "strain": s,
        },
    ]
    rows = sl.to_csv_rows(sl.merge(hits), "2026-12-15")
    assert len(rows) == 2
    main = next(r for r in rows if r["제조사(제조원)"] == "바이오니아")
    assert (main["네이버 링크"], main["네이버 최저가"], main["네이버 판매처 수"]) == (
        "n2",
        25000,
        2,
    )
    assert main["쿠팡 링크"] == "c1"


def test_coupang_authorization_format():
    now = dt.datetime(2026, 12, 15, 1, 2, 3, tzinfo=dt.UTC)
    auth = sl.coupang_authorization("AK", "SK", "GET", "/p", "keyword=a&limit=10", now)
    assert auth.startswith("CEA algorithm=HmacSHA256, access-key=AK, signed-date=261215T010203Z, ")
    assert len(auth.rsplit("signature=", 1)[1]) == 64


def test_naver_search_maps_fields():
    seen = {}

    def fetch(url, headers):
        seen["url"], seen["h"] = url, headers
        return {
            "items": [
                {
                    "title": "<b>BNR17</b> 유산균",
                    "link": "L",
                    "lprice": "1000",
                    "maker": "M",
                    "brand": "B",
                    "productId": 7,
                }
            ]
        }

    items = sl.naver_search("BNR17", "id", "sec", 1, fetch)
    assert items[0] == {
        "source": "naver",
        "title": "<b>BNR17</b> 유산균",
        "link": "L",
        "maker": "M",
        "brand": "B",
        "price": 1000,
        "id": "7",
    }
    assert "display=100" in seen["url"] and seen["h"]["X-Naver-Client-Id"] == "id"


KEYS = ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET", "COUPANG_ACCESS_KEY", "COUPANG_SECRET_KEY")


def test_main_without_keys(monkeypatch, tmp_path):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    assert sl.main(["--manual", str(tmp_path / "none.csv")]) == 2
