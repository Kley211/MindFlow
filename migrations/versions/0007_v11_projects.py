"""Add the V1.1 Project parent entity and foreign keys."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_v11_projects"
down_revision: str | None = "0006_phase6_chat_notes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="active"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("length(btrim(name)) > 0", name="name_nonempty"),
        sa.CheckConstraint("status IN ('active', 'deleting')", name="status_supported"),
    )
    op.create_index("ix_projects_updated", "projects", ["updated_at"])

    bind = op.get_bind()
    project_ids = bind.execute(
        sa.text(
            "SELECT project_id FROM documents UNION SELECT project_id FROM chat_sessions "
            "UNION SELECT project_id FROM notes"
        )
    ).scalars()
    for index, project_id in enumerate(project_ids, start=1):
        bind.execute(
            sa.text(
                "INSERT INTO projects (id, name, description, status) "
                "VALUES (:id, :name, :description, 'active') ON CONFLICT (id) DO NOTHING"
            ),
            {
                "id": project_id,
                "name": f"Imported project {index}",
                "description": "Created automatically while upgrading to MindFlow V1.1.",
            },
        )

    for table in ("documents", "chat_sessions", "notes"):
        op.create_foreign_key(
            f"fk_{table}_project_id_projects",
            table,
            "projects",
            ["project_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    for table in ("notes", "chat_sessions", "documents"):
        op.drop_constraint(f"fk_{table}_project_id_projects", table, type_="foreignkey")
    op.drop_index("ix_projects_updated", table_name="projects")
    op.drop_table("projects")
