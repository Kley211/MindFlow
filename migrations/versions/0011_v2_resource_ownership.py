"""Add explicit owner columns to every user resource."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_v2_resource_ownership"
down_revision: str | None = "0010_v2_project_ownership"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")


def _add(table: str) -> None:
    op.add_column(table, sa.Column("owner_id", postgresql.UUID(as_uuid=True), server_default=DEFAULT))


def _finish(table: str) -> None:
    op.alter_column(table, "owner_id", nullable=False)
    op.create_foreign_key(f"fk_{table}_owner_id_users", table, "users", ["owner_id"], ["id"], ondelete="CASCADE")
    op.create_index(f"ix_{table}_owner_id", table, ["owner_id"])


def upgrade() -> None:
    for table in ("documents", "document_jobs", "chat_sessions", "chat_messages", "notes"):
        _add(table)
    op.execute("UPDATE documents d SET owner_id = p.owner_id FROM projects p WHERE d.project_id = p.id")
    op.execute("UPDATE document_jobs j SET owner_id = d.owner_id FROM documents d WHERE j.document_id = d.id")
    op.execute("UPDATE chat_sessions s SET owner_id = p.owner_id FROM projects p WHERE s.project_id = p.id")
    op.execute("UPDATE chat_messages m SET owner_id = s.owner_id FROM chat_sessions s WHERE m.session_id = s.id")
    op.execute("UPDATE notes n SET owner_id = p.owner_id FROM projects p WHERE n.project_id = p.id")
    for table in ("documents", "document_jobs", "chat_sessions", "chat_messages", "notes"):
        _finish(table)


def downgrade() -> None:
    for table in reversed(("documents", "document_jobs", "chat_sessions", "chat_messages", "notes")):
        op.drop_index(f"ix_{table}_owner_id", table_name=table)
        op.drop_constraint(f"fk_{table}_owner_id_users", table, type_="foreignkey")
        op.drop_column(table, "owner_id")
