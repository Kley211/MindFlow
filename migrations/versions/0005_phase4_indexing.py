"""Add Phase4 chunking and indexing state.

Revision ID: 0005_phase4_indexing
Revises: 0004_document_extraction_state
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase4_indexing"
down_revision: str | None = "0004_document_extraction_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE document_job_stage ADD VALUE IF NOT EXISTS 'chunking'")
        op.execute("ALTER TYPE document_job_stage ADD VALUE IF NOT EXISTS 'embedding'")
        op.execute("ALTER TYPE document_job_stage ADD VALUE IF NOT EXISTS 'indexing'")

    op.drop_constraint(
        op.f("ck_document_jobs_status_stage_consistent"),
        "document_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "status_stage_consistent",
        "document_jobs",
        "(status = 'Pending' AND current_stage = 'queued') OR "
        "(status = 'Processing' AND current_stage IN "
        "('extracting', 'ocr', 'finalizing', 'chunking', 'embedding', 'indexing')) OR "
        "(status = 'Completed' AND current_stage = 'completed') OR "
        "(status = 'Failed' AND current_stage = 'failed')",
    )

    for name, type_ in (
        ("index_version", sa.Text()),
        ("chunking_version", sa.Text()),
        ("embedding_model", sa.Text()),
        ("indexed_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("documents", sa.Column(name, type_))
    op.create_check_constraint(
        "index_fields_complete",
        "documents",
        "(index_version IS NULL AND chunking_version IS NULL AND "
        "embedding_model IS NULL AND indexed_at IS NULL) OR "
        "(index_version IS NOT NULL AND chunking_version IS NOT NULL AND "
        "embedding_model IS NOT NULL AND indexed_at IS NOT NULL)",
    )
    op.execute(
        "UPDATE documents SET processing_status = 'uploaded' "
        "WHERE processing_status = 'completed'"
    )

    op.add_column("chunks", sa.Column("token_count", sa.Integer()))
    op.add_column("chunks", sa.Column("chunking_version", sa.Text()))
    op.add_column("chunks", sa.Column("source_checksum", sa.String(64)))
    op.execute("UPDATE chunks SET token_count = GREATEST(length(text), 1)")
    op.execute("UPDATE chunks SET chunking_version = 'legacy'")
    op.execute(
        "UPDATE chunks SET source_checksum = documents.checksum "
        "FROM documents WHERE chunks.document_id = documents.id"
    )
    op.alter_column("chunks", "token_count", nullable=False)
    op.alter_column("chunks", "chunking_version", nullable=False)
    op.alter_column("chunks", "source_checksum", nullable=False)
    op.create_check_constraint("token_count_positive", "chunks", "token_count >= 1")
    op.create_check_constraint(
        "source_checksum_sha256",
        "chunks",
        "source_checksum ~ '^[0-9a-f]{64}$'",
    )
    op.create_check_constraint(
        "indexed_fields_complete",
        "chunks",
        "embedding_status <> 'indexed' OR "
        "(vector_id IS NOT NULL AND embedding_model IS NOT NULL)",
    )
    op.create_index(
        "ix_chunks_document_version_status",
        "chunks",
        ["document_id", "index_version", "embedding_status"],
    )


def downgrade() -> None:
    op.drop_index("ix_chunks_document_version_status", table_name="chunks")
    for name in (
        "indexed_fields_complete",
        "source_checksum_sha256",
        "token_count_positive",
    ):
        op.drop_constraint(op.f(f"ck_chunks_{name}"), "chunks", type_="check")
    for name in ("source_checksum", "chunking_version", "token_count"):
        op.drop_column("chunks", name)
    op.drop_constraint(
        op.f("ck_documents_index_fields_complete"), "documents", type_="check"
    )
    for name in ("indexed_at", "embedding_model", "chunking_version", "index_version"):
        op.drop_column("documents", name)
    op.drop_constraint(
        op.f("ck_document_jobs_status_stage_consistent"),
        "document_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "status_stage_consistent",
        "document_jobs",
        "(status = 'Pending' AND current_stage = 'queued') OR "
        "(status = 'Processing' AND current_stage IN ('extracting', 'ocr', 'finalizing')) OR "
        "(status = 'Completed' AND current_stage = 'completed') OR "
        "(status = 'Failed' AND current_stage = 'failed')",
    )
