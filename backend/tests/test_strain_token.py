"""B7 균주 토큰 정규화·L1 정확 일치: 정규식 단위 테스트와 오탐 예제(PRD F-6, §4.5 D-1).

원재료 예시는 C003 실제 표기(2026-12-10 수집본)를 줄인 것과 리뷰에서 찾은 반례다.
"""

import pytest
from probiofit_backend.strain_token import (
    Strain,
    StrainMatcher,
    accession_key,
    accession_tokens,
    designation_key,
)

LB = ("Lactobacillus x",)  # 이전 속 Lactobacillus
LGG = Strain("lrh-gg", "Lacticaseibacillus", "rhamnosus", None, "GG", ("ATCC 53103",), LB)
LRH_IDCC = Strain("lrh-idcc3201", "Lacticaseibacillus", "rhamnosus", None, "IDCC 3201", (), LB)
BB12 = Strain("ban-bb12", "Bifidobacterium", "animalis", "lactis", "BB-12", ("DSM 15954",))
BBR = Strain("bbr-idcc4401", "Bifidobacterium", "breve", None, "IDCC 4401")
BBR_B3 = Strain("bbr-b3", "Bifidobacterium", "breve", None, "B-3")
LPL = Strain("lpl-299v", "Lactiplantibacillus", "plantarum", None, "299v", ("DSM 9843",), LB)
LCA = Strain("lpa-431", "Lacticaseibacillus", "paracasei", None, "431", (), LB)
BSN = Strain("bsu-natto", "Bacillus", "subtilis", None, None, ("ATCC 15245",))
CNCM = Strain("lpa-cncm", "Lacticaseibacillus", "paracasei", None, None, ("CNCM I-1572",), LB)
LRE = Strain("lre-6475", "Limosilactobacillus", "reuteri", None, None, ("ATCC PTA-6475",), LB)
KCTC = Strain("lpl-kctc", "Lactiplantibacillus", "plantarum", None, None, ("KCTC 13068BP",), LB)
MATCHER = StrainMatcher([LGG, LRH_IDCC, BB12, BBR, BBR_B3, LPL, LCA, BSN, CNCM, LRE, KCTC])


def ids(text):
    return [m.strain_id for m in MATCHER.match(text)]


@pytest.mark.parametrize(
    ("token", "key"),
    [
        ("ATCC 53103", "ATCC53103"),
        ("ATCC53103", "ATCC53103"),
        ("atcc-53103", "ATCC53103"),
        ("ATCC PTA-6475", "ATCCPTA6475"),
        ("ATCC No. 53103", "ATCC53103"),
        ("CNCM I-1572", "CNCMI1572"),
        ("CNCM I 1572", "CNCMI1572"),
        ("DSMZ 17938", "DSM17938"),
        ("CGMCC 1.3724", "CGMCC1.3724"),
        ("KCTC 13068BP", "KCTC13068BP"),
        ("KCCM 10123P", "KCCM10123P"),
        ("IDCC 4401", None),  # 회사 균주 코드는 기탁번호가 아님
        ("ATCC", None),
        ("GG", None),
    ],
)
def test_accession_key(token, key):
    assert accession_key(token) == key


def test_accession_tokens_keep_source_substring():
    text = "Bacillus subtilis natto (ATCC15245)배양분말, Lactobacillus(DSM-17938)"
    assert accession_tokens(text) == [("ATCC15245", "ATCC15245"), ("DSM17938", "DSM-17938")]


@pytest.mark.parametrize(
    "text",
    [
        "XATCC 53103",  # 접두어 앞이 영숫자
        "ATCC 531030",  # 번호가 더 김
        "ATCC 5310",  # 번호가 짧음
        "ATCC 53103A1",  # 뒤에 영숫자가 이어짐
        "ATCC 53103.5",
        "DSM 1595",
        "KCTC 13068",  # 접미사 BP 없음: 정확 일치가 아니므로 놓친다(안전 쪽)
        "ATCC PTA 647",
    ],
)
def test_accession_near_miss_is_not_l1(text):
    assert ids(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("덱스트린, Bacillus subtilis natto (ATCC15245)배양분말", ["bsu-natto"]),
        ("Lactobacillus rhamnosus(GG)(락토바실러스람노서스6.4%", ["lrh-gg"]),
        ("락토바실러스 람노서스(LGG) ATCC 53103", ["lrh-gg"]),
        ("L. rhamnosus LGG", ["lrh-gg"]),  # 별칭
        ("L. rhamnosus strain GG", ["lrh-gg"]),
        ("Bifidobacterium animalis spp. lactis(BB-12)(비피도박테리움락티스4.6%", ["ban-bb12"]),
        ("Bifidobacterium animalis ssp, lactis BB-12 3.0x10^10 CFU/g", ["ban-bb12"]),
        ("Bifidobacterium lactis BB12", ["ban-bb12"]),
        ("B. lactis BB–12", ["ban-bb12"]),  # en dash
        ("B.breve IDCC 4401(BBR4401) 열처리배양", ["bbr-idcc4401"]),
        ("L. rhamnosus IDCC 3201 열처리배양건조물(RHT®)", ["lrh-idcc3201"]),
        ("Lactobacillus paracasei CNCM I 1572", ["lpa-cncm"]),
        ("Lactobacillus paracasei 431", ["lpa-431"]),
        ("Lactiplantibacillus plantarum 299v", ["lpl-299v"]),
        ("L. reuteri ATCC PTA 6475", ["lre-6475"]),
        ("L. plantarum KCTC 13068BP", ["lpl-kctc"]),
        ("B. breve B-3 분말", ["bbr-b3"]),
        ("L. rhamnosus GG, B. lactis BB-12", ["ban-bb12", "lrh-gg"]),
    ],
)
def test_l1_matches(text, expected):
    assert ids(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "비타민 B-3, 나이아신",  # B-3: 종명 문맥 없음
        "비타민 B12(고시형)",  # BB-12와 다름
        "난황(EGG) 분말",  # GG가 단어 안에 있음
        "Lactobacillus rhamnosus 3 × 10^10 CFU/g",  # 종만 있음 → L2 몫
        "Lactobacillus plantarum IDCC 3201",  # 명칭은 같지만 종이 다름
        "B. breve IDCC 44010",  # 명칭 뒤에 숫자가 이어짐
        "Lactobacillus rhamnosus GGA",
        "Lactobacillus paracasei(4.31%)",  # 함량 수치(431 아님)
        "L. paracasei 4 3 1억",
        "L. paracasei 431%",
        "Lactobacillus rhamnosus GG-5",
        "B. breve B-3.5x10^9 CFU",
        "Lactococcus lactis BB-12",  # 다른 속의 같은 종소명
        "lactococcus lactis BB-12",  # 소문자 속명
        "B. animalis subsp. animalis BB-12",  # 다른 아종
        "Enterococcus breve B-3",
        "rhamnosus",
        "",
        None,
    ],
)
def test_false_positive_examples_are_not_l1(text):
    assert ids(text) == []


def test_match_basis_prefers_accession_and_keeps_source_string():
    [m] = MATCHER.match("L. rhamnosus GG (ATCC 53103)")
    assert (m.basis, m.token, m.matched_source_string) == ("accession", "ATCC53103", "ATCC 53103")
    [m] = MATCHER.match("원료: Lactobacillus rhamnosus(GG)(6.4%)")
    assert (m.basis, m.token) == ("designation", "GG")
    assert m.matched_source_string == "Lactobacillus rhamnosus(GG)"


def test_kb_token_errors_are_reported_not_fatal():
    m = StrainMatcher(
        [
            Strain("a", "Lacticaseibacillus", "rhamnosus", None, None, ("ATCC 53103", "GG")),
            Strain("b", "Lacticaseibacillus", "rhamnosus", None, None, ("ATCC53103",)),
        ]
    )
    assert m.invalid_tokens == [("a", "GG")]
    assert m.conflicts == {"ATCC53103": ["a", "b"]}
    assert m.match("ATCC 53103") == []  # 둘 이상에 걸린 기탁번호로는 L1을 만들지 않음


def test_designation_key():
    assert designation_key("BB-12") == designation_key("bb 12") == "BB12"
    assert designation_key("LGG") == "GG"
