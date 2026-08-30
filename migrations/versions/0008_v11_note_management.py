"""Add V1.1 note additions and answer mode snapshot."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_v11_note_management"
down_revision: str | None = "0007_v11_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("notes", sa.Column("addition", sa.Text()))
    op.add_column(
        "notes",
        sa.Column(
            "answer_mode",
            postgresql.ENUM(name="answer_mode", create_type=False),
            nullable=False,
            server_default="knowledge_base",
        ),
    )
    op.execute(
        "UPDATE notes SET answer_mode = messages.answer_mode "
        "FROM chat_messages AS messages "
        "WHERE notes.source_message_id = messages.id AND messages.answer_mode IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("notes", "answer_mode")
    op.drop_column("notes", "addition")
