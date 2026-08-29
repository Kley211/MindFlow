"""Normalize Phase1 check constraint names.

Revision ID: 0002_normalize_checks
Revises: 0001_initial_schema
Create Date: 2026-08-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_normalize_checks"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


CONSTRAINTS = {
    "documents": (
        "file_size_nonnegative",
        "page_count_positive",
        "checksum_sha256",
        "file_key_opaque",
    ),
    "chunks": (
        "page_number_positive",
        "chunk_index_nonnegative",
        "char_start_nonnegative",
        "char_range_valid",
    ),
    "document_jobs": (
        "attempt_count_nonnegative",
        "processing_times",
        "pending_unfinished",
        "completed_fields",
        "failed_fields",
    ),
    "chat_sessions": ("title_nonempty",),
    "chat_messages": (
        "content_nonempty",
        "citations_array",
        "prompt_tokens_nonnegative",
        "completion_tokens_nonnegative",
        "estimated_cost_nonnegative",
        "role_answer_fields",
    ),
    "notes": ("question_nonempty", "answer_nonempty", "citations_array"),
}


def upgrade() -> None:
    for table, names in CONSTRAINTS.items():
        for name in names:
            op.execute(
                f'ALTER TABLE "{table}" RENAME CONSTRAINT '
                f'"ck_{table}_ck_{table}_{name}" TO "ck_{table}_{name}"'
            )


def downgrade() -> None:
    for table, names in CONSTRAINTS.items():
        for name in names:
            op.execute(
                f'ALTER TABLE "{table}" RENAME CONSTRAINT '
                f'"ck_{table}_{name}" TO "ck_{table}_ck_{table}_{name}"'
            )
