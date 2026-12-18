"""등급 레코드 API(C2, PRD F-3): 평가자별 독립 평가 보존, grade에 pmids·rationale 추가

- grade_assessment: 평가자 1인의 기준별 등급과 메모(F-3 4단계). κ 계산(C4)용으로 보존하고,
  조정 뒤에는 grade_id만 한 번 채울 수 있다(append-only).
- grade.pmids·rationale: F-3 버전 관리 필드. 불충분이 아니면 PMID 1개 이상(AC-3.1).
  기존 행은 검사하지 않는다(NOT VALID).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-09
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE grade
    ADD COLUMN pmids     text[] NOT NULL DEFAULT '{}',
    ADD COLUMN rationale text;
ALTER TABLE grade ADD CONSTRAINT grade_pmids_required
    CHECK (final_grade = 'insufficient' OR cardinality(pmids) >= 1) NOT VALID;

CREATE TABLE grade_assessment (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    strain_id        text NOT NULL REFERENCES strain (id),
    domain           text NOT NULL CHECK (domain IN ('D1', 'D2', 'D3', 'D4')),
    grader_id        text NOT NULL CHECK (grader_id ~ '\S'),
    criterion_grades jsonb NOT NULL CHECK (criterion_grades ?& ARRAY
                     ['design', 'sample_size', 'consistency', 'relevance', 'specificity',
                      'population']),
    note             text,
    rubric_version   text NOT NULL CHECK (rubric_version ~ '^\d+\.\d+$'),
    assessed_at      timestamptz NOT NULL DEFAULT now(),
    grade_id         bigint REFERENCES grade (id)
);
-- 조정 전에는 (균주, 도메인, 평가자)마다 열린 평가 1건
CREATE UNIQUE INDEX grade_assessment_one_open
    ON grade_assessment (strain_id, domain, grader_id) WHERE grade_id IS NULL;

CREATE FUNCTION grade_assessment_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'grade_assessment is append-only';
    END IF;
    IF OLD.grade_id IS NOT NULL
       OR (to_jsonb(NEW) - 'grade_id') IS DISTINCT FROM (to_jsonb(OLD) - 'grade_id') THEN
        RAISE EXCEPTION 'grade_assessment is append-only: only grade_id may be set once';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER grade_assessment_append_only BEFORE UPDATE OR DELETE ON grade_assessment
    FOR EACH ROW EXECUTE FUNCTION grade_assessment_append_only();
"""

DOWNGRADE = """
DROP TABLE grade_assessment;
DROP FUNCTION grade_assessment_append_only();
ALTER TABLE grade DROP CONSTRAINT grade_pmids_required;
ALTER TABLE grade DROP COLUMN rationale, DROP COLUMN pmids;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
