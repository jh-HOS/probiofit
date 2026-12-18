"""입력·결과 표시 설정 초안."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

SECTIONS = (
    "'strains','publications','evidence_links','grades','approvals','warnings',"
    "'products','product_strain_links'"
)


def _sections(values: str) -> None:
    op.execute("ALTER TABLE draft DROP CONSTRAINT draft_section_check")
    op.execute(
        f"ALTER TABLE draft ADD CONSTRAINT draft_section_check CHECK (section IN ({values}))"
    )


def upgrade() -> None:
    _sections(SECTIONS + ",'display'")


def downgrade() -> None:
    _sections(SECTIONS)
