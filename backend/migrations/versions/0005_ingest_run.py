"""수집 실행 기록(B1): 전체·증분 실행마다 API 총 행 수, 호출 수, 적재 수, 재개 위치

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE ingest_run (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id       text NOT NULL REFERENCES source_registry (source_id),
    mode            text NOT NULL CHECK (mode IN ('full', 'incremental')),
    params          jsonb NOT NULL DEFAULT '{}',
    status          text NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'completed', 'partial', 'failed')),
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    api_total_count integer CHECK (api_total_count >= 0),
    calls           integer NOT NULL DEFAULT 0 CHECK (calls >= 0),
    fetched         integer NOT NULL DEFAULT 0 CHECK (fetched >= 0),
    inserted        integer NOT NULL DEFAULT 0 CHECK (inserted >= 0),
    next_start      integer CHECK (next_start >= 1),
    error           text,
    CHECK (status <> 'partial' OR next_start IS NOT NULL),
    CHECK (status = 'running' OR finished_at IS NOT NULL)
);
"""

DOWNGRADE = "DROP TABLE ingest_run;"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
