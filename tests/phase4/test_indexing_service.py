import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.enums import (
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
    DocumentType,
    EmbeddingStatus,
)
from apps.api.app.db.models import Document, DocumentJob, Project
from apps.api.app.documents.extraction_artifacts import write_artifact
from apps.api.app.documents.extraction_models import (
    ExtractionArtifact,
    ExtractionResult,
    ExtractionSummary,
    ExtractionUnit,
)
from apps.api.app.documents.job_service import DocumentJobService
from apps.api.app.indexing.chunking import ChunkingConfig, RecursivePageChunker
from apps.api.app.indexing.errors import IndexingError, IndexingErrorCode
from apps.api.app.indexing.models import EmbeddingBatch, VectorRecord
from apps.api.app.indexing.service import DocumentIndexingService, IndexingConfig
from apps.api.app.storage import SecureFileStorage


class CharacterCounter:
    def count(self, text: str) -> int:
        return len(text)


class FakeProvider:
    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        vectors = tuple(
            (float(index + 1), float(len(text)), 1.0)
            for index, text in enumerate(texts)
        )
        return EmbeddingBatch(vectors, "test-embedding", 3)


class FakeVectorStore:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.records: dict[str, VectorRecord] = {}

    def ensure_collection(self, _dimension: int) -> None:
        pass

    def upsert(self, records: Sequence[VectorRecord]) -> None:
        if self.fail:
            raise IndexingError(
                IndexingErrorCode.VECTOR_WRITE_FAILED,
                "write failed",
                retryable=True,
            )
        self.records.update({record.id: record for record in records})

    def contains(self, ids: Sequence[str]) -> bool:
        return set(ids) <= set(self.records)

    def delete_by_ids(self, ids: Sequence[str]) -> None:
        for vector_id in ids:
            self.records.pop(vector_id, None)

    def delete_document_version(self, _document_id: str, _index_version: str) -> None:
        pass

    def query_project(self, *_args, **_kwargs):
        raise NotImplementedError


def seed_document(
    session_factory: sessionmaker[Session], storage: SecureFileStorage
) -> tuple[uuid.UUID, uuid.UUID]:
    document_id = uuid.uuid4()
    text = "MindFlow Phase4 indexing keeps page provenance. " * 3
    artifact = ExtractionArtifact(
        document_id=document_id,
        source_checksum="a" * 64,
        units=[ExtractionUnit(0, 1, text, 0, len(text), "native")],
        summary=ExtractionSummary(1, 1, 0, [], len(text)),
    )
    stored = write_artifact(storage, artifact)
    with session_factory.begin() as session:
        project = Project(name="Indexing project")
        document = Document(
            id=document_id,
            project=project,
            original_filename="source.pdf",
            mime_type="application/pdf",
            document_type=DocumentType.PDF,
            file_size_bytes=100,
            page_count=1,
            checksum="a" * 64,
            file_key="b" * 32,
            extraction_file_key=stored.file_key,
            extraction_version="phase3-extraction-v1",
            extraction_summary_json=artifact.summary.as_dict(),
            extracted_at=datetime.now(UTC),
            processing_status=DocumentProcessingStatus.PROCESSING,
        )
        session.add(document)
        session.flush()
        job = DocumentJob(
            document_id=document.id,
            status=DocumentJobStatus.PROCESSING,
            started_at=datetime.now(UTC),
        )
        session.add(job)
        session.flush()
        return document.id, job.id


def build_service(uow_factory, storage, vector_store):
    chunker = RecursivePageChunker(
        CharacterCounter(),
        ChunkingConfig(10, 20, 30, 0.1, "chunk-v1", "index-v1", "test-embedding"),
    )
    return DocumentIndexingService(
        uow_factory,
        storage,
        chunker,
        FakeProvider(),
        vector_store,
        IndexingConfig("test-embedding", 2, "chunk-v1", "index-v1", 3),
    )


def test_success_activates_document_only_after_vectors_exist(
    session_factory: sessionmaker[Session], uow_factory, storage_root
) -> None:
    storage = SecureFileStorage(storage_root)
    document_id, job_id = seed_document(session_factory, storage)
    vectors = FakeVectorStore()
    progress = []
    result = build_service(uow_factory, storage, vectors).index(
        job_id,
        document_id,
        lambda stage, total, succeeded, failed: progress.append(
            (stage.value, total, succeeded, failed)
        ),
    )
    with session_factory() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, job_id)
        assert document.index_version == "index-v1"
        assert document.processing_status == DocumentProcessingStatus.COMPLETED
        assert job.status == DocumentJobStatus.COMPLETED
        assert all(
            chunk.embedding_status == EmbeddingStatus.INDEXED
            for chunk in document.chunks
        )
        assert len(vectors.records) == result.chunk_count == len(document.chunks)
    assert [item[0] for item in progress] == sorted(
        [item[0] for item in progress],
        key=["chunking", "embedding", "indexing"].index,
    )


def test_vector_failure_does_not_activate_candidate_index(
    session_factory: sessionmaker[Session], uow_factory, storage_root
) -> None:
    storage = SecureFileStorage(storage_root)
    document_id, job_id = seed_document(session_factory, storage)
    with pytest.raises(IndexingError):
        build_service(uow_factory, storage, FakeVectorStore(fail=True)).index(
            job_id, document_id, lambda *_args: None
        )
    with session_factory() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, job_id)
        assert document.index_version is None
        assert job.status == DocumentJobStatus.PROCESSING
        assert {chunk.embedding_status for chunk in document.chunks} == {
            EmbeddingStatus.FAILED
        }


class StaticExtractor:
    def extract(self, _document, progress):
        text = "Worker extraction continues through Phase4 indexing. " * 3
        progress(DocumentJobStage.EXTRACTING, 1, 1, 0, [])
        return ExtractionResult(
            [ExtractionUnit(0, None, text, 0, len(text), "text")], []
        )


def test_document_job_is_completed_only_after_indexing(
    session_factory: sessionmaker[Session], uow_factory, storage_root
) -> None:
    with session_factory.begin() as session:
        project = Project(name="Worker project")
        document = Document(
            project=project,
            original_filename="source.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
            file_size_bytes=20,
            checksum="c" * 64,
            file_key="d" * 32,
        )
        session.add(document)
        session.flush()
        session.add(DocumentJob(document_id=document.id, max_attempts=3))
        document_id = document.id
    storage = SecureFileStorage(storage_root)
    indexer = build_service(uow_factory, storage, FakeVectorStore())
    jobs = DocumentJobService(uow_factory, storage, StaticExtractor(), 0, indexer)
    claimed = jobs.claim_next()
    assert claimed is not None
    jobs.process(claimed)
    with session_factory() as session:
        document = session.get_one(Document, document_id)
        job = session.query(DocumentJob).filter_by(document_id=document_id).one()
        assert document.extraction_file_key is not None
        assert document.index_version == "index-v1"
        assert job.status == DocumentJobStatus.COMPLETED
        assert job.finished_at is not None
