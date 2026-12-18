"""S11 식품안전나라 I0030 건강기능식품 품목제조신고 사항(제품 상세) 등록(사용자 결정 2026-12-16).

포털 상세 화면(기능성·섭취 방법·주의사항·기준규격·보관 방법·성상·유통기한)과 같은 내용을
공식 Open API로 받는다. 포털 스크래핑은 하지 않는다. C003(S3)과 같은 인증키·같은 약관이므로
S3처럼 미확인이어도 내부 적재만 허용하고, 공개 KB에는 넣지 않는다(fallback_mode exclude).
신고번호로 C003 원재료와 합친 최신본은 뷰 product_detail로 본다.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-16
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

GATE = r"""
CREATE OR REPLACE FUNCTION ingest_gate(p_source_id text) RETURNS text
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
            -- 미확인이어도 S1~S5·S11은 내부 데이터로 적재 허용, 나머지는 거부.
            IF r.source_id IN ('S1', 'S2', 'S3', 'S4', 'S5'{extra}) THEN
                RETURN NULL;
            END IF;
            RETURN r.source_id
                || ' ingest_allowed=unverified (only {allowed} may ingest unverified)';
        WHEN 'restricted' THEN
            IF nullif(btrim(r.evidence_note), '') IS NOT NULL THEN
                RETURN NULL;
            END IF;
            RETURN r.source_id || ' ingest_allowed=restricted without evidence_note scope';
        ELSE
            RETURN r.source_id || ' ingest_allowed=' || r.ingest_allowed;
    END CASE;
END;
$$;
"""

NOTE = (
    "2026-12-16 사용자 결정: 포털 스크래핑 대신 C003과 같은 인증키의 I0030 Open API로 제품 상세 "
    "수집. 유산균 키워드 제품만 내부 적재, 공개 KB 미포함. 약관은 S3과 같이 미확인(OQ-04)."
)

UPGRADE = f"""
ALTER TABLE source_registry DROP CONSTRAINT source_registry_source_id_check;
ALTER TABLE source_registry ADD CONSTRAINT source_registry_source_id_check
    CHECK (source_id ~ '^S([1-9]|1[01])$');
INSERT INTO source_registry (source_id, name, tier, fallback_mode, url, evidence_note) VALUES
    ('S11', '식품안전나라 I0030 건강기능식품 품목제조신고 사항(제품 상세)', 'extended', 'exclude',
     'http://openapi.foodsafetykorea.go.kr/api/{{key}}/I0030/json/1/1000', '{NOTE}');
{GATE.format(extra=", 'S11'", allowed="S1-S5, S11")}
CREATE VIEW product_detail AS
SELECT d.external_id AS report_no, d.payload AS detail, r.payload->>'RAWMTRL_NM' AS c003_rawmtrl,
       d.fetched_at
FROM (SELECT DISTINCT ON (external_id) external_id, payload, fetched_at FROM raw_record
      WHERE source_id = 'S11' ORDER BY external_id, fetched_at DESC, id DESC) d
LEFT JOIN (SELECT DISTINCT ON (external_id) external_id, payload FROM raw_record
           WHERE source_id = 'S3' ORDER BY external_id, fetched_at DESC, id DESC) r
       ON r.external_id = d.external_id;
"""

DOWNGRADE = f"""
DROP VIEW product_detail;
{GATE.format(extra="", allowed="S1-S5")}
DELETE FROM raw_record WHERE source_id = 'S11';
DELETE FROM ingest_run WHERE source_id = 'S11';
DELETE FROM source_registry WHERE source_id = 'S11';
ALTER TABLE source_registry DROP CONSTRAINT source_registry_source_id_check;
ALTER TABLE source_registry ADD CONSTRAINT source_registry_source_id_check
    CHECK (source_id ~ '^S([1-9]|10)$');
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
