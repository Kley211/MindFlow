"""Add Phase3 document extraction state.

Revision ID: 0004_document_extraction_state
Revises: 0003_job_lookup_index
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_document_extraction_state"
down_revision: str | None = "0003_job_lookup_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    stage = postgresql.ENUM(
        "queued",
        "extracting",
        "ocr",
        "finalizing",
        "completed",
        "failed",
        name="document_job_stage",
    )
    stage.create(op.get_bind())
    op.add_column("documents", sa.Column("extraction_file_key", sa.String(32)))
    op.add_column("documents", sa.Column("extraction_version", sa.Text()))
    op.add_column("documents", sa.Column("extraction_summary_json", postgresql.JSONB()))
    op.add_column("documents", sa.Column("extracted_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint(
        "uq_documents_extraction_file_key", "documents", ["extraction_file_key"]
    )
    op.create_check_constraint(
        "extraction_fields_complete",
        "documents",
        "(extraction_file_key IS NULL AND extraction_version IS NULL AND extraction_summary_json IS NULL AND extracted_at IS NULL) OR "
        "(extraction_file_key IS NOT NULL AND extraction_version IS NOT NULL AND extraction_summary_json IS NOT NULL AND extracted_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "extraction_summary_object",
        "documents",
        "extraction_summary_json IS NULL OR jsonb_typeof(extraction_summary_json) = 'object'",
    )
    op.create_check_constraint(
        "extraction_file_key_opaque",
        "documents",
        "extraction_file_key IS NULL OR extraction_file_key ~ '^[0-9a-f]{32}$'",
    )
    columns = (
        sa.Column("current_stage", stage, nullable=False, server_default="queued"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("total_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("succeeded_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "failed_pages_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("error_code", sa.Text()),
        sa.Column("error_retryable", sa.Boolean()),
    )
    for column in columns:
        op.add_column("document_jobs", column)
    op.execute(
        "UPDATE document_jobs SET current_stage = CASE status "
        "WHEN 'Pending' THEN 'queued'::document_job_stage "
        "WHEN 'Processing' THEN 'extracting'::document_job_stage "
        "WHEN 'Completed' THEN 'completed'::document_job_stage "
        "ELSE 'failed'::document_job_stage END"
    )
    op.execute(
        "UPDATE document_jobs SET max_attempts = GREATEST(max_attempts, attempt_count)"
    )
    checks = {
        "max_attempts_positive": "max_attempts >= 1",
        "attempt_count_within_max": "attempt_count <= max_attempts",
        "total_units_nonnegative": "total_units >= 0",
        "processed_units_nonnegative": "processed_units >= 0",
        "succeeded_units_nonnegative": "succeeded_units >= 0",
        "failed_units_nonnegative": "failed_units >= 0",
        "processed_units_consistent": "processed_units = succeeded_units + failed_units",
        "processed_within_total": "processed_units <= total_units",
        "failed_pages_array": "jsonb_typeof(failed_pages_json) = 'array'",
        "status_stage_consistent": "(status = 'Pending' AND current_stage = 'queued') OR (status = 'Processing' AND current_stage IN ('extracting', 'ocr', 'finalizing')) OR (status = 'Completed' AND current_stage = 'completed') OR (status = 'Failed' AND current_stage = 'failed')",
    }
    for name, condition in checks.items():
        op.create_check_constraint(name, "document_jobs", condition)


def downgrade() -> None:
    for name in (
        "status_stage_consistent",
        "failed_pages_array",
        "processed_within_total",
        "processed_units_consistent",
        "failed_units_nonnegative",
        "succeeded_units_nonnegative",
        "processed_units_nonnegative",
        "total_units_nonnegative",
        "attempt_count_within_max",
        "max_attempts_positive",
    ):
        op.drop_constraint(name, "document_jobs", type_="check")
    for column in (
        "error_retryable",
        "error_code",
        "failed_pages_json",
        "failed_units",
        "succeeded_units",
        "processed_units",
        "total_units",
        "max_attempts",
        "current_stage",
    ):
        op.drop_column("document_jobs", column)
    op.drop_constraint("extraction_file_key_opaque", "documents", type_="check")
    op.drop_constraint("extraction_summary_object", "documents", type_="check")
    op.drop_constraint("extraction_fields_complete", "documents", type_="check")
    op.drop_constraint("uq_documents_extraction_file_key", "documents", type_="unique")
    for column in (
        "extracted_at",
        "extraction_summary_json",
        "extraction_version",
        "extraction_file_key",
    ):
        op.drop_column("documents", column)
    postgresql.ENUM(name="document_job_stage").drop(op.get_bind())
