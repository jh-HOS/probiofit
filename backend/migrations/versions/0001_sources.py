"""소스 등록부와 원천 보관(PRD 부록 A source_registry, §4.2 raw_*)

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

PERMISSION = "('confirmed', 'unverified', 'restricted', 'denied')"

UPGRADE = f"""
CREATE TABLE source_registry (
    source_id            text PRIMARY KEY CHECK (source_id ~ '^S([1-9]|10)$'),
    name                 text NOT NULL,
    tier                 text NOT NULL CHECK (tier IN ('required', 'recommended', 'extended')),
    url                  text,
    ingest_allowed       text NOT NULL DEFAULT 'unverified' CHECK (ingest_allowed IN {PERMISSION}),
    redistribute_allowed text NOT NULL DEFAULT 'unverified'
                         CHECK (redistribute_allowed IN {PERMISSION}),
    fallback_mode        text NOT NULL DEFAULT 'exclude' CHECK (fallback_mode IN
                         ('none', 'names_ids_links', 'ids_links_only', 'reading_list_only',
                          'exclude')),
    terms_url            text,
    checked_at           date,
    checked_by           text,
    evidence_note        text,
    refresh_cadence      text
);

-- 원천 응답 보관. 같은 내용 재수집은 (source_id, external_id, content_sha256)로 멱등.
-- PubMed 초록은 payload에 넣지 않는다(B6에서 검사).
CREATE TABLE raw_record (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id      text NOT NULL REFERENCES source_registry (source_id),
    external_id    text NOT NULL,
    payload        jsonb NOT NULL,
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{{64}}$'),
    fetched_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, external_id, content_sha256)
);
"""

DOWNGRADE = """
DROP TABLE raw_record;
DROP TABLE source_registry;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
