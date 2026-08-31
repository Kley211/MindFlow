import sys
import uuid
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from apps.api.app.config import Settings
from apps.api.app.db.enums import (
    DocumentJobStatus,
    DocumentProcessingStatus,
    DocumentType,
)
from apps.api.app.db.models import Chunk, Document, DocumentJob, Project
from apps.api.app.db.uow import SqlAlchemyUnitOfWork
from apps.api.app.documents.extraction_artifacts import write_artifact
from apps.api.app.documents.extraction_models import (
    ExtractionArtifact,
    ExtractionSummary,
    ExtractionUnit,
)
from apps.api.app.indexing.chunking import ChunkingConfig, RecursivePageChunker
from apps.api.app.indexing.embedding import OpenAICompatibleEmbeddingProvider
from apps.api.app.indexing.service import DocumentIndexingService, IndexingConfig
from apps.api.app.indexing.tokenization import TiktokenTokenCounter
from apps.api.app.indexing.vector_store import ChromaVectorStore
from apps.api.app.storage import SecureFileStorage

DOCUMENT_ID = uuid.UUID("d8053caf-3139-5b52-a4bf-cb669127cf31")
PROJECT_ID = uuid.UUID("19b2d094-0ee9-5bef-8056-acfcf6044354")


def build(settings: Settings):
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(factory)

    storage = SecureFileStorage(settings.storage_root)
    provider = OpenAICompatibleEmbeddingProvider(
        settings.embedding_base_url,
        settings.embedding_model,
        settings.embedding_timeout_seconds,
        settings.embedding_api_key,
        settings.embedding_dimension,
    )
    store = ChromaVectorStore(settings.chroma_url, settings.chroma_collection)
    service = DocumentIndexingService(
        uow_factory,
        storage,
        RecursivePageChunker(
            TiktokenTokenCounter(settings.token_encoding),
            ChunkingConfig(
                settings.chunk_min_tokens,
                settings.chunk_target_tokens,
                settings.chunk_max_tokens,
                settings.chunk_overlap_ratio,
                settings.chunking_version,
                settings.index_version,
                settings.embedding_model,
            ),
        ),
        provider,
        store,
        IndexingConfig(
            settings.embedding_model,
            settings.embedding_batch_size,
            settings.chunking_version,
            settings.index_version,
            settings.embedding_dimension,
        ),
    )
    return engine, factory, storage, provider, store, service


def seed(settings: Settings) -> None:
    engine, factory, storage, provider, _store, service = build(settings)
    text = ("MindFlow Phase4 keeps deterministic page-aware evidence. " * 80).strip()
    artifact = ExtractionArtifact(
        DOCUMENT_ID,
        "a" * 64,
        [ExtractionUnit(0, 1, text, 0, len(text), "native")],
        ExtractionSummary(1, 1, 0, [], len(text)),
    )
    stored = write_artifact(storage, artifact)
    with factory.begin() as session:
        if session.get(Project, PROJECT_ID) is None:
            session.add(Project(id=PROJECT_ID, name="Phase4 smoke project"))
            session.flush()
        document = Document(
            id=DOCUMENT_ID,
            project_id=PROJECT_ID,
            original_filename="phase4.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
            file_size_bytes=len(text.encode()),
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
            document_id=DOCUMENT_ID,
            status=DocumentJobStatus.PROCESSING,
            started_at=datetime.now(UTC),
        )
        session.add(job)
        session.flush()
        job_id = job.id
    result = service.index(job_id, DOCUMENT_ID, lambda *_args: None)
    provider.close()
    engine.dispose()
    if result.chunk_count < 2 or result.vector_dimension != 8:
        raise SystemExit("Phase4 smoke indexing returned an invalid result")


def verify(settings: Settings) -> None:
    engine, factory, _storage, provider, store, _service = build(settings)
    with factory() as session:
        document = session.get_one(Document, DOCUMENT_ID)
        chunks = session.scalars(
            select(Chunk).where(Chunk.document_id == DOCUMENT_ID)
        ).all()
        if (
            document.processing_status != DocumentProcessingStatus.COMPLETED
            or document.index_version != settings.index_version
            or not chunks
        ):
            raise SystemExit("Phase4 PostgreSQL index state was not persisted")
        vector_ids = [
            chunk.vector_id for chunk in chunks if chunk.vector_id is not None
        ]
    store.ensure_collection(8)
    if not store.contains(vector_ids):
        raise SystemExit("Phase4 Chroma vectors were not persisted")
    result = store.query_project(str(PROJECT_ID), settings.index_version, [1.0] * 8, 5)
    if not result.get("ids") or not result["ids"][0]:
        raise SystemExit("Phase4 project-scoped query returned no vectors")
    provider.close()
    engine.dispose()


def main() -> None:
    settings = Settings()
    if len(sys.argv) != 2 or sys.argv[1] not in {"seed", "verify"}:
        raise SystemExit("usage: phase4_smoke.py seed|verify")
    seed(settings) if sys.argv[1] == "seed" else verify(settings)


if __name__ == "__main__":
    main()
