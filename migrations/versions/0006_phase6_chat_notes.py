"""Add Phase6 note idempotency constraint."""

from collections.abc import Sequence

from alembic import op

revision: str = "0006_phase6_chat_notes"
down_revision: str | None = "0005_phase4_indexing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_notes_project_source_message",
        "notes",
        ["project_id", "source_message_id"],
        unique=True,
        postgresql_where="source_message_id IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_index("uq_notes_project_source_message", table_name="notes")
