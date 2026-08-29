"""Add the document job lookup index.

Revision ID: 0003_job_lookup_index
Revises: 0002_normalize_checks
Create Date: 2026-08-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_job_lookup_index"
down_revision: str | None = "0002_normalize_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_document_jobs_document_created",
        "document_jobs",
        ["document_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_document_jobs_document_created", table_name="document_jobs")
