"""등급 레코드 API(SESSION_PLAN C2, PRD F-3 4·6단계). localhost 전용, 로그인 없음.

흐름: 평가자 2인이 각자 기준별 등급을 POST /grades/assessments로 남긴다(서로 독립).
조정자가 두 평가를 골라 POST /grades로 최종 기준 등급·상한·근거를 확정하면 새 grade 레코드가
추가된다(append-only, 이전 레코드는 is_current=false). 서버가 다음을 검사한다.
- 평가자 2인이 서로 다르고 조정자는 평가자가 아니다(AC-3.3)
- final_grade = 결합 규칙 계산값(AC-3.2, rubric.combine)
- 불충분이 아니면 PMID 1개 이상, 모두 publication에 있다(AC-3.1)
"""

from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from probiofit_backend.api import Conn
from probiofit_backend.rubric import RUBRIC_VERSION, combine

Grade = Literal["A", "B", "C", "insufficient"]
Domain = Literal["D1", "D2", "D3", "D4"]
Cap = Literal["species_only", "multi_strain", "opposing_rct", "accession_unverified"]
PersonId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Pmid = Annotated[str, StringConstraints(pattern=r"^[1-9]\d{0,8}$")]
Semver = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

GRADE_COLS = (
    "id, strain_id, domain, criterion_grades, final_grade, caps_applied, grader_ids, "
    "adjudicator_id, rubric_version, kb_version, llm_suggestion_hash, pmids, rationale, "
    "graded_at, is_current"
)
ASSESSMENT_COLS = (
    "id, strain_id, domain, grader_id, criterion_grades, note, rubric_version, assessed_at, "
    "grade_id"
)

router = APIRouter(prefix="/grades", tags=["grades"])


class CriterionGrades(BaseModel):
    model_config = ConfigDict(extra="forbid")
    design: Grade
    sample_size: Grade
    consistency: Grade
    relevance: Grade
    specificity: Grade
    population: Grade


class AssessmentIn(BaseModel):
    strain_id: Annotated[str, StringConstraints(min_length=1)]
    domain: Domain
    grader_id: PersonId
    criterion_grades: CriterionGrades
    note: Text | None = None


def _unique(values: list[Any]) -> list[Any]:
    if len(set(values)) != len(values):
        raise ValueError("중복 값이 있습니다")
    return values


class GradeIn(BaseModel):
    assessment_ids: Annotated[list[int], Field(min_length=2, max_length=2)]
    adjudicator_id: PersonId
    criterion_grades: CriterionGrades
    caps_applied: list[Cap] = []
    final_grade: Grade | None = None  # 주면 결합값과 같아야 한다. 생략하면 서버가 계산한다
    pmids: list[Pmid] = []
    rationale: Text
    kb_version: Semver
    llm_suggestion_hash: Annotated[str, StringConstraints(max_length=128)] | None = None

    _check_unique = field_validator("assessment_ids", "caps_applied", "pmids")(_unique)


def _row(r: sa.Row[Any]) -> dict[str, Any]:
    return dict(r._mapping)


def _integrity(exc: sa.exc.IntegrityError) -> HTTPException:
    return HTTPException(409, f"DB 제약 위반: {exc.orig}")


@router.post("/assessments", status_code=201)
def create_assessment(body: AssessmentIn, c: Conn) -> dict[str, Any]:
    try:
        row = c.execute(
            sa.text(
                "INSERT INTO grade_assessment (strain_id, domain, grader_id, criterion_grades, "
                "note, rubric_version) VALUES (:strain_id, :domain, :grader_id, "
                f"CAST(:cg AS jsonb), :note, :rv) RETURNING {ASSESSMENT_COLS}"
            ),
            {
                **body.model_dump(exclude={"criterion_grades"}),
                "cg": body.criterion_grades.model_dump_json(),
                "rv": RUBRIC_VERSION,
            },
        ).one()
    except sa.exc.IntegrityError as exc:
        raise _integrity(exc) from None
    return _row(row)


@router.get("/assessments")
def list_assessments(
    c: Conn, strain_id: str | None = None, domain: Domain | None = None, open_only: bool = False
) -> list[dict[str, Any]]:
    rows = c.execute(
        sa.text(
            f"SELECT {ASSESSMENT_COLS} FROM grade_assessment "
            "WHERE (CAST(:s AS text) IS NULL OR strain_id = :s) "
            "AND (CAST(:d AS text) IS NULL OR domain = :d) "
            "AND (NOT :open_only OR grade_id IS NULL) ORDER BY id"
        ),
        {"s": strain_id, "d": domain, "open_only": open_only},
    )
    return [_row(r) for r in rows]


def _check_adjudication(body: GradeIn, assessments: list[dict[str, Any]]) -> str:
    """조정 요청을 검사하고 결합 규칙 최종 등급을 돌려준다. 위반이면 HTTPException."""
    if len(assessments) != 2:
        raise HTTPException(404, f"평가 {body.assessment_ids} 중 없는 것이 있습니다")
    if any(a["grade_id"] is not None for a in assessments):
        raise HTTPException(409, "이미 조정에 쓰인 평가입니다")
    a, b = assessments
    if (a["strain_id"], a["domain"]) != (b["strain_id"], b["domain"]):
        raise HTTPException(422, "두 평가의 (균주, 도메인)이 다릅니다")
    if a["grader_id"] == b["grader_id"]:
        raise HTTPException(422, "평가자 2인이 서로 달라야 합니다(AC-3.3)")
    if body.adjudicator_id in (a["grader_id"], b["grader_id"]):
        raise HTTPException(422, "조정자는 평가자가 아니어야 합니다(AC-3.3)")
    if any(x["rubric_version"] != RUBRIC_VERSION for x in assessments):
        raise HTTPException(422, f"루브릭 {RUBRIC_VERSION} 평가만 조정할 수 있습니다")
    final = combine(body.criterion_grades.model_dump(), body.caps_applied)
    if body.final_grade is not None and body.final_grade != final:
        raise HTTPException(422, f"final_grade {body.final_grade} != 결합값 {final}(AC-3.2)")
    if final != "insufficient" and not body.pmids:
        raise HTTPException(422, f"등급 {final}에는 PMID가 1개 이상 필요합니다(AC-3.1)")
    return final


@router.post("", status_code=201)
def adjudicate(body: GradeIn, c: Conn) -> dict[str, Any]:
    assessments = [
        _row(r)
        for r in c.execute(
            sa.text(
                f"SELECT {ASSESSMENT_COLS} FROM grade_assessment WHERE id = ANY(:ids) "
                "ORDER BY id FOR UPDATE"
            ),
            {"ids": body.assessment_ids},
        )
    ]
    final = _check_adjudication(body, assessments)
    known = c.execute(
        sa.text("SELECT pmid FROM publication WHERE pmid = ANY(:p)"), {"p": body.pmids}
    ).scalars()
    if missing := sorted(set(body.pmids) - set(known)):
        raise HTTPException(422, f"publication에 없는 PMID: {missing}")
    strain_id, domain = assessments[0]["strain_id"], assessments[0]["domain"]
    try:
        c.execute(
            sa.text(
                "UPDATE grade SET is_current = false "
                "WHERE strain_id = :s AND domain = :d AND is_current"
            ),
            {"s": strain_id, "d": domain},
        )
        row = c.execute(
            sa.text(
                "INSERT INTO grade (strain_id, domain, criterion_grades, final_grade, "
                "caps_applied, grader_ids, adjudicator_id, rubric_version, kb_version, "
                "llm_suggestion_hash, pmids, rationale) VALUES (:s, :d, CAST(:cg AS jsonb), "
                ":final, :caps, :graders, :adj, :rv, :kbv, :llm, :pmids, :rationale) "
                f"RETURNING {GRADE_COLS}"
            ),
            {
                "s": strain_id,
                "d": domain,
                "cg": body.criterion_grades.model_dump_json(),
                "final": final,
                "caps": body.caps_applied,
                "graders": [x["grader_id"] for x in assessments],
                "adj": body.adjudicator_id,
                "rv": RUBRIC_VERSION,
                "kbv": body.kb_version,
                "llm": body.llm_suggestion_hash,
                "pmids": body.pmids,
                "rationale": body.rationale,
            },
        ).one()
        c.execute(
            sa.text("UPDATE grade_assessment SET grade_id = :g WHERE id = ANY(:ids)"),
            {"g": row.id, "ids": body.assessment_ids},
        )
    except sa.exc.IntegrityError as exc:
        raise _integrity(exc) from None
    return _row(row)


@router.get("")
def list_grades(
    c: Conn, strain_id: str | None = None, domain: Domain | None = None, current_only: bool = True
) -> list[dict[str, Any]]:
    rows = c.execute(
        sa.text(
            f"SELECT {GRADE_COLS} FROM grade "
            "WHERE (CAST(:s AS text) IS NULL OR strain_id = :s) "
            "AND (CAST(:d AS text) IS NULL OR domain = :d) "
            "AND (NOT :current_only OR is_current) ORDER BY id"
        ),
        {"s": strain_id, "d": domain, "current_only": current_only},
    )
    return [_row(r) for r in rows]


@router.get("/{grade_id}")
def get_grade(grade_id: int, c: Conn) -> dict[str, Any]:
    row = c.execute(
        sa.text(f"SELECT {GRADE_COLS} FROM grade WHERE id = :id"), {"id": grade_id}
    ).first()
    if row is None:
        raise HTTPException(404, f"grade id={grade_id} 없음")
    assessments = c.execute(
        sa.text(f"SELECT {ASSESSMENT_COLS} FROM grade_assessment WHERE grade_id = :id ORDER BY id"),
        {"id": grade_id},
    )
    return {**_row(row), "assessments": [_row(a) for a in assessments]}
