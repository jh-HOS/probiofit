"""B2 token_present_rate: 표본 틀·토큰 패턴·추출 재현성·판정 경계(PRD §4.5 D-1)."""

import pytest
from probiofit_backend.token_rate import in_frame, measure, strain_tokens, verdict


def row(no: str, name: str = "", raw: str = "") -> dict:
    return {"PRDLST_REPORT_NO": no, "PRDLST_NM": name, "RAWMTRL_NM": raw}


@pytest.mark.parametrize(
    ("name", "raw", "expected"),
    [
        ("프로바이오틱스 골드", "", True),
        ("장건강", "Bifidobacteriumbifidum(고시형), 덱스트린", True),  # 띄어쓰기 없는 학명
        ("", "lactiplantibacillus plantarum", True),  # 대소문자 무시
        ("비피더스균 롱검", "", True),
        ("홍삼정", "홍삼농축액, 덱스트린", False),
        ("", "", False),
    ],
)
def test_frame(name, raw, expected):
    assert in_frame(row("1", name, raw)) is expected


@pytest.mark.parametrize(
    ("raw", "tokens"),
    [
        ("Lactobacillus rhamnosus GG(ATCC 53103)", ["ATCC 53103", "GG"]),
        ("L. paracasei KCTC 13169BP", ["KCTC 13169"]),
        ("B. lactis DSM15954, CNCM I-3690", ["DSM15954", "CNCM I-3690"]),
        ("Bifidobacterium animalis BB-12", ["BB-12"]),
        ("B. lactis HN019", ["HN019"]),
        ("LGG 유산균", ["LGG"]),
        # 오탐 방지: 단어 안의 GG, 기탁기관 이름만 있고 번호 없음, 소문자 기관명
        ("EGG 분말, 프로바이오틱스", []),
        ("KCTC 기탁 균주", []),
        ("atcc 53103", []),
        ("Lactobacillus acidophilus(고시형)", []),
        (None, []),
    ],
)
def test_strain_tokens(raw, tokens):
    assert strain_tokens(raw) == tokens


@pytest.mark.parametrize(
    ("rate", "n", "expected"),
    [
        (0.20, 200, "정상"),
        (0.1999, 200, "주의"),
        (0.05, 200, "주의"),
        (0.0499, 200, "위험"),
        (0.5, 49, "주의"),  # 소표본은 주의보다 좋게 내리지 않음
        (0.5, 50, "정상"),
        (0.01, 10, "위험"),
        (None, 0, "산출 불가"),
    ],
)
def test_verdict(rate, n, expected):
    assert verdict(rate, n) == expected


def frame_rows(count: int, hit_every: int) -> list[dict]:
    return [
        row(f"{i:05d}", "유산균", "Lactobacillus GG" if i % hit_every == 0 else "Lactobacillus")
        for i in range(count)
    ] + [row(f"x{i}", "홍삼", "홍삼") for i in range(30)]


def test_measure_samples_200_with_fixed_seed():
    rows = frame_rows(1000, 10)
    a = measure(rows)
    b = measure(list(reversed(rows)))  # 입력 순서와 무관하게 같은 표본
    assert (a.frame_size, a.n, a.small_sample) == (1000, 200, False)
    assert a == b
    assert a.token_present_rate == a.hits / 200
    assert all(e["tokens"] == ["GG"] for e in a.hit_examples)


def test_measure_small_frame_is_census():
    m = measure(frame_rows(40, 2))
    assert (m.n, m.hits, m.small_sample, m.verdict) == (40, 20, True, "주의")


def test_measure_empty_frame():
    m = measure([row("1", "홍삼", "홍삼")])
    assert (m.n, m.token_present_rate, m.verdict) == (0, None, "산출 불가")
