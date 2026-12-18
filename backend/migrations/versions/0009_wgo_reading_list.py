"""L-S2(WGO 2023 이용 조건) 결과 기록과 PMID 읽기 목록 행 허용(PRD §4.1 S2, §4.4, §4.6 iii).

WGO Guidelines Re-Use Policy는 허가 없는 일부 재게시를 금지하고 발췌본을 허용하지 않는다.
그래서 S2는 `reading_list_only`로 확정한다: WGO 텍스트(균주 표기·적응증·근거 수준)는 저장하지
않고 인용 문헌 PMID만 wgo_seed_row 후보로 둔다. 그런 행은 strain_text가 없으므로 NULL을 허용하되,
텍스트 열이 하나라도 있으면 기존처럼 strain_text가 있어야 한다.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

EVIDENCE = (
    "L-S2 2026-12-10 확인(B5). Guidelines Re-Use Policy: 저작권은 WGO 보유, "
    "개인 용도 내려받기·인쇄만 허용, 일부라도 허가 없이 재게시 금지, "
    "재게시 허가 시에도 발췌·축약본 불허. 사이트 이용 약관 페이지는 없음(/terms-of-use 404). "
    "적재 범위: 인용 문헌 PMID와 팀 도메인 매핑만, WGO 텍스트·근거 수준 저장 금지, "
    "KB·공개 화면 배포 금지."
)

UPGRADE = f"""
ALTER TABLE wgo_seed_row ALTER COLUMN strain_text DROP NOT NULL;
ALTER TABLE wgo_seed_row ADD CONSTRAINT wgo_seed_row_reading_list CHECK (
    strain_text IS NOT NULL OR (
        cardinality(cited_pmids) > 0
        AND indication_text IS NULL
        AND wgo_evidence_level_text IS NULL
        AND cardinality(cited_refs) = 0
        AND normalized_strain_id IS NULL
    )
);
UPDATE source_registry SET
    url = 'https://www.worldgastroenterology.org/guidelines/probiotics-and-prebiotics',
    ingest_allowed = 'restricted',
    redistribute_allowed = 'denied',
    fallback_mode = 'reading_list_only',
    terms_url = 'https://www.worldgastroenterology.org/guidelines/guidelines-re-use-policy',
    checked_at = DATE '2026-12-10',
    checked_by = 'B5',
    evidence_note = '{EVIDENCE}',
    refresh_cadence = '가이드라인 개정 시'
WHERE source_id = 'S2';
"""

DOWNGRADE = """
DELETE FROM wgo_seed_row WHERE strain_text IS NULL;
ALTER TABLE wgo_seed_row DROP CONSTRAINT wgo_seed_row_reading_list;
ALTER TABLE wgo_seed_row ALTER COLUMN strain_text SET NOT NULL;
UPDATE source_registry SET url = NULL, ingest_allowed = 'unverified',
    redistribute_allowed = 'unverified', fallback_mode = 'reading_list_only', terms_url = NULL,
    checked_at = NULL, checked_by = NULL, evidence_note = NULL, refresh_cadence = NULL
WHERE source_id = 'S2';
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
