"""pg_trgm 후보 제안(SESSION_PLAN B8, PRD §4.2 "검수 대기 후보만 생성", §8 pg_trgm 제안 전용)

- pg_trgm 확장(PG13+ 신뢰 확장이라 DB 소유자가 만들 수 있음).
- product_strain_link.candidate_score: trgm 후보의 word_similarity 점수. trgm 후보에만 둔다.
  후보 잡(trgm_candidates)은 L2로만 만든다. L1 금지는 0003 CHECK. 수준 제약은 B9(L2·L3)에서 정한다.
- 자동 확정 금지: trgm 후보는 pending·publishable false·reviewer 없음으로만 INSERT할 수 있고,
  다른 출처 행을 trgm 후보로(또는 반대로) 바꿀 수 없다. 확정은 그 뒤 사람이 status를 바꿔서만 한다.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-10
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE EXTENSION IF NOT EXISTS pg_trgm;

ALTER TABLE product_strain_link
    ADD COLUMN candidate_score real CHECK (candidate_score > 0 AND candidate_score <= 1),
    ADD CONSTRAINT trgm_candidate_score CHECK
        (candidate_score IS NULL OR source = 'trgm_candidate');

CREATE FUNCTION trgm_candidate_pending_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' AND NEW.source = 'trgm_candidate'
       AND (NEW.status <> 'pending' OR NEW.publishable OR NEW.reviewer IS NOT NULL) THEN
        RAISE EXCEPTION 'trgm_candidate is created as pending only';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.source IS DISTINCT FROM OLD.source
       AND 'trgm_candidate' IN (NEW.source, OLD.source) THEN
        RAISE EXCEPTION 'source cannot change to or from trgm_candidate';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trgm_candidate_pending_only BEFORE INSERT OR UPDATE ON product_strain_link
    FOR EACH ROW EXECUTE FUNCTION trgm_candidate_pending_only();
"""

DOWNGRADE = """
DROP TRIGGER trgm_candidate_pending_only ON product_strain_link;
DROP FUNCTION trgm_candidate_pending_only();
ALTER TABLE product_strain_link
    DROP CONSTRAINT trgm_candidate_score,
    DROP COLUMN candidate_score;
"""
# pg_trgm 확장은 downgrade에서 지우지 않는다(0011 이전부터 있었거나 다른 객체가 쓸 수 있음).


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
