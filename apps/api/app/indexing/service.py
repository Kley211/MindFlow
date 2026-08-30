import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

from ..db.enums import (
    DocumentJobStage,
    DocumentJobStatus,
    DocumentProcessingStatus,
    EmbeddingStatus,
)
from ..db.models import Chunk, Document
from ..documents.extraction_artifacts import load_artifact
from ..services import UnitOfWorkFactory
from ..storage import SecureFileStorage
from .chunking import RecursivePageChunker
from .embedding import EmbeddingProvider
from .errors import IndexingError, IndexingErrorCode
from .models import ChunkDraft, IndexingResult, SourceUnit, VectorRecord
from .vector_store import VectorStore

ProgressCallback = Callable[[DocumentJobStage, int, int, int], None]


@dataclass(frozen=True)
class IndexingConfig:
    embedding_model: str
    embedding_batch_size: int
    chunking_version: str
    index_version: str
    expected_dimension: int | None


class DocumentIndexingService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        storage: SecureFileStorage,
        chunker: RecursivePageChunker,
        provider: EmbeddingProvider,
        vector_store: VectorStore,
        config: IndexingConfig,
    ) -> None:
        self.uow_factory = uow_factory
        self.storage = storage
        self.chunker = chunker
        self.provider = provider
        self.vector_store = vector_store
        self.config = config
        self.logger = logging.getLogger("mindflow.indexing")

    def index(
        self,
        job_id: uuid.UUID,
        document_id: uuid.UUID,
        progress: ProgressCallback,
    ) -> IndexingResult:
        document = self._load_document(document_id)
        units = self._load_units(document)
        drafts = self.chunker.split(
            document.id,
            document.checksum,
            cast(str, document.extraction_version),
            units,
        )
        progress(DocumentJobStage.CHUNKING, len(drafts), len(drafts), 0)
        preserve_active = document.index_version == self.config.index_version
        self._store_candidates(document.id, document.checksum, drafts, preserve_active)

        vectors: list[tuple[float, ...]] = []
        dimension: int | None = None
        embedded = 0
        progress(DocumentJobStage.EMBEDDING, len(drafts), 0, 0)
        try:
            for draft_batch in self._batches(drafts):
                result = self.provider.embed([draft.text for draft in draft_batch])
                if result.model != self.config.embedding_model or len(
                    result.vectors
                ) != len(draft_batch):
                    raise IndexingError(
                        IndexingErrorCode.EMBEDDING_RESPONSE_INVALID,
                        "The embedding provider returned an unexpected model.",
                    )
                if dimension is None:
                    dimension = result.dimension
                elif result.dimension != dimension:
                    raise IndexingError(
                        IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                        "Embedding batches used different vector dimensions.",
                    )
                vectors.extend(result.vectors)
                embedded += len(draft_batch)
                progress(DocumentJobStage.EMBEDDING, len(drafts), embedded, 0)
        except IndexingError:
            self._handle_failed_candidate(document.id, preserve_active, [])
            raise
        assert dimension is not None
        if (
            self.config.expected_dimension is not None
            and dimension != self.config.expected_dimension
        ):
            self._handle_failed_candidate(document.id, preserve_active, [])
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                "The generated vectors have an unexpected dimension.",
            )

        records = self._vector_records(document, drafts, vectors)
        written_ids: list[str] = []
        progress(DocumentJobStage.INDEXING, len(records), 0, 0)
        try:
            self.vector_store.ensure_collection(dimension)
            for record_batch in self._batches(records):
                self.vector_store.upsert(record_batch)
                written_ids.extend(record.id for record in record_batch)
                progress(
                    DocumentJobStage.INDEXING,
                    len(records),
                    len(written_ids),
                    0,
                )
            if not self.vector_store.contains([record.id for record in records]):
                raise IndexingError(
                    IndexingErrorCode.VECTOR_WRITE_FAILED,
                    "The vector store did not persist every document chunk.",
                    retryable=True,
                )
        except IndexingError:
            self._handle_failed_candidate(document.id, preserve_active, written_ids)
            raise

        old_version = self._activate(
            job_id,
            document.id,
            cast(str, document.extraction_file_key),
            len(drafts),
        )
        if old_version is not None and old_version != self.config.index_version:
            self._cleanup_old_version(document.id, old_version)
        return IndexingResult(len(drafts), dimension, self.config.index_version)

    def _load_document(self, document_id: uuid.UUID) -> Document:
        with self.uow_factory() as uow:
            document = uow.documents.get(document_id)
            if (
                document is None
                or document.extraction_file_key is None
                or document.extraction_version is None
            ):
                raise IndexingError(
                    IndexingErrorCode.EXTRACTION_ARTIFACT_INVALID,
                    "The document does not have a valid extraction artifact.",
                )
            uow.session.expunge(document)
            return document

    def _load_units(self, document: Document) -> list[SourceUnit]:
        try:
            payload = load_artifact(
                self.storage,
                cast(str, document.extraction_file_key),
                document_id=document.id,
                source_checksum=document.checksum,
            )
            raw_units = cast(list[dict[str, object]], payload["units"])
            return [
                SourceUnit(
                    unit_index=cast(int, unit["unit_index"]),
                    page_number=cast(int | None, unit["page_number"]),
                    text=cast(str, unit["text"]),
                    char_start=cast(int, unit["char_start"]),
                    char_end=cast(int, unit["char_end"]),
                    extraction_method=cast(str, unit["extraction_method"]),
                )
                for unit in raw_units
            ]
        except IndexingError:
            raise
        except Exception as exc:
            raise IndexingError(
                IndexingErrorCode.EXTRACTION_ARTIFACT_INVALID,
                "The extraction artifact could not be validated.",
            ) from exc

    def _store_candidates(
        self,
        document_id: uuid.UUID,
        source_checksum: str,
        drafts: Sequence[ChunkDraft],
        preserve_active: bool,
    ) -> None:
        candidates = [
            Chunk(
                id=draft.id,
                document_id=document_id,
                page_number=draft.page_number,
                chunk_index=draft.chunk_index,
                text=draft.text,
                char_start=draft.char_start,
                char_end=draft.char_end,
                token_count=draft.token_count,
                chunking_version=self.config.chunking_version,
                source_checksum=source_checksum,
                embedding_status=EmbeddingStatus.PENDING,
                vector_id=draft.vector_id,
                embedding_model=self.config.embedding_model,
                index_version=self.config.index_version,
            )
            for draft in drafts
        ]
        with self.uow_factory() as uow:
            uow.chunks.synchronize_candidates(
                document_id,
                self.config.index_version,
                candidates,
                preserve_indexed=preserve_active,
            )
            uow.commit()

    def _vector_records(
        self,
        document: Document,
        drafts: Sequence[ChunkDraft],
        vectors: Sequence[tuple[float, ...]],
    ) -> list[VectorRecord]:
        records: list[VectorRecord] = []
        for draft, vector in zip(drafts, vectors, strict=True):
            metadata: dict[str, str | int | float | bool] = {
                "user_id": str(document.owner_id),
                "project_id": str(document.project_id),
                "document_id": str(document.id),
                "chunk_id": str(draft.id),
                "chunk_index": draft.chunk_index,
                "index_version": self.config.index_version,
                "chunking_version": self.config.chunking_version,
                "embedding_model": self.config.embedding_model,
                "source_checksum": document.checksum,
            }
            if draft.page_number is not None:
                metadata["page_number"] = draft.page_number
            records.append(VectorRecord(draft.vector_id, vector, draft.text, metadata))
        return records

    def _activate(
        self,
        job_id: uuid.UUID,
        document_id: uuid.UUID,
        extraction_file_key: str,
        chunk_count: int,
    ) -> str | None:
        try:
            with self.uow_factory() as uow:
                job = uow.document_jobs.lock(job_id)
                document = uow.documents.lock(document_id)
                if (
                    job is None
                    or document is None
                    or job.status != DocumentJobStatus.PROCESSING
                    or document.extraction_file_key != extraction_file_key
                ):
                    raise IndexingError(
                        IndexingErrorCode.INDEX_ACTIVATION_FAILED,
                        "The document job is no longer active.",
                    )
                chunks = uow.chunks.list_for_document(
                    document_id, self.config.index_version
                )
                if len(chunks) != chunk_count:
                    raise IndexingError(
                        IndexingErrorCode.INDEX_ACTIVATION_FAILED,
                        "The candidate index is incomplete.",
                    )
                old_version = document.index_version
                uow.chunks.set_version_status(
                    document_id, self.config.index_version, EmbeddingStatus.INDEXED
                )
                document.index_version = self.config.index_version
                document.chunking_version = self.config.chunking_version
                document.embedding_model = self.config.embedding_model
                document.indexed_at = datetime.now(UTC)
                document.processing_status = DocumentProcessingStatus.COMPLETED
                job.status = DocumentJobStatus.COMPLETED
                job.current_stage = DocumentJobStage.COMPLETED
                job.total_units = chunk_count
                job.processed_units = chunk_count
                job.succeeded_units = chunk_count
                job.failed_units = 0
                job.finished_at = datetime.now(UTC)
                job.error_code = None
                job.error_message = None
                job.error_retryable = None
                uow.commit()
                return old_version
        except IndexingError:
            raise
        except Exception as exc:
            raise IndexingError(
                IndexingErrorCode.INDEX_ACTIVATION_FAILED,
                "The document index could not be activated.",
                retryable=True,
            ) from exc

    def _handle_failed_candidate(
        self, document_id: uuid.UUID, preserve_active: bool, written_ids: list[str]
    ) -> None:
        if preserve_active:
            return
        with self.uow_factory() as uow:
            uow.chunks.set_version_status(
                document_id, self.config.index_version, EmbeddingStatus.FAILED
            )
            uow.commit()
        if written_ids:
            self.vector_store.delete_by_ids(written_ids)

    def _cleanup_old_version(self, document_id: uuid.UUID, old_version: str) -> None:
        try:
            self.vector_store.delete_document_version(str(document_id), old_version)
            with self.uow_factory() as uow:
                uow.chunks.delete_version(document_id, old_version)
                uow.commit()
        except IndexingError as exc:
            self.logger.warning(
                "old document index cleanup failed",
                extra={
                    "operation": "cleanup_document_index",
                    "document_id": str(document_id),
                    "index_version": old_version,
                    "error_code": exc.code.value,
                },
            )

    def _batches[T](self, items: Sequence[T]) -> list[Sequence[T]]:
        size = self.config.embedding_batch_size
        return [items[index : index + size] for index in range(0, len(items), size)]
