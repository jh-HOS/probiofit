"""식품안전나라 클라이언트(B1): URL 형식, 결과 코드, 호출 한도, 키 노출 방지. DB 불필요."""

import pytest
from probiofit_backend.foodsafety import (
    CallBudgetExceeded,
    FoodSafetyClient,
    FoodSafetyError,
)

KEY = "secret-key-123"


def ok(total=1, rows=None):
    rows = [{"PRDLST_REPORT_NO": "1"}] if rows is None else rows
    return {"C003": {"total_count": str(total), "row": rows, "RESULT": {"CODE": "INFO-000"}}}


def client(transport, **kw):
    return FoodSafetyClient(KEY, "C003", transport=transport, sleep=lambda s: None, **kw)


def test_url_format_and_params():
    urls = []
    c = client(lambda u: urls.append(u) or ok())
    c.fetch(1, 1000)
    c.fetch(1001, 2000, {"CHNG_DT": "20261203"})
    assert urls == [
        f"https://openapi.foodsafetykorea.go.kr/api/{KEY}/C003/json/1/1000",
        f"https://openapi.foodsafetykorea.go.kr/api/{KEY}/C003/json/1001/2000/CHNG_DT=20261203",
    ]


def test_parse_rows_and_no_data():
    page = client(lambda u: ok(total=46772)).fetch(1, 1)
    assert page.total == 46772 and page.rows == [{"PRDLST_REPORT_NO": "1"}]
    empty = {"C003": {"total_count": "0", "RESULT": {"CODE": "INFO-200", "MSG": "없음"}}}
    assert client(lambda u: empty).fetch(1, 1).rows == []


def test_error_code_raises():
    body = {"C003": {"total_count": "0", "RESULT": {"CODE": "ERROR-303", "MSG": "7일"}}}
    with pytest.raises(FoodSafetyError) as err:
        client(lambda u: body).fetch(1, 1)
    assert err.value.code == "ERROR-303"


def test_page_size_limit():
    with pytest.raises(ValueError):
        client(lambda u: ok()).fetch(1, 1001)


def test_call_budget():
    c = client(lambda u: ok(), max_calls=2)
    c.fetch(1, 1)
    c.fetch(2, 2)
    with pytest.raises(CallBudgetExceeded):
        c.fetch(3, 3)
    assert c.calls == 2


def test_throttle_waits_min_interval():
    t = [0.0]
    waits = []
    c = FoodSafetyClient(
        KEY, "C003", transport=lambda u: ok(), min_interval=1.0,
        sleep=lambda s: (waits.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0],
    )  # fmt: skip
    c.fetch(1, 1)
    t[0] += 0.25
    c.fetch(2, 2)
    assert waits == [0.75]


def test_network_error_hides_key():
    def boom(url):
        raise OSError(f"failed {url}")

    with pytest.raises(FoodSafetyError) as err:
        client(boom).fetch(1, 1)
    assert KEY not in str(err.value) and err.value.code == "HTTP"
