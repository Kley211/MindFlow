"""Assign every existing project to the initial V2 administrator."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_v2_project_ownership"
down_revision: str | None = "0009_v2_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("owner_id", postgresql.UUID(as_uuid=True), server_default=sa.text("'00000000-0000-0000-0000-000000000001'::uuid")))
    op.execute("UPDATE projects SET owner_id = '00000000-0000-0000-0000-000000000001' WHERE owner_id IS NULL")
    op.alter_column("projects", "owner_id", nullable=False)
    op.create_foreign_key("fk_projects_owner_id_users", "projects", "users", ["owner_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_projects_owner_updated", "projects", ["owner_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("ix_projects_owner_updated", table_name="projects")
    op.drop_constraint("fk_projects_owner_id_users", "projects", type_="foreignkey")
    op.drop_column("projects", "owner_id")
