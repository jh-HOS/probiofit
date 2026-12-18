"""스토어 심사 상태 수동 기록(D5, PRD 부록 C.2 운영 현황 iteration 5f).

스토어 심사 상태는 API로 읽지 않고 운영자가 대시보드에서 입력한다. 행을 고치지 않고 쌓으며
(append-only), 채널별 가장 최근 행이 현재 상태다.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-10
"""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE store_review (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel     text NOT NULL CHECK (channel IN ('ios', 'android')),
    app_version text NOT NULL CHECK (app_version ~ '^\d+\.\d+\.\d+$'),
    status      text NOT NULL CHECK (status IN
                ('not_submitted', 'in_review', 'approved', 'rejected', 'released')),
    actor       text NOT NULL CHECK (actor ~ '\S' AND length(actor) <= 64),
    note        text CHECK (length(note) <= 2000),
    at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX store_review_channel_at ON store_review (channel, at DESC, id DESC);
"""

DOWNGRADE = "DROP TABLE store_review;"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
