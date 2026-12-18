"""초안·내부 검수 상태 저장(C5, PRD 부록 C.2·C.3). 승인·발행은 git PR이 맡는다.

- draft: kb.json 섹션 단위 변경 초안. 검수 완료(reviewed)는 작성자가 아닌 사람만.
- draft_event: 생성·수정·상태 전이 이력(append-only, 감사 이력).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-09
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE draft (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    section     text NOT NULL CHECK (section IN
                ('strains', 'publications', 'evidence_links', 'grades', 'approvals',
                 'warnings', 'products', 'product_strain_links')),
    entity_key  text NOT NULL CHECK (entity_key ~ '\S' AND length(entity_key) <= 200),
    action      text NOT NULL CHECK (action IN ('upsert', 'delete')),
    payload     jsonb CHECK (jsonb_typeof(payload) = 'object'),
    author      text NOT NULL CHECK (author ~ '\S'),
    status      text NOT NULL DEFAULT 'draft' CHECK (status IN
                ('draft', 'in_review', 'changes_requested', 'reviewed', 'withdrawn')),
    reviewer    text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    CHECK ((action = 'delete') = (payload IS NULL)),
    CHECK (status <> 'reviewed' OR (reviewer IS NOT NULL AND reviewer <> author))
);

CREATE TABLE draft_event (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    draft_id    bigint NOT NULL REFERENCES draft (id),
    kind        text NOT NULL CHECK (kind IN ('create', 'edit', 'transition')),
    from_status text,
    to_status   text NOT NULL,
    actor       text NOT NULL CHECK (actor ~ '\S'),
    note        text,
    payload     jsonb,
    at          timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION draft_event_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'draft_event is append-only';
END;
$$;
CREATE TRIGGER draft_event_append_only BEFORE UPDATE OR DELETE ON draft_event
    FOR EACH ROW EXECUTE FUNCTION draft_event_append_only();
"""

DOWNGRADE = """
DROP TABLE draft_event;
DROP FUNCTION draft_event_append_only();
DROP TABLE draft;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
