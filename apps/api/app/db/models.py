import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy import (
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from .base import Base
from .enums import (
    AnswerMode,
    ChatRole,
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
    DocumentType,
    EmbeddingStatus,
    ProjectStatus,
    RetrievalStatus,
)


def owner_default() -> uuid.UUID:
    from ..auth.context import current_user_id

    return current_user_id.get() or uuid.UUID("00000000-0000-0000-0000-000000000001")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("length(btrim(email)) > 0", name="email_nonempty"),
        Index("uq_users_email_lower", sql_text("lower(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sql_text("false")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sql_text("true")
    )
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )


class UserModelUsage(Base):
    __tablename__ = "user_model_usage"
    __table_args__ = (
        CheckConstraint("call_count >= 0", name="call_count_nonnegative"),
        CheckConstraint("token_count >= 0", name="token_count_nonnegative"),
        Index("uq_user_model_usage_owner_date", "owner_id", "usage_date", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    call_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    token_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )


class Invitation(Base):
    __tablename__ = "invitations"
    __table_args__ = (Index("uq_invitations_token_hash", "token_hash", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redeemed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("uq_auth_sessions_token_hash", "token_hash", unique=True),
        Index("ix_auth_sessions_user_expires", "user_id", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        Index("ix_security_events_created", "created_at"),
        Index("ix_security_events_actor_created", "actor_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    request_id: Mapped[str | None] = mapped_column(String(64))
    details_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )


def enum_type(enum_class: type, name: str) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="name_nonempty"),
        CheckConstraint("status IN ('active', 'deleting')", name="status_supported"),
        Index("ix_projects_updated", "updated_at"),
        Index("ix_projects_owner_updated", "owner_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        server_default=sql_text("'00000000-0000-0000-0000-000000000001'::uuid"),
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ProjectStatus] = mapped_column(
        String(16),
        nullable=False,
        default=ProjectStatus.ACTIVE,
        server_default=ProjectStatus.ACTIVE.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    documents: Mapped[list["Document"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    chat_sessions: Mapped[list["ChatSession"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    notes: Mapped[list["Note"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="file_size_nonnegative"),
        CheckConstraint(
            "page_count IS NULL OR page_count >= 1", name="page_count_positive"
        ),
        CheckConstraint("checksum ~ '^[0-9a-f]{64}$'", name="checksum_sha256"),
        CheckConstraint("file_key ~ '^[0-9a-f]{32}$'", name="file_key_opaque"),
        CheckConstraint(
            "extraction_file_key IS NULL OR extraction_file_key ~ '^[0-9a-f]{32}$'",
            name="extraction_file_key_opaque",
        ),
        CheckConstraint(
            "(extraction_file_key IS NULL AND extraction_version IS NULL AND "
            "extraction_summary_json IS NULL AND extracted_at IS NULL) OR "
            "(extraction_file_key IS NOT NULL AND extraction_version IS NOT NULL AND "
            "extraction_summary_json IS NOT NULL AND extracted_at IS NOT NULL)",
            name="extraction_fields_complete",
        ),
        CheckConstraint(
            "extraction_summary_json IS NULL OR "
            "jsonb_typeof(extraction_summary_json) = 'object'",
            name="extraction_summary_object",
        ),
        CheckConstraint(
            "(index_version IS NULL AND chunking_version IS NULL AND "
            "embedding_model IS NULL AND indexed_at IS NULL) OR "
            "(index_version IS NOT NULL AND chunking_version IS NOT NULL AND "
            "embedding_model IS NOT NULL AND indexed_at IS NOT NULL)",
            name="index_fields_complete",
        ),
        Index("ix_documents_project_created", "project_id", "created_at"),
        Index("ix_documents_owner_id", "owner_id"),
        Index("ix_documents_project_checksum", "project_id", "checksum"),
        Index(
            "uq_documents_active_project_checksum",
            "project_id",
            "checksum",
            unique=True,
            postgresql_where=sql_text("processing_status <> 'deleted'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        default=owner_default,
        server_default=sql_text("'00000000-0000-0000-0000-000000000001'::uuid"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    document_type: Mapped[DocumentType] = mapped_column(
        enum_type(DocumentType, "document_type"), nullable=False
    )
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    file_key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    extraction_file_key: Mapped[str | None] = mapped_column(String(32), unique=True)
    extraction_version: Mapped[str | None] = mapped_column(Text)
    extraction_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    index_version: Mapped[str | None] = mapped_column(Text)
    chunking_version: Mapped[str | None] = mapped_column(Text)
    embedding_model: Mapped[str | None] = mapped_column(Text)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_status: Mapped[DocumentProcessingStatus] = mapped_column(
        enum_type(DocumentProcessingStatus, "document_processing_status"),
        nullable=False,
        default=DocumentProcessingStatus.UPLOADED,
        server_default=DocumentProcessingStatus.UPLOADED.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    jobs: Mapped[list["DocumentJob"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    project: Mapped[Project] = relationship(back_populates="documents")


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="page_number_positive"
        ),
        CheckConstraint("chunk_index >= 0", name="chunk_index_nonnegative"),
        CheckConstraint("char_start >= 0", name="char_start_nonnegative"),
        CheckConstraint("char_end >= char_start", name="char_range_valid"),
        CheckConstraint("token_count >= 1", name="token_count_positive"),
        CheckConstraint(
            "source_checksum ~ '^[0-9a-f]{64}$'", name="source_checksum_sha256"
        ),
        CheckConstraint(
            "embedding_status <> 'indexed' OR "
            "(vector_id IS NOT NULL AND embedding_model IS NOT NULL)",
            name="indexed_fields_complete",
        ),
        Index(
            "uq_chunks_document_version_index",
            "document_id",
            "index_version",
            "chunk_index",
            unique=True,
        ),
        Index("ix_chunks_document_embedding", "document_id", "embedding_status"),
        Index(
            "ix_chunks_document_version_status",
            "document_id",
            "index_version",
            "embedding_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_number: Mapped[int | None] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    chunking_version: Mapped[str] = mapped_column(Text, nullable=False)
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_status: Mapped[EmbeddingStatus] = mapped_column(
        enum_type(EmbeddingStatus, "embedding_status"),
        nullable=False,
        default=EmbeddingStatus.PENDING,
        server_default=EmbeddingStatus.PENDING.value,
    )
    vector_id: Mapped[str | None] = mapped_column(Text, unique=True)
    embedding_model: Mapped[str | None] = mapped_column(Text)
    index_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


class DocumentJob(Base):
    __tablename__ = "document_jobs"
    __table_args__ = (
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        CheckConstraint(
            "attempt_count <= max_attempts", name="attempt_count_within_max"
        ),
        CheckConstraint("total_units >= 0", name="total_units_nonnegative"),
        CheckConstraint("processed_units >= 0", name="processed_units_nonnegative"),
        CheckConstraint("succeeded_units >= 0", name="succeeded_units_nonnegative"),
        CheckConstraint("failed_units >= 0", name="failed_units_nonnegative"),
        CheckConstraint(
            "processed_units = succeeded_units + failed_units",
            name="processed_units_consistent",
        ),
        CheckConstraint(
            "processed_units <= total_units", name="processed_within_total"
        ),
        CheckConstraint(
            "jsonb_typeof(failed_pages_json) = 'array'", name="failed_pages_array"
        ),
        CheckConstraint(
            "(status = 'Pending' AND current_stage = 'queued') OR "
            "(status = 'Processing' AND current_stage IN "
            "('extracting', 'ocr', 'finalizing', 'chunking', 'embedding', 'indexing')) OR "
            "(status = 'Completed' AND current_stage = 'completed') OR "
            "(status = 'Failed' AND current_stage = 'failed')",
            name="status_stage_consistent",
        ),
        CheckConstraint(
            "status <> 'Processing' OR (started_at IS NOT NULL AND finished_at IS NULL)",
            name="processing_times",
        ),
        CheckConstraint(
            "status <> 'Pending' OR finished_at IS NULL", name="pending_unfinished"
        ),
        CheckConstraint(
            "status <> 'Completed' OR (finished_at IS NOT NULL AND error_message IS NULL)",
            name="completed_fields",
        ),
        CheckConstraint(
            "status <> 'Failed' OR (finished_at IS NOT NULL AND error_message IS NOT NULL)",
            name="failed_fields",
        ),
        Index("ix_document_jobs_status_created", "status", "created_at"),
        Index("ix_document_jobs_owner_id", "owner_id"),
        Index("ix_document_jobs_document_created", "document_id", "created_at"),
        Index(
            "uq_document_jobs_active_document",
            "document_id",
            unique=True,
            postgresql_where=sql_text("status IN ('Pending', 'Processing')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        default=owner_default,
        server_default=sql_text("'00000000-0000-0000-0000-000000000001'::uuid"),
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[DocumentJobStatus] = mapped_column(
        enum_type(DocumentJobStatus, "document_job_status"),
        nullable=False,
        default=DocumentJobStatus.PENDING,
        server_default=DocumentJobStatus.PENDING.value,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    current_stage: Mapped[DocumentJobStage] = mapped_column(
        enum_type(DocumentJobStage, "document_job_stage"),
        nullable=False,
        default=DocumentJobStage.QUEUED,
        server_default=DocumentJobStage.QUEUED.value,
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )
    total_units: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    processed_units: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    succeeded_units: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    failed_units: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    failed_pages_json: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sql_text("'[]'::jsonb")
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_retryable: Mapped[bool | None] = mapped_column(Boolean)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="jobs")

    @validates("status")
    def synchronize_stage(
        self, _key: str, status: DocumentJobStatus
    ) -> DocumentJobStatus:
        stages = {
            DocumentJobStatus.PENDING: DocumentJobStage.QUEUED,
            DocumentJobStatus.PROCESSING: DocumentJobStage.EXTRACTING,
            DocumentJobStatus.COMPLETED: DocumentJobStage.COMPLETED,
            DocumentJobStatus.FAILED: DocumentJobStage.FAILED,
        }
        self.current_stage = stages[status]
        return status


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        CheckConstraint("length(btrim(title)) > 0", name="title_nonempty"),
        Index("ix_chat_sessions_project_updated", "project_id", "updated_at"),
        Index("ix_chat_sessions_owner_id", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        default=owner_default,
        server_default=sql_text("'00000000-0000-0000-0000-000000000001'::uuid"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    project: Mapped[Project] = relationship(back_populates="chat_sessions")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("length(content) > 0", name="content_nonempty"),
        CheckConstraint(
            "jsonb_typeof(citations_json) = 'array'", name="citations_array"
        ),
        CheckConstraint(
            "prompt_tokens IS NULL OR prompt_tokens >= 0",
            name="prompt_tokens_nonnegative",
        ),
        CheckConstraint(
            "completion_tokens IS NULL OR completion_tokens >= 0",
            name="completion_tokens_nonnegative",
        ),
        CheckConstraint(
            "estimated_cost IS NULL OR estimated_cost >= 0",
            name="estimated_cost_nonnegative",
        ),
        CheckConstraint(
            "(role = 'user' AND answer_mode IS NULL AND retrieval_status IS NULL) OR "
            "(role = 'assistant' AND answer_mode IS NOT NULL AND retrieval_status IS NOT NULL)",
            name="role_answer_fields",
        ),
        Index("ix_chat_messages_session_created", "session_id", "created_at"),
        Index("ix_chat_messages_owner_id", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        default=owner_default,
        server_default=sql_text("'00000000-0000-0000-0000-000000000001'::uuid"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[ChatRole] = mapped_column(
        enum_type(ChatRole, "chat_role"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    answer_mode: Mapped[AnswerMode | None] = mapped_column(
        enum_type(AnswerMode, "answer_mode")
    )
    retrieval_status: Mapped[RetrievalStatus | None] = mapped_column(
        enum_type(RetrievalStatus, "retrieval_status")
    )
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sql_text("'[]'::jsonb")
    )
    embedding_model: Mapped[str | None] = mapped_column(Text)
    llm_model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    session: Mapped[ChatSession] = relationship(back_populates="messages")
    notes: Mapped[list["Note"]] = relationship(back_populates="source_message")


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (
        CheckConstraint("length(question) > 0", name="question_nonempty"),
        CheckConstraint("length(answer) > 0", name="answer_nonempty"),
        CheckConstraint(
            "jsonb_typeof(citations_json) = 'array'", name="citations_array"
        ),
        Index("ix_notes_project_created", "project_id", "created_at"),
        Index("ix_notes_owner_id", "owner_id"),
        Index(
            "uq_notes_project_source_message",
            "project_id",
            "source_message_id",
            unique=True,
            postgresql_where=sql_text("source_message_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        default=owner_default,
        server_default=sql_text("'00000000-0000-0000-0000-000000000001'::uuid"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_messages.id", ondelete="SET NULL")
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    addition: Mapped[str | None] = mapped_column(Text)
    answer_mode: Mapped[AnswerMode] = mapped_column(
        enum_type(AnswerMode, "answer_mode"),
        nullable=False,
        default=AnswerMode.KNOWLEDGE_BASE,
        server_default=AnswerMode.KNOWLEDGE_BASE.value,
    )
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sql_text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), nullable=False
    )

    source_message: Mapped[ChatMessage | None] = relationship(back_populates="notes")
    project: Mapped[Project] = relationship(back_populates="notes")
