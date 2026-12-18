"""approval.domains: 개별인정형 기능성이 관련된 도메인(F4, PRD §5.3 정렬 3순위·부록 A).

큐레이터가 인정 문구를 보고 기록한다. 고시형은 순위에 영향이 없으므로 비워 둔다.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-09
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE approval ADD COLUMN domains text[] NOT NULL DEFAULT '{}' "
        "CHECK (domains <@ ARRAY['D1', 'D2', 'D3', 'D4']::text[])"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE approval DROP COLUMN domains")
