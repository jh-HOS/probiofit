"""B4 학명 정규화(AC-2.3): 구·신 학명·약어를 같은 종으로, 모호한 약어는 거부."""

import pytest
from probiofit_backend.species import AmbiguousName, SpeciesNormalizer, UnknownName

MAPPING = {
    "Lactobacillus rhamnosus": "Lacticaseibacillus rhamnosus",
    "Lactobacillus plantarum": "Lactiplantibacillus plantarum",
}
KNOWN = ["Lactococcus lactis", "Bifidobacterium animalis subsp. lactis", "Lactobacillus gasseri"]
NORM = SpeciesNormalizer(MAPPING, KNOWN)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Lacticaseibacillus rhamnosus", "Lacticaseibacillus rhamnosus"),
        ("Lactobacillus rhamnosus", "Lacticaseibacillus rhamnosus"),  # 구 학명
        ("lactobacillus  RHAMNOSUS", "Lacticaseibacillus rhamnosus"),  # 대소문자·공백
        ("L. rhamnosus", "Lacticaseibacillus rhamnosus"),  # 약어(구·신 모두 L)
        ("L.plantarum", "Lactiplantibacillus plantarum"),
        ("Lc. lactis", "Lactococcus lactis"),  # 두 글자 약어
        ("B. animalis ssp. lactis", "Bifidobacterium animalis subsp. lactis"),
        ("Bifidobacterium animalis subsp lactis", "Bifidobacterium animalis subsp. lactis"),
        ("L. gasseri", "Lactobacillus gasseri"),
    ],
)
def test_normalize(name, expected):
    assert NORM.normalize(name) == expected


@pytest.mark.parametrize(
    "name", ["L. lactis", "B. animalis subsp. lactis x", "Lc. casei", "Lt. rhamnosus"]
)
def test_abbreviation_outside_table_is_rejected(name):
    # L.은 Lactobacillus라 Lactococcus lactis로 확정하지 않는다(옛 Lactobacillus lactis와 모호).
    # Lc.는 Lactococcus뿐이라 Lacticaseibacillus casei가 되지 않는다.
    with pytest.raises((AmbiguousName, UnknownName)):
        NORM.normalize(name)
    if name == "L. lactis":
        with pytest.raises(AmbiguousName):
            NORM.normalize(name)


def test_subspecies_spelling():
    assert NORM.normalize("B. animalis ssp lactis") == "Bifidobacterium animalis subsp. lactis"
    with pytest.raises(UnknownName):
        NORM.normalize("Bifidobacterium animalis subspecies lactis")


@pytest.mark.parametrize("name", ["L. reuteri", "Bacillus coagulans", "rhamnosus", "X. y"])
def test_unknown(name):
    with pytest.raises(UnknownName):
        NORM.normalize(name)


def test_former_names():
    assert NORM.former_names("Lacticaseibacillus rhamnosus") == ["Lactobacillus rhamnosus"]
    assert NORM.former_names("Lactobacillus gasseri") == []
