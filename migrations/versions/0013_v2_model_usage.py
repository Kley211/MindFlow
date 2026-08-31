"""Add persistent daily model usage accounting."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_v2_model_usage"
down_revision: str | None = "0012_v2_account_lockout"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_model_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("call_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("token_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("call_count >= 0", name="call_count_nonnegative"),
        sa.CheckConstraint("token_count >= 0", name="token_count_nonnegative"),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_user_model_usage_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_model_usage"),
    )
    op.create_index(
        "uq_user_model_usage_owner_date",
        "user_model_usage",
        ["owner_id", "usage_date"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_user_model_usage_owner_date", table_name="user_model_usage")
    op.drop_table("user_model_usage")
