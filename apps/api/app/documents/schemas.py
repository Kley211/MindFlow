import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict

from ..db.enums import (
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
    DocumentType,
)
from ..db.models import Document, DocumentJob
from .service import UploadDisposition


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    original_filename: str
    mime_type: str
    document_type: DocumentType
    file_size_bytes: int
    page_count: int | None
    processing_status: DocumentProcessingStatus
    index_version: str | None
    chunking_version: str | None
    embedding_model: str | None
    indexed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobProgressResponse(BaseModel):
    total_units: int
    processed_units: int
    succeeded_units: int
    failed_units: int
    failed_pages: list[int]


class JobErrorResponse(BaseModel):
    code: str
    message: str
    retryable: bool


class JobResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    status: DocumentJobStatus
    current_stage: DocumentJobStage
    attempt_count: int
    max_attempts: int
    progress: JobProgressResponse
    error: JobErrorResponse | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, job: DocumentJob) -> Self:
        return cls(
            id=job.id,
            document_id=job.document_id,
            status=job.status,
            current_stage=job.current_stage,
            attempt_count=job.attempt_count,
            max_attempts=job.max_attempts,
            progress=JobProgressResponse(
                total_units=job.total_units,
                processed_units=job.processed_units,
                succeeded_units=job.succeeded_units,
                failed_units=job.failed_units,
                failed_pages=list(job.failed_pages_json),
            ),
            error=(
                JobErrorResponse(
                    code=job.error_code or "PROCESSING_FAILED",
                    message=job.error_message or "Document processing failed.",
                    retryable=bool(job.error_retryable),
                )
                if job.error_message is not None
                else None
            ),
            started_at=job.started_at,
            finished_at=job.finished_at,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


class UploadResponse(BaseModel):
    disposition: UploadDisposition
    document: DocumentResponse
    job: JobResponse | None

    @classmethod
    def from_entities(
        cls,
        disposition: UploadDisposition,
        document: Document,
        job: DocumentJob | None,
    ) -> Self:
        return cls(
            disposition=disposition,
            document=DocumentResponse.model_validate(document),
            job=JobResponse.from_entity(job) if job is not None else None,
        )


class DocumentListItem(DocumentResponse):
    active_job: JobResponse | None

    @classmethod
    def from_entities(cls, document: Document, active_job: DocumentJob | None) -> Self:
        return cls(
            **DocumentResponse.model_validate(document).model_dump(),
            active_job=(
                JobResponse.from_entity(active_job) if active_job is not None else None
            ),
        )


class DocumentListResponse(BaseModel):
    items: list[DocumentListItem]
    total: int


class DocumentDetailResponse(BaseModel):
    document: DocumentResponse
    active_job: JobResponse | None
    latest_job: JobResponse | None

    @classmethod
    def from_entities(
        cls,
        document: Document,
        active_job: DocumentJob | None,
        latest_job: DocumentJob | None,
    ) -> Self:
        return cls(
            document=DocumentResponse.model_validate(document),
            active_job=(
                JobResponse.from_entity(active_job) if active_job is not None else None
            ),
            latest_job=(
                JobResponse.from_entity(latest_job) if latest_job is not None else None
            ),
        )


class RebuildResponse(BaseModel):
    disposition: str
    document: DocumentResponse
    job: JobResponse

    @classmethod
    def from_entities(
        cls, disposition: str, document: Document, job: DocumentJob
    ) -> Self:
        return cls(
            disposition=disposition,
            document=DocumentResponse.model_validate(document),
            job=JobResponse.from_entity(job),
        )
