"""적재 게이트(PRD §4 서두 상태표, §4.4)와 source_registry 초기 행 S1~S10

판정은 SQL 함수 ingest_gate() 한 곳에만 둔다. raw_record 트리거와 Python 적재 API
(probiofit_backend.ingest_gate)가 같은 함수를 부른다.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UPGRADE = r"""
-- 허용이면 NULL, 거부면 사유 문자열을 돌려준다.
CREATE FUNCTION ingest_gate(p_source_id text) RETURNS text
LANGUAGE plpgsql STABLE AS $$
DECLARE
    r source_registry%ROWTYPE;
BEGIN
    SELECT * INTO r FROM source_registry WHERE source_id = p_source_id;
    IF NOT FOUND THEN
        RETURN 'unregistered source ' || coalesce(p_source_id, 'NULL');
    END IF;
    CASE r.ingest_allowed
        WHEN 'confirmed' THEN
            RETURN NULL;
        WHEN 'unverified' THEN
            -- 미확인이어도 S1~S5는 내부 데이터로 적재 허용, S6~S10은 거부.
            IF r.source_id IN ('S1', 'S2', 'S3', 'S4', 'S5') THEN
                RETURN NULL;
            END IF;
            RETURN r.source_id || ' ingest_allowed=unverified (only S1-S5 may ingest unverified)';
        WHEN 'restricted' THEN
            -- 약관이 허용하는 범위를 evidence_note에 적은 경우에만 적재.
            IF nullif(btrim(r.evidence_note), '') IS NOT NULL THEN
                RETURN NULL;
            END IF;
            RETURN r.source_id || ' ingest_allowed=restricted without evidence_note scope';
        ELSE
            RETURN r.source_id || ' ingest_allowed=' || r.ingest_allowed;
    END CASE;
END;
$$;

CREATE FUNCTION raw_record_ingest_gate() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    reason text := ingest_gate(NEW.source_id);
BEGIN
    IF reason IS NOT NULL THEN
        RAISE EXCEPTION 'ingest denied: %', reason USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER raw_record_ingest_gate BEFORE INSERT ON raw_record
    FOR EACH ROW EXECUTE FUNCTION raw_record_ingest_gate();

-- 초기 상태: 약관 미확인(checked_at NULL). fallback_mode는 §4 서두 기본값,
-- 기본값이 정해지지 않은 소스는 스키마 기본 exclude(L-S5 등 확인 후 갱신).
INSERT INTO source_registry (source_id, name, tier, fallback_mode, refresh_cadence) VALUES
    ('S1', '건강기능식품의 기준 및 규격(고시) 프로바이오틱스 고시형 원료', 'required',
     'ids_links_only', NULL),
    ('S2', 'WGO Global Guideline Probiotics and Prebiotics (2023)', 'required',
     'reading_list_only', NULL),
    ('S3', '식품안전나라 C003 품목제조신고(원재료)', 'required', 'names_ids_links', NULL),
    ('S4', '식품안전나라 I-0040 개별인정형 원료 인정현황', 'required', 'ids_links_only', NULL),
    ('S5', 'PubMed E-utilities', 'required', 'exclude', NULL),
    ('S6', 'NIH ODS Probiotics Health Professional fact sheet', 'recommended', 'exclude', NULL),
    ('S7', 'DUR 품목정보(공공데이터포털)', 'recommended', 'exclude', NULL),
    ('S8', '공공데이터포털 식약처_건강기능식품정보', 'extended', 'exclude', NULL),
    ('S9', 'ClinicalTrials.gov API v2', 'extended', 'exclude', NULL),
    ('S10', 'KNHANES 원시자료', 'extended', 'exclude', NULL);
"""

DOWNGRADE = """
DROP TRIGGER raw_record_ingest_gate ON raw_record;
DROP FUNCTION raw_record_ingest_gate();
DROP FUNCTION ingest_gate(text);
DELETE FROM source_registry WHERE source_id IN
    ('S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9', 'S10');
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
