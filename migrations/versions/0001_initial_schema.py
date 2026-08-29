"""Create the Phase1 persistence schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-08-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ENUMS = {
    "document_type": ("pdf", "markdown", "text"),
    "document_processing_status": (
        "uploaded",
        "processing",
        "completed",
        "partial",
        "failed",
        "deleted",
    ),
    "embedding_status": ("pending", "indexed", "failed"),
    "document_job_status": ("Pending", "Processing", "Completed", "Failed"),
    "chat_role": ("user", "assistant"),
    "answer_mode": ("knowledge_base", "general_knowledge"),
    "retrieval_status": (
        "not_applicable",
        "sufficient",
        "insufficient",
        "failed",
    ),
}


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=False)

    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("document_type", _enum("document_type"), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("page_count", sa.Integer()),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("file_key", sa.String(32), nullable=False),
        sa.Column(
            "processing_status",
            _enum("document_processing_status"),
            nullable=False,
            server_default="uploaded",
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
        sa.CheckConstraint(
            "file_size_bytes >= 0", name="ck_documents_file_size_nonnegative"
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count >= 1",
            name="ck_documents_page_count_positive",
        ),
        sa.CheckConstraint(
            "checksum ~ '^[0-9a-f]{64}$'", name="ck_documents_checksum_sha256"
        ),
        sa.CheckConstraint(
            "file_key ~ '^[0-9a-f]{32}$'", name="ck_documents_file_key_opaque"
        ),
        sa.UniqueConstraint("file_key", name="uq_documents_file_key"),
    )
    op.create_index(
        "ix_documents_project_created", "documents", ["project_id", "created_at"]
    )
    op.create_index(
        "ix_documents_project_checksum", "documents", ["project_id", "checksum"]
    )
    op.create_index(
        "uq_documents_active_project_checksum",
        "documents",
        ["project_id", "checksum"],
        unique=True,
        postgresql_where=sa.text("processing_status <> 'deleted'"),
    )

    op.create_table(
        "chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("page_number", sa.Integer()),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column(
            "embedding_status",
            _enum("embedding_status"),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("vector_id", sa.Text()),
        sa.Column("embedding_model", sa.Text()),
        sa.Column("index_version", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "page_number IS NULL OR page_number >= 1",
            name="ck_chunks_page_number_positive",
        ),
        sa.CheckConstraint(
            "chunk_index >= 0", name="ck_chunks_chunk_index_nonnegative"
        ),
        sa.CheckConstraint("char_start >= 0", name="ck_chunks_char_start_nonnegative"),
        sa.CheckConstraint("char_end >= char_start", name="ck_chunks_char_range_valid"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            ondelete="CASCADE",
            name="fk_chunks_document_id_documents",
        ),
        sa.UniqueConstraint("vector_id", name="uq_chunks_vector_id"),
    )
    op.create_index(
        "uq_chunks_document_version_index",
        "chunks",
        ["document_id", "index_version", "chunk_index"],
        unique=True,
    )
    op.create_index(
        "ix_chunks_document_embedding", "chunks", ["document_id", "embedding_status"]
    )

    op.create_table(
        "document_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            _enum("document_job_status"),
            nullable=False,
            server_default="Pending",
        ),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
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
        sa.CheckConstraint(
            "attempt_count >= 0", name="ck_document_jobs_attempt_count_nonnegative"
        ),
        sa.CheckConstraint(
            "status <> 'Processing' OR (started_at IS NOT NULL AND finished_at IS NULL)",
            name="ck_document_jobs_processing_times",
        ),
        sa.CheckConstraint(
            "status <> 'Pending' OR finished_at IS NULL",
            name="ck_document_jobs_pending_unfinished",
        ),
        sa.CheckConstraint(
            "status <> 'Completed' OR (finished_at IS NOT NULL AND error_message IS NULL)",
            name="ck_document_jobs_completed_fields",
        ),
        sa.CheckConstraint(
            "status <> 'Failed' OR (finished_at IS NOT NULL AND error_message IS NOT NULL)",
            name="ck_document_jobs_failed_fields",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            ondelete="CASCADE",
            name="fk_document_jobs_document_id_documents",
        ),
    )
    op.create_index(
        "ix_document_jobs_status_created", "document_jobs", ["status", "created_at"]
    )
    op.create_index(
        "uq_document_jobs_active_document",
        "document_jobs",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('Pending', 'Processing')"),
    )

    op.create_table(
        "chat_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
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
        sa.CheckConstraint(
            "length(btrim(title)) > 0", name="ck_chat_sessions_title_nonempty"
        ),
    )
    op.create_index(
        "ix_chat_sessions_project_updated",
        "chat_sessions",
        ["project_id", "updated_at"],
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", _enum("chat_role"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("answer_mode", _enum("answer_mode")),
        sa.Column("retrieval_status", _enum("retrieval_status")),
        sa.Column(
            "citations_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("embedding_model", sa.Text()),
        sa.Column("llm_model", sa.Text()),
        sa.Column("prompt_version", sa.Text()),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
        sa.Column("estimated_cost", sa.Numeric(18, 8)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "length(content) > 0", name="ck_chat_messages_content_nonempty"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(citations_json) = 'array'",
            name="ck_chat_messages_citations_array",
        ),
        sa.CheckConstraint(
            "prompt_tokens IS NULL OR prompt_tokens >= 0",
            name="ck_chat_messages_prompt_tokens_nonnegative",
        ),
        sa.CheckConstraint(
            "completion_tokens IS NULL OR completion_tokens >= 0",
            name="ck_chat_messages_completion_tokens_nonnegative",
        ),
        sa.CheckConstraint(
            "estimated_cost IS NULL OR estimated_cost >= 0",
            name="ck_chat_messages_estimated_cost_nonnegative",
        ),
        sa.CheckConstraint(
            "(role = 'user' AND answer_mode IS NULL AND retrieval_status IS NULL) OR (role = 'assistant' AND answer_mode IS NOT NULL AND retrieval_status IS NOT NULL)",
            name="ck_chat_messages_role_answer_fields",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["chat_sessions.id"],
            ondelete="CASCADE",
            name="fk_chat_messages_session_id_chat_sessions",
        ),
    )
    op.create_index(
        "ix_chat_messages_session_created",
        "chat_messages",
        ["session_id", "created_at"],
    )

    op.create_table(
        "notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True)),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column(
            "citations_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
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
        sa.CheckConstraint("length(question) > 0", name="ck_notes_question_nonempty"),
        sa.CheckConstraint("length(answer) > 0", name="ck_notes_answer_nonempty"),
        sa.CheckConstraint(
            "jsonb_typeof(citations_json) = 'array'", name="ck_notes_citations_array"
        ),
        sa.ForeignKeyConstraint(
            ["source_message_id"],
            ["chat_messages.id"],
            ondelete="SET NULL",
            name="fk_notes_source_message_id_chat_messages",
        ),
    )
    op.create_index("ix_notes_project_created", "notes", ["project_id", "created_at"])

    op.execute("""
        CREATE FUNCTION set_updated_at() RETURNS trigger AS $$
        BEGIN NEW.updated_at = now(); RETURN NEW; END;
        $$ LANGUAGE plpgsql
    """)
    for table in ("documents", "document_jobs", "chat_sessions", "notes"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )


def downgrade() -> None:
    for table in ("notes", "chat_sessions", "document_jobs", "documents"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
    for table in (
        "notes",
        "chat_messages",
        "chat_sessions",
        "document_jobs",
        "chunks",
        "documents",
    ):
        op.drop_table(table)
    bind = op.get_bind()
    for name, values in reversed(tuple(ENUMS.items())):
        postgresql.ENUM(*values, name=name).drop(bind, checkfirst=False)
