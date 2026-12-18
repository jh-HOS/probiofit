import pytest
from probiofit_backend.rubric import (
    CAPS,
    CRITERIA,
    GRADE_ORDER,
    RUBRIC_VERSION,
    combine,
    final_grade_error,
)


def _grades(**overrides: str) -> dict[str, str]:
    """언급되지 않은 기준은 A(최고)로 둔다. 그래야 기대값이 해당 기준·상한에서만 나온다."""
    return {c: overrides.get(c, "A") for c in CRITERIA}


# PRD F-3 경계 테스트 표. (케이스, 기준별 등급, 상한, 최종)
F3_TABLE = [
    ("RCT 2편 n=120 같은 방향 1차 지표", _grades(sample_size="B"), [], "B"),
    ("RCT 1편 n=49", _grades(design="B", sample_size="C"), [], "C"),
    ("RCT 2편 n=200 반대 RCT 1편", _grades(consistency="B"), ["opposing_rct"], "B"),
    ("종 수준 RCT 3편 n=500", _grades(specificity="C"), ["species_only"], "C"),
    ("RCT 2편 n=250 2차 지표만", _grades(relevance="B"), [], "B"),
    ("동물 연구만", _grades(design="insufficient"), [], "insufficient"),
]


@pytest.mark.parametrize(
    ("case", "grades", "caps", "expected"), F3_TABLE, ids=[r[0] for r in F3_TABLE]
)
def test_f3_boundary_table(case, grades, caps, expected):
    assert combine(grades, caps) == expected


@pytest.mark.parametrize("criterion", CRITERIA)
@pytest.mark.parametrize("grade", GRADE_ORDER)
def test_single_criterion_is_minimum(criterion, grade):
    assert combine(_grades(**{criterion: grade})) == grade


# 손으로 계산한 혼합 케이스. (기준 덮어쓰기, 상한, 최종)
MIXED = [
    ({}, [], "A"),
    ({}, ["species_only"], "C"),
    ({}, ["multi_strain"], "C"),
    ({}, ["opposing_rct"], "B"),
    ({}, ["accession_unverified"], "C"),
    ({}, ["opposing_rct", "multi_strain"], "C"),
    ({"sample_size": "B"}, ["opposing_rct"], "B"),
    ({"sample_size": "C"}, ["opposing_rct"], "C"),
    ({"design": "B", "relevance": "B"}, [], "B"),
    ({"design": "B", "population": "C"}, ["opposing_rct"], "C"),
    ({"consistency": "insufficient"}, ["opposing_rct"], "insufficient"),
    ({"design": "insufficient"}, sorted(CAPS), "insufficient"),
]


@pytest.mark.parametrize(("overrides", "caps", "expected"), MIXED)
def test_mixed_cases(overrides, caps, expected):
    assert combine(_grades(**overrides), caps) == expected


@pytest.mark.parametrize("cap", sorted(CAPS))
@pytest.mark.parametrize("grade", GRADE_ORDER)
def test_cap_never_raises(cap, grade):
    capped = combine(_grades(design=grade), [cap])
    assert GRADE_ORDER.index(capped) <= GRADE_ORDER.index(grade)


@pytest.mark.parametrize(
    ("grades", "caps", "match"),
    [
        ({c: "A" for c in CRITERIA[:-1]}, [], "missing"),
        ({**_grades(), "sponsor": "A"}, [], "unexpected"),
        (_grades(design="D"), [], "unknown grade"),
        (_grades(design="a"), [], "unknown grade"),
        (_grades(), ["industry_sponsored"], "unknown cap"),
        (_grades(), "species_only", "not a string"),
    ],
)
def test_invalid_input_raises(grades, caps, match):
    with pytest.raises(ValueError, match=match):
        combine(grades, caps)


def _record(**fields):
    base = {
        "criterion_grades": _grades(sample_size="B"),
        "caps_applied": [],
        "final_grade": "B",
        "rubric_version": RUBRIC_VERSION,
    }
    return {**base, **fields}


def test_final_grade_error():
    assert final_grade_error(_record()) is None
    assert final_grade_error(_record(caps_applied=["species_only"], final_grade="C")) is None
    assert final_grade_error(_record(final_grade="A")) == "final_grade A != combined B"
    assert (
        final_grade_error(_record(caps_applied=["species_only"])) == "final_grade B != combined C"
    )
    assert "unknown cap" in final_grade_error(_record(caps_applied=["nope"]))


def test_final_grade_error_rejects_other_rubric_version():
    assert "has no combine rule" in final_grade_error(_record(rubric_version="1.2"))
