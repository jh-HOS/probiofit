"""S5(PubMed) raw_record는 메타데이터 키만 허용(PRD §4.1 S5, OQ-07, PBF-D04 "초록 저장 0")

B6 수집 잡은 ESummary 결과를 pubmed.META_KEYS로 줄여 보관한다. 같은 키 목록을 CHECK로 걸어
잡을 거치지 않은 INSERT에도 초록(abstract 등) 키가 들어가지 못하게 한다. 키를 바꾸면
probiofit_backend.pubmed.META_KEYS와 함께 바꾼다.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-10
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE raw_record ADD CONSTRAINT raw_record_s5_meta_only CHECK (
    source_id <> 'S5' OR (
        jsonb_typeof(payload) = 'object'
        AND payload ? 'pmid'
        AND payload - ARRAY['pmid', 'title', 'journal', 'year', 'doi', 'pubtypes',
                            'design_suggestion'] = '{}'::jsonb
        AND payload->>'pmid' = external_id
    )
);
"""

DOWNGRADE = "ALTER TABLE raw_record DROP CONSTRAINT raw_record_s5_meta_only;"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
