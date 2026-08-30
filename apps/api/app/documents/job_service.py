import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import SQLAlchemyError

from ..db.enums import DocumentJobStage, DocumentJobStatus, DocumentProcessingStatus
from ..db.models import Document
from ..indexing.errors import IndexingError, IndexingErrorCode
from ..indexing.service import DocumentIndexingService
from ..services import UnitOfWorkFactory
from ..storage import SecureFileStorage, StorageError
from .extraction_artifacts import write_artifact
from .extraction_models import EXTRACTION_VERSION, ExtractionArtifact, ExtractionResult
from .extraction_service import DocumentExtractionService
from .processing_errors import ProcessingError, ProcessingErrorCode


@dataclass(frozen=True)
class ClaimedJob:
    job_id: uuid.UUID
    document: Document
    attempt_count: int
    max_attempts: int
    had_index: bool


class DocumentJobService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        storage: SecureFileStorage,
        extractor: DocumentExtractionService,
        retry_base_seconds: float,
        indexer: DocumentIndexingService,
    ) -> None:
        self.uow_factory = uow_factory
        self.storage = storage
        self.extractor = extractor
        self.indexer = indexer
        self.retry_base_seconds = retry_base_seconds

    def claim_next(self) -> ClaimedJob | None:
        with self.uow_factory() as uow:
            job = uow.document_jobs.claim_next()
            if job is None:
                return None
            document = uow.documents.lock(job.document_id)
            if document is None:
                return None
            if document.owner_id != job.owner_id:
                job.status = DocumentJobStatus.FAILED
                job.current_stage = DocumentJobStage.FAILED
                job.finished_at = datetime.now(UTC)
                job.error_code = ProcessingErrorCode.WORKER_INTERRUPTED.value
                job.error_message = "The job ownership metadata is inconsistent."
                job.error_retryable = False
                uow.commit()
                return None
            had_index = document.index_version is not None
            if not had_index:
                document.processing_status = DocumentProcessingStatus.PROCESSING
            uow.flush()
            claimed = ClaimedJob(
                job.id,
                document,
                job.attempt_count,
                job.max_attempts,
                had_index,
            )
            uow.commit()
            return claimed

    def process(self, claimed: ClaimedJob) -> None:
        attempt = claimed.attempt_count
        while True:
            try:
                result = self.extractor.extract(
                    claimed.document,
                    lambda stage, total, succeeded, failed, pages: self.update_progress(
                        claimed.job_id, stage, total, succeeded, failed, pages
                    ),
                )
                if not self.publish(claimed, result):
                    return
                break
            except ProcessingError as error:
                if error.retryable and attempt < claimed.max_attempts:
                    time.sleep(self.retry_base_seconds * (2 ** (attempt - 1)))
                    try:
                        attempt = self.increment_attempt(
                            claimed.job_id, DocumentJobStage.EXTRACTING
                        )
                    except ProcessingError:
                        return
                    continue
                self.fail(claimed, error)
                return
            except Exception:  # noqa: BLE001 - isolate unexpected per-job failures.
                self.fail(
                    claimed,
                    ProcessingError(
                        ProcessingErrorCode.PDF_EXTRACTION_FAILED,
                        "Document processing failed.",
                    ),
                )
                return
        while True:
            try:
                self.indexer.index(
                    claimed.job_id,
                    claimed.document.id,
                    lambda stage, total, succeeded, failed: self.update_progress(
                        claimed.job_id, stage, total, succeeded, failed, []
                    ),
                )
                return
            except IndexingError as error:
                if error.retryable and attempt < claimed.max_attempts:
                    time.sleep(self.retry_base_seconds * (2 ** (attempt - 1)))
                    try:
                        attempt = self.increment_attempt(
                            claimed.job_id, DocumentJobStage.CHUNKING
                        )
                    except ProcessingError:
                        return
                    continue
                self.fail(claimed, error)
                return
            except Exception:  # noqa: BLE001 - isolate unexpected index failures.
                self.fail(
                    claimed,
                    IndexingError(
                        IndexingErrorCode.INDEX_ACTIVATION_FAILED,
                        "Document indexing failed.",
                    ),
                )
                return

    def update_progress(
        self,
        job_id: uuid.UUID,
        stage: DocumentJobStage,
        total: int,
        succeeded: int,
        failed: int,
        failed_pages: list[int],
    ) -> None:
        with self.uow_factory() as uow:
            job = uow.document_jobs.lock(job_id)
            if job is None or job.status != DocumentJobStatus.PROCESSING:
                return
            job.current_stage = stage
            job.total_units = total
            job.succeeded_units = succeeded
            job.failed_units = failed
            job.processed_units = succeeded + failed
            job.failed_pages_json = failed_pages
            uow.commit()

    def increment_attempt(self, job_id: uuid.UUID, stage: DocumentJobStage) -> int:
        with self.uow_factory() as uow:
            job = uow.document_jobs.lock(job_id)
            if job is None or job.status != DocumentJobStatus.PROCESSING:
                raise ProcessingError(
                    ProcessingErrorCode.WORKER_INTERRUPTED,
                    "The processing job is no longer active.",
                )
            job.attempt_count += 1
            job.current_stage = stage
            uow.commit()
            return job.attempt_count

    def publish(self, claimed: ClaimedJob, result: ExtractionResult) -> bool:
        self.update_progress(
            claimed.job_id,
            DocumentJobStage.FINALIZING,
            result.summary.total_units,
            result.summary.succeeded_units,
            result.summary.failed_units,
            result.failed_pages,
        )
        artifact = ExtractionArtifact(
            document_id=claimed.document.id,
            source_checksum=claimed.document.checksum,
            units=result.units,
            summary=result.summary,
        )
        stored = write_artifact(self.storage, artifact)
        old_key: str | None = None
        try:
            with self.uow_factory() as uow:
                job = uow.document_jobs.lock(claimed.job_id)
                document = uow.documents.lock(claimed.document.id)
                if (
                    job is None
                    or document is None
                    or job.status != DocumentJobStatus.PROCESSING
                ):
                    raise ProcessingError(
                        ProcessingErrorCode.WORKER_INTERRUPTED,
                        "The processing job is no longer active.",
                    )
                old_key = document.extraction_file_key
                document.extraction_file_key = stored.file_key
                document.extraction_version = EXTRACTION_VERSION
                document.extraction_summary_json = result.summary.as_dict()
                document.extracted_at = datetime.now(UTC)
                job.total_units = result.summary.total_units
                job.processed_units = result.summary.total_units
                job.succeeded_units = result.summary.succeeded_units
                job.failed_units = result.summary.failed_units
                job.failed_pages_json = result.failed_pages
                if result.failed_pages:
                    if not claimed.had_index:
                        document.processing_status = DocumentProcessingStatus.PARTIAL
                    job.status = DocumentJobStatus.FAILED
                    job.current_stage = DocumentJobStage.FAILED
                    job.finished_at = datetime.now(UTC)
                    job.error_code = ProcessingErrorCode.OCR_RECOGNITION_FAILED.value
                    job.error_message = "Some pages could not be recognized."
                    job.error_retryable = False
                else:
                    if not claimed.had_index:
                        document.processing_status = DocumentProcessingStatus.PROCESSING
                    job.current_stage = DocumentJobStage.CHUNKING
                    job.finished_at = None
                    job.error_code = None
                    job.error_message = None
                    job.error_retryable = None
                uow.commit()
        except SQLAlchemyError:
            # Unknown commit outcome: preserve the candidate until orphan cleanup can decide.
            raise
        except Exception:
            try:
                self.storage.delete(stored.file_key)
            except StorageError:
                pass
            raise
        if old_key is not None and old_key != stored.file_key:
            try:
                self.storage.delete(old_key)
            except StorageError:
                pass
        return not result.failed_pages

    def fail(self, claimed: ClaimedJob, error: ProcessingError | IndexingError) -> None:
        with self.uow_factory() as uow:
            job = uow.document_jobs.lock(claimed.job_id)
            document = uow.documents.lock(claimed.document.id)
            if (
                job is None
                or document is None
                or job.status != DocumentJobStatus.PROCESSING
            ):
                return
            job.status = DocumentJobStatus.FAILED
            job.current_stage = DocumentJobStage.FAILED
            job.finished_at = datetime.now(UTC)
            job.error_code = error.code.value
            job.error_message = error.safe_message
            job.error_retryable = error.retryable
            if not claimed.had_index:
                document.processing_status = DocumentProcessingStatus.FAILED
            uow.commit()

    def recover_interrupted(self) -> int:
        recovered = 0
        with self.uow_factory() as uow:
            for job in uow.document_jobs.list_processing():
                document = uow.documents.lock(job.document_id)
                job.status = DocumentJobStatus.FAILED
                job.current_stage = DocumentJobStage.FAILED
                job.finished_at = datetime.now(UTC)
                job.error_code = ProcessingErrorCode.WORKER_INTERRUPTED.value
                job.error_message = "Processing was interrupted before completion."
                job.error_retryable = True
                if (
                    document is not None
                    and document.index_version is None
                    and document.processing_status
                    == DocumentProcessingStatus.PROCESSING
                ):
                    document.processing_status = DocumentProcessingStatus.FAILED
                recovered += 1
            uow.commit()
        return recovered
