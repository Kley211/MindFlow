import math
import uuid

from sqlalchemy import select

from ..db.enums import DocumentProcessingStatus, EmbeddingStatus
from ..db.models import Chunk, Document
from ..indexing.embedding import EmbeddingProvider
from ..indexing.errors import IndexingError, IndexingErrorCode
from ..indexing.vector_store import VectorStore
from ..services import UnitOfWorkFactory
from .errors import RagError, RagErrorCode
from .models import RetrievedChunk


class Retriever:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        embedder: EmbeddingProvider,
        vector_store: VectorStore,
        index_version: str,
        embedding_model: str,
    ) -> None:
        self.uow_factory, self.embedder, self.vector_store = (
            uow_factory,
            embedder,
            vector_store,
        )
        self.index_version, self.embedding_model = index_version, embedding_model

    def retrieve(
        self,
        project_id: uuid.UUID,
        question: str,
        top_k: int,
        document_ids: tuple[uuid.UUID, ...] = (),
    ) -> tuple[RetrievedChunk, ...]:
        if document_ids:
            with self.uow_factory() as uow:
                owned_ids = set(
                    uow.session.scalars(
                        select(Document.id).where(
                            Document.id.in_(document_ids),
                            Document.project_id == project_id,
                            Document.processing_status
                            == DocumentProcessingStatus.COMPLETED,
                        )
                    ).all()
                )
            if owned_ids != set(document_ids):
                raise RagError(
                    RagErrorCode.INVALID_QUERY,
                    "One or more selected documents are unavailable in this project.",
                )
        try:
            batch = self.embedder.embed([question])
            if batch.model != self.embedding_model or not batch.vectors:
                raise ValueError("embedding model mismatch")
            embedding = batch.vectors[0]
            self.vector_store.ensure_collection(len(embedding))
            result = self.vector_store.query_project(
                str(project_id),
                self.index_version,
                embedding,
                top_k,
                [str(item) for item in document_ids] or None,
            )
            ids, distances, metadatas, documents = (
                result.get(key, [[]])
                for key in ("ids", "distances", "metadatas", "documents")
            )
            ids, distances, metadatas, documents = (
                value[0]
                if isinstance(value, list) and value and isinstance(value[0], list)
                else value
                for value in (ids, distances, metadatas, documents)
            )
            if not all(
                isinstance(value, list)
                for value in (ids, distances, metadatas, documents)
            ) or not (len(ids) == len(distances) == len(metadatas) == len(documents)):
                raise ValueError("invalid retrieval response")
        except RagError:
            raise
        except IndexingError as exc:
            code = (
                RagErrorCode.EMBEDDING_PROVIDER_UNAVAILABLE
                if exc.code == IndexingErrorCode.EMBEDDING_PROVIDER_UNAVAILABLE
                else RagErrorCode.VECTOR_STORE_UNAVAILABLE
            )
            raise RagError(code, exc.safe_message, retryable=exc.retryable) from exc
        except Exception as exc:
            raise RagError(
                RagErrorCode.RETRIEVAL_RESPONSE_INVALID,
                "The retrieval response was invalid.",
            ) from exc
        parsed: list[tuple[uuid.UUID, float]] = []
        for raw_id, raw_score, metadata in zip(ids, distances, metadatas, strict=True):
            try:
                score = float(raw_score)
                if metadata is not None and not isinstance(metadata, dict):
                    raise ValueError
                chunk_id = metadata.get("chunk_id", raw_id) if metadata else raw_id
                item_id = uuid.UUID(str(chunk_id))
                if not math.isfinite(score):
                    raise ValueError
            except (TypeError, ValueError, AttributeError) as exc:
                raise RagError(
                    RagErrorCode.RETRIEVAL_RESPONSE_INVALID,
                    "The retrieval response was invalid.",
                ) from exc
            # Chroma returns cosine distance (smaller is better); expose similarity-like rank.
            parsed.append((item_id, 1.0 - score))
        if not parsed:
            return ()
        with self.uow_factory() as uow:
            statement = (
                select(Chunk, Document)
                .join(Document, Document.id == Chunk.document_id)
                .where(
                    Chunk.id.in_([item[0] for item in parsed]),
                    Chunk.embedding_status == EmbeddingStatus.INDEXED,
                    Chunk.index_version == self.index_version,
                    Document.project_id == project_id,
                    Document.processing_status != DocumentProcessingStatus.DELETED,
                )
            )
            if document_ids:
                statement = statement.where(Document.id.in_(document_ids))
            rows = uow.session.execute(statement).all()
            by_id = {chunk.id: (chunk, document) for chunk, document in rows}
        output: list[RetrievedChunk] = []
        seen: set[uuid.UUID] = set()
        for (chunk_id, score), metadata, text in zip(
            parsed, metadatas, documents, strict=True
        ):
            if chunk_id in seen or chunk_id not in by_id:
                continue
            chunk, document = by_id[chunk_id]
            if (
                not isinstance(text, str)
                or metadata
                and str(metadata.get("source_checksum", chunk.source_checksum))
                != chunk.source_checksum
            ):
                continue
            seen.add(chunk_id)
            output.append(
                RetrievedChunk(
                    chunk.id,
                    document.id,
                    document.original_filename,
                    chunk.page_number,
                    chunk.char_start,
                    chunk.char_end,
                    chunk.text,
                    chunk.source_checksum,
                    chunk.index_version,
                    score,
                )
            )
        return tuple(output)
