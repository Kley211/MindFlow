"""Persist account lockout state."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_v2_account_lockout"
down_revision: str | None = "0011_v2_resource_ownership"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_count")
