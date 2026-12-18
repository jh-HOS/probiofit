"""L2 종 일치 연결 출처(SESSION_PLAN B9, PRD F-6 L2, §4.5 D-2)

- product_strain_link.source에 C003_species(C003 원재료 학명 정확 일치)를 더한다.
  이 출처는 L2만이다.
- C003_token(균주 ID 토큰 정확 일치)은 L1만이다. 종 일치를 토큰 출처로 적는 일을 막는다.
- 자동 확정 금지: C003_species는 pending·publishable false·reviewer 없음으로만 INSERT
  (0011과 같은 방식), 다른 출처와 서로 바꿀 수 없음.
- 이전에 C003_token으로 적힌 L2 행은 C003_species로 옮긴 뒤 제약을 건다.
- L3(속)는 만들지 않는다(kb_rate 보고서의 커버리지 분석 전용). 0003 CHECK가 L3 공개를 막는다.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-10
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

UPGRADE = """
UPDATE product_strain_link SET source = 'C003_species'
    WHERE source = 'C003_token' AND match_level = 'L2';
DELETE FROM product_strain_link WHERE source = 'C003_token' AND match_level = 'L3';
ALTER TABLE product_strain_link
    DROP CONSTRAINT product_strain_link_source_check,
    ADD CONSTRAINT product_strain_link_source_check CHECK (source IN
        ('C003_token', 'C003_species', 'manual', 'trgm_candidate')),
    ADD CONSTRAINT species_link_is_l2 CHECK (source <> 'C003_species' OR match_level = 'L2'),
    ADD CONSTRAINT token_link_is_l1 CHECK (source <> 'C003_token' OR match_level = 'L1');

CREATE FUNCTION species_link_pending_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' AND NEW.source = 'C003_species'
       AND (NEW.status <> 'pending' OR NEW.publishable OR NEW.reviewer IS NOT NULL) THEN
        RAISE EXCEPTION 'C003_species is created as pending only';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.source IS DISTINCT FROM OLD.source
       AND 'C003_species' IN (NEW.source, OLD.source) THEN
        RAISE EXCEPTION 'source cannot change to or from C003_species';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER species_link_pending_only BEFORE INSERT OR UPDATE ON product_strain_link
    FOR EACH ROW EXECUTE FUNCTION species_link_pending_only();
"""

# downgrade는 C003_species 행을 검토 상태와 무관하게 지운다(0011에는 이 출처가 없음).
DOWNGRADE = """
DROP TRIGGER species_link_pending_only ON product_strain_link;
DROP FUNCTION species_link_pending_only();
DELETE FROM product_strain_link WHERE source = 'C003_species';
ALTER TABLE product_strain_link
    DROP CONSTRAINT token_link_is_l1,
    DROP CONSTRAINT species_link_is_l2,
    DROP CONSTRAINT product_strain_link_source_check,
    ADD CONSTRAINT product_strain_link_source_check CHECK (source IN
        ('C003_token', 'manual', 'trgm_candidate'));
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
