import threading
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.enums import (
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
    DocumentType,
)
from apps.api.app.db.models import Document, DocumentJob, Project
from apps.api.app.db.uow import SqlAlchemyUnitOfWork
from apps.api.app.documents.extraction_models import ExtractionResult, ExtractionUnit
from apps.api.app.documents.job_service import DocumentJobService
from apps.api.app.documents.processing_errors import (
    ProcessingError,
    ProcessingErrorCode,
)
from apps.api.app.storage import SecureFileStorage


def add_document_and_job(
    session_factory: sessionmaker[Session], index: int
) -> uuid.UUID:
    with session_factory.begin() as session:
        project = Project(name=f"Project {index}")
        document = Document(
            project=project,
            original_filename=f"source-{index}.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
            file_size_bytes=4,
            page_count=None,
            checksum=f"{index + 1:064x}",
            file_key=f"{index + 1:032x}",
        )
        session.add(document)
        session.flush()
        session.add(DocumentJob(document_id=document.id, max_attempts=3))
        return document.id


def test_concurrent_claims_are_atomic_and_distinct(
    session_factory: sessionmaker[Session],
) -> None:
    add_document_and_job(session_factory, 0)
    add_document_and_job(session_factory, 1)
    barrier = threading.Barrier(2)
    claimed: list[uuid.UUID] = []

    def claim() -> None:
        barrier.wait()
        with SqlAlchemyUnitOfWork(session_factory) as uow:
            job = uow.document_jobs.claim_next()
            assert job is not None
            claimed.append(job.id)
            uow.commit()

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(claimed)) == 2


class UnusedExtractor:
    def extract(self, *_args, **_kwargs):
        raise AssertionError("extract must not be called")


class CompletingIndexer:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def index(self, job_id, document_id, progress):
        progress(DocumentJobStage.INDEXING, 1, 1, 0)
        with self.session_factory.begin() as session:
            document = session.get_one(Document, document_id)
            job = session.get_one(DocumentJob, job_id)
            document.index_version = "test-index-v1"
            document.chunking_version = "test-chunk-v1"
            document.embedding_model = "test-embedding"
            document.indexed_at = datetime.now(UTC)
            document.processing_status = DocumentProcessingStatus.COMPLETED
            job.status = DocumentJobStatus.COMPLETED
            job.finished_at = datetime.now(UTC)


def test_startup_recovery_preserves_previous_artifact_state(
    session_factory: sessionmaker[Session], storage_root
) -> None:
    document_id = add_document_and_job(session_factory, 2)
    with session_factory.begin() as session:
        document = session.get_one(Document, document_id)
        job = session.query(DocumentJob).filter_by(document_id=document_id).one()
        document.processing_status = DocumentProcessingStatus.PARTIAL
        document.extraction_file_key = "f" * 32
        document.extraction_version = "phase3-extraction-v1"
        document.extraction_summary_json = {"total_units": 1}
        document.extracted_at = datetime.now(UTC)
        job.status = DocumentJobStatus.PROCESSING
        job.started_at = datetime.now(UTC)
    service = DocumentJobService(
        lambda: SqlAlchemyUnitOfWork(session_factory),
        SecureFileStorage(storage_root),
        UnusedExtractor(),
        0,
        CompletingIndexer(session_factory),
    )
    assert service.recover_interrupted() == 1
    with session_factory() as session:
        document = session.get_one(Document, document_id)
        job = session.query(DocumentJob).filter_by(document_id=document_id).one()
        assert document.processing_status == DocumentProcessingStatus.PARTIAL
        assert job.status == DocumentJobStatus.FAILED
        assert job.error_code == "WORKER_INTERRUPTED"


class FlakyExtractor:
    def __init__(self, failures: int, retryable: bool = True) -> None:
        self.failures = failures
        self.retryable = retryable
        self.calls = 0

    def extract(self, _document, _progress):
        self.calls += 1
        if self.calls <= self.failures:
            raise ProcessingError(
                ProcessingErrorCode.OCR_PROVIDER_UNAVAILABLE,
                "OCR unavailable.",
                retryable=self.retryable,
            )
        return ExtractionResult([ExtractionUnit(0, None, "MindFlow", 0, 8, "text")], [])


def test_retry_ceiling_is_exactly_three_attempts(
    session_factory: sessionmaker[Session], storage_root
) -> None:
    document_id = add_document_and_job(session_factory, 3)
    extractor = FlakyExtractor(2)
    service = DocumentJobService(
        lambda: SqlAlchemyUnitOfWork(session_factory),
        SecureFileStorage(storage_root),
        extractor,
        0,
        CompletingIndexer(session_factory),
    )
    claimed = service.claim_next()
    assert claimed is not None and claimed.document.id == document_id
    service.process(claimed)
    with session_factory() as session:
        job = session.query(DocumentJob).filter_by(document_id=document_id).one()
        assert job.status == DocumentJobStatus.COMPLETED
        assert job.attempt_count == 3
        assert extractor.calls == 3


def test_permanent_error_is_not_retried(
    session_factory: sessionmaker[Session], storage_root
) -> None:
    document_id = add_document_and_job(session_factory, 4)
    extractor = FlakyExtractor(10, retryable=False)
    service = DocumentJobService(
        lambda: SqlAlchemyUnitOfWork(session_factory),
        SecureFileStorage(storage_root),
        extractor,
        0,
        CompletingIndexer(session_factory),
    )
    claimed = service.claim_next()
    assert claimed is not None
    service.process(claimed)
    with session_factory() as session:
        job = session.query(DocumentJob).filter_by(document_id=document_id).one()
        assert job.status == DocumentJobStatus.FAILED
        assert job.attempt_count == 1
        assert extractor.calls == 1
