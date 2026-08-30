import uuid
from dataclasses import dataclass
from enum import Enum

from sqlalchemy.exc import IntegrityError

from ..db.enums import DocumentProcessingStatus
from ..db.models import Document, DocumentJob
from ..projects.service import require_project
from ..services import UnitOfWorkFactory
from .errors import DocumentApiError


class RebuildDisposition(str, Enum):
    QUEUED = "queued"
    ACTIVE_REUSED = "active_reused"


@dataclass(frozen=True)
class RebuildResult:
    disposition: RebuildDisposition
    document: Document
    job: DocumentJob


class DocumentRebuildService:
    def __init__(self, uow_factory: UnitOfWorkFactory, max_attempts: int) -> None:
        self.uow_factory = uow_factory
        self.max_attempts = max_attempts

    def rebuild(self, project_id: uuid.UUID, document_id: uuid.UUID) -> RebuildResult:
        try:
            with self.uow_factory() as uow:
                require_project(uow, project_id)
                document = uow.documents.lock_visible_for_project(
                    project_id, document_id
                )
                if document is None:
                    raise DocumentApiError(
                        404, "DOCUMENT_NOT_FOUND", "The document was not found."
                    )
                active = uow.document_jobs.find_active(document.id)
                if active is not None:
                    return RebuildResult(
                        RebuildDisposition.ACTIVE_REUSED, document, active
                    )
                if document.processing_status in {
                    DocumentProcessingStatus.PROCESSING,
                    DocumentProcessingStatus.DELETED,
                }:
                    raise DocumentApiError(
                        409,
                        "DOCUMENT_STATE_CONFLICT",
                        "The document cannot be rebuilt from its current state.",
                    )
                job = uow.document_jobs.add(
                    DocumentJob(document_id=document.id, max_attempts=self.max_attempts)
                )
                uow.flush()
                uow.commit()
                return RebuildResult(RebuildDisposition.QUEUED, document, job)
        except IntegrityError as exc:
            raise DocumentApiError(
                409,
                "DOCUMENT_STATE_CONFLICT",
                "The document state changed while the rebuild was queued.",
            ) from exc
