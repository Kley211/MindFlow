import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import Select, delete, func, select, text, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from .enums import (
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
    EmbeddingStatus,
)
from .models import ChatMessage, ChatSession, Chunk, Document, DocumentJob, Note


@dataclass(frozen=True)
class ProjectUsage:
    file_count: int
    total_bytes: int
    total_pages: int


class Repository[T]:
    model: type[T]

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, entity: T) -> T:
        self.session.add(entity)
        return entity

    def get(self, entity_id: uuid.UUID) -> T | None:
        return self.session.get(self.model, entity_id)

    def list(self, statement: Select[tuple[T]] | None = None) -> Sequence[T]:
        query = select(self.model) if statement is None else statement
        return self.session.scalars(query).all()


class DocumentRepository(Repository[Document]):
    model = Document

    def get_for_project(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> Document | None:
        return self.session.scalar(
            select(Document).where(
                Document.id == document_id, Document.project_id == project_id
            )
        )

    def find_active_by_checksum(
        self, project_id: uuid.UUID, checksum: str
    ) -> Document | None:
        return self.session.scalar(
            select(Document).where(
                Document.project_id == project_id,
                Document.checksum == checksum,
                Document.processing_status != DocumentProcessingStatus.DELETED,
            )
        )

    def find_by_file_key(self, file_key: str) -> Document | None:
        return self.session.scalar(
            select(Document).where(Document.file_key == file_key)
        )

    def lock(self, document_id: uuid.UUID) -> Document | None:
        return self.session.scalar(
            select(Document).where(Document.id == document_id).with_for_update()
        )

    def owns_storage_key(self, file_key: str) -> bool:
        return (
            self.session.scalar(
                select(Document.id).where(
                    (Document.file_key == file_key)
                    | (Document.extraction_file_key == file_key)
                )
            )
            is not None
        )

    def all_owned_file_keys(self) -> set[str]:
        rows = self.session.execute(
            select(Document.file_key, Document.extraction_file_key).where(
                Document.processing_status != DocumentProcessingStatus.DELETED
            )
        ).all()
        return {
            key
            for source_key, extraction_key in rows
            for key in (source_key, extraction_key)
            if key is not None
        }

    def list_for_project(self, project_id: uuid.UUID) -> Sequence[Document]:
        return self.session.scalars(
            select(Document)
            .where(Document.project_id == project_id)
            .order_by(Document.created_at)
        ).all()

    def list_visible_for_project(self, project_id: uuid.UUID) -> Sequence[Document]:
        return self.session.scalars(
            select(Document)
            .where(
                Document.project_id == project_id,
                Document.processing_status != DocumentProcessingStatus.DELETED,
            )
            .order_by(Document.created_at.desc(), Document.id.desc())
        ).all()

    def get_visible_for_project(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> Document | None:
        return self.session.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.project_id == project_id,
                Document.processing_status != DocumentProcessingStatus.DELETED,
            )
        )

    def lock_visible_for_project(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> Document | None:
        return self.session.scalar(
            select(Document)
            .where(
                Document.id == document_id,
                Document.project_id == project_id,
                Document.processing_status != DocumentProcessingStatus.DELETED,
            )
            .with_for_update()
        )

    def lock_project(self, project_id: uuid.UUID) -> None:
        self.session.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "hashtextextended(CAST(:project_id AS text), 0))"
            ),
            {"project_id": str(project_id)},
        )

    def project_usage(self, project_id: uuid.UUID) -> ProjectUsage:
        row = self.session.execute(
            select(
                func.count(Document.id),
                func.coalesce(func.sum(Document.file_size_bytes), 0),
                func.coalesce(func.sum(Document.page_count), 0),
            ).where(
                Document.project_id == project_id,
                Document.processing_status != DocumentProcessingStatus.DELETED,
            )
        ).one()
        return ProjectUsage(int(row[0]), int(row[1]), int(row[2]))


class ChunkRepository(Repository[Chunk]):
    model = Chunk

    def list_for_document(
        self, document_id: uuid.UUID, index_version: str | None = None
    ) -> Sequence[Chunk]:
        statement = select(Chunk).where(Chunk.document_id == document_id)
        if index_version is not None:
            statement = statement.where(Chunk.index_version == index_version)
        return self.session.scalars(statement.order_by(Chunk.chunk_index)).all()

    def synchronize_candidates(
        self,
        document_id: uuid.UUID,
        index_version: str,
        candidates: Sequence[Chunk],
        *,
        preserve_indexed: bool,
    ) -> None:
        existing = {
            chunk.id: chunk
            for chunk in self.list_for_document(document_id, index_version)
        }
        candidate_ids = {candidate.id for candidate in candidates}
        for candidate in candidates:
            saved = existing.get(candidate.id)
            if saved is None:
                self.add(candidate)
                continue
            saved.page_number = candidate.page_number
            saved.chunk_index = candidate.chunk_index
            saved.text = candidate.text
            saved.char_start = candidate.char_start
            saved.char_end = candidate.char_end
            saved.token_count = candidate.token_count
            saved.chunking_version = candidate.chunking_version
            saved.source_checksum = candidate.source_checksum
            saved.vector_id = candidate.vector_id
            saved.embedding_model = candidate.embedding_model
            if (
                not preserve_indexed
                or saved.embedding_status != EmbeddingStatus.INDEXED
            ):
                saved.embedding_status = EmbeddingStatus.PENDING
        if not preserve_indexed:
            for chunk_id, chunk in existing.items():
                if chunk_id not in candidate_ids:
                    self.session.delete(chunk)

    def set_version_status(
        self,
        document_id: uuid.UUID,
        index_version: str,
        status: EmbeddingStatus,
    ) -> None:
        self.session.execute(
            update(Chunk)
            .where(
                Chunk.document_id == document_id,
                Chunk.index_version == index_version,
            )
            .values(embedding_status=status)
        )

    def delete_version(self, document_id: uuid.UUID, index_version: str) -> None:
        self.session.execute(
            delete(Chunk).where(
                Chunk.document_id == document_id,
                Chunk.index_version == index_version,
            )
        )


class DocumentJobRepository(Repository[DocumentJob]):
    model = DocumentJob

    def find_active(self, document_id: uuid.UUID) -> DocumentJob | None:
        return self.session.scalar(
            select(DocumentJob).where(
                DocumentJob.document_id == document_id,
                DocumentJob.status.in_(
                    (DocumentJobStatus.PENDING, DocumentJobStatus.PROCESSING)
                ),
            )
        )

    def find_latest(self, document_id: uuid.UUID) -> DocumentJob | None:
        return self.session.scalar(
            select(DocumentJob)
            .where(DocumentJob.document_id == document_id)
            .order_by(DocumentJob.created_at.desc(), DocumentJob.id.desc())
            .limit(1)
        )

    def find_active_for_documents(
        self, document_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, DocumentJob]:
        if not document_ids:
            return {}
        jobs = self.session.scalars(
            select(DocumentJob).where(
                DocumentJob.document_id.in_(document_ids),
                DocumentJob.status.in_(
                    (DocumentJobStatus.PENDING, DocumentJobStatus.PROCESSING)
                ),
            )
        ).all()
        return {job.document_id: job for job in jobs}

    def transition(
        self,
        job_id: uuid.UUID,
        expected: DocumentJobStatus,
        target: DocumentJobStatus,
        **values: object,
    ) -> bool:
        stages = {
            DocumentJobStatus.PENDING: DocumentJobStage.QUEUED,
            DocumentJobStatus.PROCESSING: DocumentJobStage.EXTRACTING,
            DocumentJobStatus.COMPLETED: DocumentJobStage.COMPLETED,
            DocumentJobStatus.FAILED: DocumentJobStage.FAILED,
        }
        result = cast(
            CursorResult[Any],
            self.session.execute(
                update(DocumentJob)
                .where(DocumentJob.id == job_id, DocumentJob.status == expected)
                .values(status=target, current_stage=stages[target], **values)
            ),
        )
        return result.rowcount == 1

    def claim_next(self) -> DocumentJob | None:
        job = self.session.scalar(
            select(DocumentJob)
            .where(DocumentJob.status == DocumentJobStatus.PENDING)
            .order_by(DocumentJob.created_at, DocumentJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = DocumentJobStatus.PROCESSING
        job.current_stage = DocumentJobStage.EXTRACTING
        job.started_at = datetime.now(UTC)
        job.finished_at = None
        job.attempt_count += 1
        job.error_message = None
        job.error_code = None
        job.error_retryable = None
        return job

    def lock(self, job_id: uuid.UUID) -> DocumentJob | None:
        return self.session.scalar(
            select(DocumentJob).where(DocumentJob.id == job_id).with_for_update()
        )

    def list_processing(self) -> Sequence[DocumentJob]:
        return self.session.scalars(
            select(DocumentJob).where(
                DocumentJob.status == DocumentJobStatus.PROCESSING
            )
        ).all()


class ChatSessionRepository(Repository[ChatSession]):
    model = ChatSession

    def get_for_project(
        self, project_id: uuid.UUID, session_id: uuid.UUID
    ) -> ChatSession | None:
        return self.session.scalar(
            select(ChatSession).where(
                ChatSession.id == session_id, ChatSession.project_id == project_id
            )
        )


class ChatMessageRepository(Repository[ChatMessage]):
    model = ChatMessage

    def list_for_session(self, session_id: uuid.UUID) -> Sequence[ChatMessage]:
        return self.session.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at)
        ).all()


class NoteRepository(Repository[Note]):
    model = Note

    def get_for_project(self, project_id: uuid.UUID, note_id: uuid.UUID) -> Note | None:
        return self.session.scalar(
            select(Note).where(Note.id == note_id, Note.project_id == project_id)
        )

    def list_for_project(self, project_id: uuid.UUID) -> Sequence[Note]:
        return self.session.scalars(
            select(Note).where(Note.project_id == project_id).order_by(Note.created_at)
        ).all()
