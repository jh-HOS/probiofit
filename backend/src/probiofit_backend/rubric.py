"""루브릭 v1.1 결합 규칙(PRD F-3 C-5). 발행 검증(AC-3.2)에서 쓴다.

1. 후보 = 6개 기준 등급의 최솟값(A > B > C > insufficient).
2. 상한: species_only·multi_strain·accession_unverified ≤ C, opposing_rct ≤ B.
3. 후원 연구 배지는 등급을 바꾸지 않으므로 여기서 다루지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

RUBRIC_VERSION = "1.1"
# 낮은 것 → 높은 것. 인덱스가 곧 순위다.
GRADE_ORDER: tuple[str, ...] = ("insufficient", "C", "B", "A")
CRITERIA: tuple[str, ...] = (
    "design",
    "sample_size",
    "consistency",
    "relevance",
    "specificity",
    "population",
)
CAPS: Mapping[str, str] = {
    "species_only": "C",
    "multi_strain": "C",
    "opposing_rct": "B",
    "accession_unverified": "C",
}

_RANK = {g: i for i, g in enumerate(GRADE_ORDER)}


def combine(criterion_grades: Mapping[str, str], caps_applied: Iterable[str] = ()) -> str:
    """기준별 등급과 적용 상한으로 최종 등급을 계산한다. 입력이 틀리면 ValueError."""
    keys = set(criterion_grades)
    if keys != set(CRITERIA):
        missing = sorted(set(CRITERIA) - keys)
        extra = sorted(keys - set(CRITERIA))
        raise ValueError(f"criterion_grades keys: missing {missing}, unexpected {extra}")
    bad = sorted({g for g in criterion_grades.values() if g not in _RANK})
    if bad:
        raise ValueError(f"unknown grade value(s): {bad}")
    if isinstance(caps_applied, str):
        raise ValueError("caps_applied must be a list of cap names, not a string")
    caps = list(caps_applied)
    unknown = sorted(set(caps) - set(CAPS))
    if unknown:
        raise ValueError(f"unknown cap(s): {unknown}")
    ceilings = [CAPS[c] for c in caps]
    return min([*criterion_grades.values(), *ceilings], key=_RANK.__getitem__)


def final_grade_error(record: Mapping[str, Any]) -> str | None:
    """AC-3.2: 스키마를 통과한 등급 레코드의 final_grade가 결합값과 다르면 오류 문구."""
    if record["rubric_version"] != RUBRIC_VERSION:
        return (
            f"rubric_version {record['rubric_version']} has no combine rule (only {RUBRIC_VERSION})"
        )
    try:
        expected = combine(record["criterion_grades"], record["caps_applied"])
    except ValueError as exc:
        return f"rubric: {exc}"
    if record["final_grade"] != expected:
        return f"final_grade {record['final_grade']} != combined {expected}"
    return None
