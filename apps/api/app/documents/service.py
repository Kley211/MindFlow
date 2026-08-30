import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import BinaryIO

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..auth.context import current_user_id
from ..db.enums import (
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
)
from ..db.models import Document, DocumentJob
from ..db.uow import SqlAlchemyUnitOfWork
from ..projects.service import require_project
from ..services import UnitOfWorkFactory
from ..storage import SecureFileStorage, StorageError
from .errors import DocumentApiError
from .inspection import UploadInspectionService
from .multipart import IncomingUpload


class UploadDisposition(str, Enum):
    CREATED = "created"
    ACTIVE_REUSED = "active_reused"
    REQUEUED = "requeued"
    COMPLETED_REUSED = "completed_reused"


@dataclass(frozen=True)
class ProjectLimits:
    max_files: int
    max_bytes: int
    max_pages: int
    user_max_files: int = 200
    user_max_bytes: int = 10 * 1024 * 1024 * 1024
    user_max_pages: int = 20000


@dataclass(frozen=True)
class UploadResult:
    disposition: UploadDisposition
    document: Document
    job: DocumentJob | None


@dataclass(frozen=True)
class DocumentListEntry:
    document: Document
    active_job: DocumentJob | None


@dataclass(frozen=True)
class DocumentDetail:
    document: Document
    active_job: DocumentJob | None
    latest_job: DocumentJob | None


@dataclass(frozen=True)
class DocumentContent:
    file: BinaryIO
    filename: str
    mime_type: str
    size_bytes: int


@dataclass(frozen=True)
class ByteRange:
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start + 1


class DocumentUploadService:
    def __init__(
        self,
        storage: SecureFileStorage,
        inspector: UploadInspectionService,
        uow_factory: UnitOfWorkFactory,
        limits: ProjectLimits,
        max_attempts: int = 3,
    ) -> None:
        self.storage = storage
        self.inspector = inspector
        self.uow_factory = uow_factory
        self.limits = limits
        self.max_attempts = max_attempts

    def upload(self, project_id: uuid.UUID, incoming: IncomingUpload) -> UploadResult:
        staged = incoming.staged_file
        published_key: str | None = None
        try:
            inspected = self.inspector.inspect(
                staged, incoming.original_filename, incoming.declared_mime_type
            )
            try:
                with self.uow_factory() as uow:
                    require_project(uow, project_id)
                    uow.documents.lock_project(project_id)
                    existing = uow.documents.find_active_by_checksum(
                        project_id, staged.checksum
                    )
                    if existing is not None:
                        return self._reuse_existing(uow, existing)
                    usage = uow.documents.project_usage(project_id)
                    self._validate_quota(
                        usage.file_count,
                        usage.total_bytes,
                        usage.total_pages,
                        staged.size_bytes,
                        inspected.page_count or 0,
                    )
                    owner_id = current_user_id.get()
                    if owner_id is not None:
                        user_usage = uow.documents.user_usage(owner_id)
                        self._validate_user_quota(
                            user_usage.file_count,
                            user_usage.total_bytes,
                            user_usage.total_pages,
                            staged.size_bytes,
                            inspected.page_count or 0,
                        )
                    published = staged.publish(self.storage.generate_file_key())
                    published_key = published.file_key
                    document = uow.documents.add(
                        Document(
                            project_id=project_id,
                            original_filename=inspected.original_filename,
                            mime_type=inspected.mime_type,
                            document_type=inspected.document_type,
                            file_size_bytes=staged.size_bytes,
                            page_count=inspected.page_count,
                            checksum=staged.checksum,
                            file_key=published.file_key,
                            processing_status=DocumentProcessingStatus.UPLOADED,
                        )
                    )
                    uow.flush()
                    job = uow.document_jobs.add(
                        DocumentJob(
                            document_id=document.id,
                            max_attempts=self.max_attempts,
                        )
                    )
                    uow.flush()
                    uow.commit()
                    return UploadResult(UploadDisposition.CREATED, document, job)
            except IntegrityError as exc:
                if published_key is not None:
                    self._delete_if_unowned(published_key)
                raise DocumentApiError(
                    409,
                    "DOCUMENT_STATE_CONFLICT",
                    "The document state changed during upload.",
                ) from exc
            except Exception:
                if published_key is not None:
                    self._delete_if_unowned(published_key)
                raise
        finally:
            staged.discard()

    def _reuse_existing(
        self, uow: SqlAlchemyUnitOfWork, document: Document
    ) -> UploadResult:
        active_job = uow.document_jobs.find_active(document.id)
        if active_job is not None:
            return UploadResult(UploadDisposition.ACTIVE_REUSED, document, active_job)
        if document.processing_status == DocumentProcessingStatus.COMPLETED:
            return UploadResult(UploadDisposition.COMPLETED_REUSED, document, None)
        if document.processing_status in {
            DocumentProcessingStatus.UPLOADED,
            DocumentProcessingStatus.PARTIAL,
            DocumentProcessingStatus.FAILED,
        }:
            if document.extraction_file_key is None:
                document.processing_status = DocumentProcessingStatus.UPLOADED
            job = uow.document_jobs.add(
                DocumentJob(document_id=document.id, max_attempts=self.max_attempts)
            )
            uow.flush()
            uow.commit()
            return UploadResult(UploadDisposition.REQUEUED, document, job)
        raise DocumentApiError(
            409,
            "DOCUMENT_STATE_CONFLICT",
            "The document cannot be queued from its current state.",
        )

    def _validate_quota(
        self,
        file_count: int,
        total_bytes: int,
        total_pages: int,
        incoming_bytes: int,
        incoming_pages: int,
    ) -> None:
        if file_count + 1 > self.limits.max_files:
            raise DocumentApiError(
                409,
                "PROJECT_FILE_LIMIT_EXCEEDED",
                "The project file limit would be exceeded.",
                {"current": file_count, "limit": self.limits.max_files},
            )
        if total_bytes + incoming_bytes > self.limits.max_bytes:
            raise DocumentApiError(
                409,
                "PROJECT_BYTE_LIMIT_EXCEEDED",
                "The project storage limit would be exceeded.",
                {
                    "current_bytes": total_bytes,
                    "incoming_bytes": incoming_bytes,
                    "limit_bytes": self.limits.max_bytes,
                },
            )
        if total_pages + incoming_pages > self.limits.max_pages:
            raise DocumentApiError(
                409,
                "PROJECT_PAGE_LIMIT_EXCEEDED",
                "The project PDF page limit would be exceeded.",
                {
                    "current_pages": total_pages,
                    "incoming_pages": incoming_pages,
                    "limit_pages": self.limits.max_pages,
                },
            )

    def _delete_if_unowned(self, file_key: str) -> None:
        try:
            with self.uow_factory() as uow:
                is_owned = uow.documents.find_by_file_key(file_key) is not None
        except SQLAlchemyError:
            return
        if not is_owned:
            try:
                self.storage.delete(file_key)
            except StorageError:
                pass

    def _validate_user_quota(
        self,
        file_count: int,
        total_bytes: int,
        total_pages: int,
        incoming_bytes: int,
        incoming_pages: int,
    ) -> None:
        checks = (
            (
                file_count + 1 > self.limits.user_max_files,
                "USER_FILE_LIMIT_EXCEEDED",
                "The user file limit would be exceeded.",
            ),
            (
                total_bytes + incoming_bytes > self.limits.user_max_bytes,
                "USER_BYTE_LIMIT_EXCEEDED",
                "The user storage limit would be exceeded.",
            ),
            (
                total_pages + incoming_pages > self.limits.user_max_pages,
                "USER_PAGE_LIMIT_EXCEEDED",
                "The user page limit would be exceeded.",
            ),
        )
        for exceeded, code, message in checks:
            if exceeded:
                raise DocumentApiError(409, code, message)


class DocumentQueryService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self.uow_factory = uow_factory

    def list(self, project_id: uuid.UUID) -> list[DocumentListEntry]:
        with self.uow_factory() as uow:
            require_project(uow, project_id)
            documents = list(uow.documents.list_visible_for_project(project_id))
            active_jobs = uow.document_jobs.find_active_for_documents(
                [document.id for document in documents]
            )
            return [
                DocumentListEntry(document, active_jobs.get(document.id))
                for document in documents
            ]

    def get(self, project_id: uuid.UUID, document_id: uuid.UUID) -> DocumentDetail:
        with self.uow_factory() as uow:
            require_project(uow, project_id)
            document = uow.documents.get_visible_for_project(project_id, document_id)
            if document is None:
                raise DocumentApiError(
                    404, "DOCUMENT_NOT_FOUND", "The document was not found."
                )
            active_job = uow.document_jobs.find_active(document.id)
            latest_job = uow.document_jobs.find_latest(document.id)
            return DocumentDetail(document, active_job, latest_job)


class DocumentDeleteService:
    def __init__(
        self, storage: SecureFileStorage, uow_factory: UnitOfWorkFactory
    ) -> None:
        self.storage = storage
        self.uow_factory = uow_factory

    def delete(self, project_id: uuid.UUID, document_id: uuid.UUID) -> None:
        file_keys: list[str] = []
        with self.uow_factory() as uow:
            require_project(uow, project_id)
            document = uow.documents.lock_visible_for_project(project_id, document_id)
            if document is None:
                raise DocumentApiError(
                    404, "DOCUMENT_NOT_FOUND", "The document was not found."
                )
            active_job = uow.document_jobs.find_active(document.id)
            if active_job is not None:
                active_job.status = DocumentJobStatus.FAILED
                active_job.current_stage = DocumentJobStage.FAILED
                active_job.finished_at = datetime.now(UTC)
                active_job.error_code = "DOCUMENT_DELETED"
                active_job.error_message = "The document was deleted."
                active_job.error_retryable = False
            file_keys = [
                key
                for key in (document.file_key, document.extraction_file_key)
                if key is not None
            ]
            document.processing_status = DocumentProcessingStatus.DELETED
            uow.commit()

        for file_key in file_keys:
            try:
                self.storage.delete(file_key)
            except StorageError:
                # Database visibility is authoritative; orphan cleanup can retry later.
                pass


class DocumentContentService:
    def __init__(
        self, storage: SecureFileStorage, uow_factory: UnitOfWorkFactory
    ) -> None:
        self.storage = storage
        self.uow_factory = uow_factory

    def open(self, project_id: uuid.UUID, document_id: uuid.UUID) -> DocumentContent:
        with self.uow_factory() as uow:
            require_project(uow, project_id)
            document = uow.documents.get_visible_for_project(project_id, document_id)
            if document is None:
                raise DocumentApiError(
                    404, "DOCUMENT_NOT_FOUND", "The document was not found."
                )
            try:
                file = self.storage.open(document.file_key)
            except StorageError as exc:
                raise DocumentApiError(
                    503,
                    "DOCUMENT_FILE_UNAVAILABLE",
                    "The document file is temporarily unavailable.",
                ) from exc
            try:
                size_bytes = os.fstat(file.fileno()).st_size
            except OSError as exc:
                file.close()
                raise DocumentApiError(
                    503,
                    "DOCUMENT_FILE_UNAVAILABLE",
                    "The document file is temporarily unavailable.",
                ) from exc
            if size_bytes != document.file_size_bytes:
                file.close()
                raise DocumentApiError(
                    503,
                    "DOCUMENT_FILE_UNAVAILABLE",
                    "The document file is temporarily unavailable.",
                )
            return DocumentContent(
                file, document.original_filename, document.mime_type, size_bytes
            )


def parse_range_header(value: str | None, size_bytes: int) -> ByteRange | None:
    if value is None:
        return None
    unit, separator, specification = value.partition("=")
    if (
        separator != "="
        or unit.lower() != "bytes"
        or "," in specification
        or size_bytes < 1
    ):
        raise _range_error(size_bytes)
    specification = specification.strip()
    if specification.count("-") != 1:
        raise _range_error(size_bytes)
    start_text, end_text = specification.split("-", 1)
    try:
        if not start_text:
            if not end_text.isdigit():
                raise ValueError
            suffix_length = int(end_text)
            if suffix_length <= 0:
                raise ValueError
            start = max(size_bytes - suffix_length, 0)
            end = size_bytes - 1
        else:
            if not start_text.isdigit() or (end_text and not end_text.isdigit()):
                raise ValueError
            start = int(start_text)
            if start < 0 or start >= size_bytes:
                raise ValueError
            end = size_bytes - 1 if not end_text else int(end_text)
            if end < start:
                raise ValueError
            end = min(end, size_bytes - 1)
    except ValueError as exc:
        raise _range_error(size_bytes) from exc
    return ByteRange(start, end)


def _range_error(size_bytes: int) -> DocumentApiError:
    return DocumentApiError(
        416,
        "RANGE_NOT_SATISFIABLE",
        "The requested byte range cannot be satisfied.",
        headers={"Content-Range": f"bytes */{size_bytes}"},
    )
