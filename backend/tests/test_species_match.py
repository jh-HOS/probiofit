"""B9 L2 종 일치: 학명 정확 일치만, 아종·속·약어 규칙, 발효물 제외, 오탐 예제(PRD F-6 L2)."""

import pytest
from probiofit_backend.species_match import SpeciesMatcher, parse_name, strain_names
from probiofit_backend.strain_token import Strain

MAPPING = {
    "Lactobacillus rhamnosus": "Lacticaseibacillus rhamnosus",
    "Lactobacillus plantarum": "Lactiplantibacillus plantarum",
}
STRAINS = [
    Strain("lrh-gg", "Lacticaseibacillus", "rhamnosus", None, "GG"),
    Strain("lpl-299v", "Lactiplantibacillus", "plantarum", None, "299v"),
    Strain(
        "ban-bb12",
        "Bifidobacterium",
        "animalis",
        "lactis",
        "BB-12",
        former_names=("Bifidobacterium lactis",),
    ),
    Strain("lac-ncfm", "Lactobacillus", "acidophilus", None, "NCFM"),
    Strain("lla-x", "Lactococcus", "lactis", None, "X1"),
]
M = SpeciesMatcher(STRAINS, MAPPING)


def ids(text):
    return [m.strain_id for m in M.match(text)]


def test_names_include_mapping_and_former():
    assert strain_names(STRAINS[0], MAPPING) == {
        ("lacticaseibacillus", "rhamnosus", None),
        ("lactobacillus", "rhamnosus", None),
    }
    assert parse_name("Bifidobacterium animalis ssp. lactis") == (
        "bifidobacterium",
        "animalis",
        "lactis",
    )
    assert parse_name("Lactobacillus") is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Lacticaseibacillus rhamnosus(고시형)", ["lrh-gg"]),
        ("Lactobacillus rhamnosus, 덱스트린", ["lrh-gg"]),  # 2021 재분류 표(species_mapping)
        ("LACTOBACILLUS RHAMNOSUS", ["lrh-gg"]),  # 대소문자 무시
        ("L. rhamnosus", ["lrh-gg"]),  # L. = Lactobacillus(이전 이름)
        ("L.plantarum, Lactiplantibacillus plantarum", ["lpl-299v"]),
        ("Bifidobacterium animalis ssp. lactis(고시형)", ["ban-bb12"]),
        ("Bifidobacterium animalis subsp.lactis", ["ban-bb12"]),
        ("B. lactis", ["ban-bb12"]),  # 이전 이름
        ("Lactobacillusacidophilus(고시형)", ["lac-ncfm"]),  # 띄어쓰기 없는 실제 표기
        ("Lactococcus lactis subsp. lactis", ["lla-x"]),  # KB에 아종 없으면 종 일치
        ("Lactococcus lactis", ["lla-x"]),  # 종소명 lactis지만 속이 달라 BB-12는 아님
        (
            "Lactobacillus acidophilus, Bifidobacterium animalis ssp. lactis",
            ["ban-bb12", "lac-ncfm"],
        ),
    ],
)
def test_species_matches(raw, expected):
    assert ids(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "Bifidobacterium animalis(고시형)",  # 아종 없음 → animalis subsp. lactis 확정 불가
        "Bifidobacterium animalis subsp. animalis",  # 다른 아종
        "Lactobacillus casei",  # 속만 같음
        "Lactiplantibacillus plantarum 발효물",  # 발효물은 균주 원료가 아님
        "열처리 Lactobacillus acidophilus 분말",  # 사균
        "Lactobacillus rhamnosusX",  # 종소명이 다른 단어의 일부
        "Lc. rhamnosus",  # Lc. = Lactococcus
        "Sp. plantarum",  # 닫힌 약어 표에 없음
        "락토바실러스 람노서스",  # 한글 표기 미지원(미탐)
        "Lactobacillus spp.",
        "",
        None,
    ],
)
def test_species_non_matches(raw):
    assert ids(raw) == []


def test_exclusion_is_per_item():
    # 같은 원재료의 다른 항목에 있는 "발효물"은 영향을 주지 않는다
    assert ids("Lactobacillus acidophilus(고시형), 대두발효물") == ["lac-ncfm"]


def test_matched_source_string_and_first_mention():
    [m] = M.match("덱스트린, Bifidobacterium animalis ssp. lactis(고시형), B. lactis")
    assert m.matched_source_string == "Bifidobacterium animalis ssp. lactis"


def test_genus_mention_for_l3_analysis():
    assert M.genus_mentioned("Lactobacillus casei")
    assert M.genus_mentioned("bifidobacteriumbreve")
    assert not M.genus_mentioned("Enterococcus faecium, 덱스트린")
    assert not SpeciesMatcher([]).genus_mentioned("Lactobacillus casei")
    assert SpeciesMatcher([]).match("Lactobacillus casei") == []


@pytest.mark.parametrize(
    "raw",
    [
        # 리뷰 반영: 괄호 안 학명도 앞 원료 이름(발효물)과 같은 항목
        "락토바실러스발효물(Lactobacillus plantarum, Lactobacillus rhamnosus)",
        "heat-killed Lactobacillus plantarum",
        "Lactobacillus plantarum lysate",
        "postbiotics(Lactobacillus plantarum)",
        "Lactobacillus plantarum-fermented soy",
        "Lactobacillus plantarum 사멸균",
        # 균주 표지가 붙으면 특정 균주(L1 몫이거나 다른 균주)
        "Lacticaseibacillus rhamnosus HN001",
        "Lactobacillus rhamnosus(KCTC 12202BP)",
        "Lactiplantibacillus plantarum 299v",
        "Lacticaseibacillus rhamnosus strain LGG",
        # 2차 리뷰: 떨어진 표지, 숫자 없는 표지, 전각 괄호
        "Lactobacillus acidophilus Rosell-52",
        "Lactobacillus acidophilus Shirota",
        "Lactiplantibacillus plantarum 8700:2",
        "Lactobacillus rhamnosus(균주명: HN001)",
        "Lactobacillus rhamnosus 균주 HN001",
        "Lacticaseibacillus rhamnosus IDCC 3201",
        "락토바실러스발효물（Lactobacillus plantarum, Lactobacillus rhamnosus）",
        # KB에 아종이 없으면 다른 아종 언급은 아님
        "Lactococcus lactis subsp. cremoris",
    ],
)
def test_review_non_matches(raw):
    assert ids(raw) == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Lactobacillus rhamnosus(고시형), Limosilactobacillus fermentum", ["lrh-gg"]),
        ("Lactiplantibacillus plantarum (CFU 1x10^9)", ["lpl-299v"]),  # 단위는 표지 아님
        ("Lactiplantibacillus plantarum 10^9cfu/g", ["lpl-299v"]),
        ("Lactiplantibacillus plantarum (1g당 22억)", ["lpl-299v"]),
        ("Lactobacillus acidophilus Lactobacillus rhamnosus", ["lac-ncfm", "lrh-gg"]),
        ("Lactobacillus plantarum(Lactobacillus plantarum(200,000cfu/g), 덱스트린)", ["lpl-299v"]),
    ],
)
def test_review_still_matches(raw, expected):
    assert ids(raw) == expected
