from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine

from apps.api.app.config import Settings
from apps.api.app.db import (
    SqlAlchemyUnitOfWork,
    create_database_engine,
    create_session_factory,
)
from apps.api.app.documents.extraction_service import DocumentExtractionService
from apps.api.app.documents.job_service import DocumentJobService
from apps.api.app.documents.pdf_extraction import PdfExtractor
from apps.api.app.indexing.chunking import ChunkingConfig, RecursivePageChunker
from apps.api.app.indexing.embedding import OpenAICompatibleEmbeddingProvider
from apps.api.app.indexing.local_embedding import LocalBGEEmbeddingProvider
from apps.api.app.indexing.service import DocumentIndexingService, IndexingConfig
from apps.api.app.indexing.tokenization import TiktokenTokenCounter
from apps.api.app.indexing.vector_store import ChromaVectorStore
from apps.api.app.readiness import build_ocr
from apps.api.app.services import OrphanCleanupService
from apps.api.app.storage import SecureFileStorage


@dataclass
class WorkerRuntime:
    engine: Engine
    jobs: DocumentJobService
    cleanup: OrphanCleanupService
    embedding_provider: OpenAICompatibleEmbeddingProvider | LocalBGEEmbeddingProvider
    vector_store: ChromaVectorStore

    def close(self) -> None:
        self.embedding_provider.close()
        self.vector_store.close()
        self.engine.dispose()


def build_worker_runtime(settings: Settings) -> WorkerRuntime:
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    uow_factory: Callable[[], SqlAlchemyUnitOfWork] = lambda: SqlAlchemyUnitOfWork(
        session_factory
    )
    storage = SecureFileStorage(settings.storage_root)
    extractor = DocumentExtractionService(
        storage,
        PdfExtractor(
            min_visible_chars=settings.pdf_native_min_visible_chars,
            max_replacement_ratio=settings.pdf_native_max_replacement_ratio,
            max_control_ratio=settings.pdf_native_max_control_ratio,
            render_scale=settings.pdf_render_scale,
        ),
        build_ocr(settings),
    )
    embedding_provider: OpenAICompatibleEmbeddingProvider | LocalBGEEmbeddingProvider
    if settings.embedding_provider == "local_bge":
        embedding_provider = LocalBGEEmbeddingProvider(
            settings.local_embed_model_name,
            settings.local_embed_model_path,
            settings.local_embed_device,
            settings.local_embed_normalize,
            settings.embedding_dimension,
        )
    else:
        embedding_provider = OpenAICompatibleEmbeddingProvider(
            settings.embedding_base_url,
            settings.embedding_model,
            settings.embedding_timeout_seconds,
            settings.embedding_api_key,
            settings.embedding_dimension,
        )
    chunker = RecursivePageChunker(
        TiktokenTokenCounter(settings.token_encoding),
        ChunkingConfig(
            min_tokens=settings.chunk_min_tokens,
            target_tokens=settings.chunk_target_tokens,
            max_tokens=settings.chunk_max_tokens,
            overlap_ratio=settings.chunk_overlap_ratio,
            chunking_version=settings.chunking_version,
            index_version=settings.index_version,
            embedding_model=settings.embedding_model,
        ),
    )
    vector_store = ChromaVectorStore(settings.chroma_url, settings.chroma_collection)
    indexer = DocumentIndexingService(
        uow_factory,
        storage,
        chunker,
        embedding_provider,
        vector_store,
        IndexingConfig(
            embedding_model=settings.embedding_model,
            embedding_batch_size=settings.embedding_batch_size,
            chunking_version=settings.chunking_version,
            index_version=settings.index_version,
            expected_dimension=settings.embedding_dimension,
        ),
    )
    return WorkerRuntime(
        engine=engine,
        jobs=DocumentJobService(
            uow_factory,
            storage,
            extractor,
            settings.worker_retry_base_seconds,
            indexer,
        ),
        cleanup=OrphanCleanupService(
            storage, uow_factory, settings.orphan_min_age_seconds
        ),
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
