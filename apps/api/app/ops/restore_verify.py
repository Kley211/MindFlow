import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..db.enums import DocumentProcessingStatus, EmbeddingStatus
from ..db.models import ChatMessage, Chunk, Document, Note, User
from ..documents.extraction_artifacts import load_artifact
from ..indexing.vector_store import VectorStore
from ..storage import SecureFileStorage


class RestoreVerificationError(RuntimeError):
    pass


@dataclass(frozen=True)
class RestoreVerificationResult:
    users: int
    documents: int
    files: int
    active_vectors: int
    citations: int

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


class RestoreVerifier:
    def __init__(
        self,
        session: Session,
        storage: SecureFileStorage,
        vector_store: VectorStore,
    ) -> None:
        self.session = session
        self.storage = storage
        self.vector_store = vector_store

    def verify(
        self,
        *,
        expected_migration: str,
        require_users: int = 2,
    ) -> RestoreVerificationResult:
        migration = self.session.scalar(text("SELECT version_num FROM alembic_version"))
        if migration != expected_migration:
            raise RestoreVerificationError(
                f"migration mismatch: expected {expected_migration}, found {migration}"
            )
        user_count = int(self.session.scalar(select(func.count(User.id))) or 0)
        if user_count < require_users:
            raise RestoreVerificationError(
                f"restore contains {user_count} users; {require_users} required"
            )
        self._verify_owner_chains()
        documents = self.session.scalars(
            select(Document).where(
                Document.processing_status != DocumentProcessingStatus.DELETED
            )
        ).all()
        file_count = self._verify_files(documents)
        chunks = self._active_chunks()
        self._verify_vectors(chunks)
        citation_count = self._verify_citations(chunks)
        return RestoreVerificationResult(
            user_count,
            len(documents),
            file_count,
            len(chunks),
            citation_count,
        )

    def _verify_owner_chains(self) -> None:
        checks = {
            "document/project": "SELECT count(*) FROM documents d JOIN projects p ON p.id = d.project_id WHERE d.owner_id <> p.owner_id",
            "job/document": "SELECT count(*) FROM document_jobs j JOIN documents d ON d.id = j.document_id WHERE j.owner_id <> d.owner_id",
            "session/project": "SELECT count(*) FROM chat_sessions s JOIN projects p ON p.id = s.project_id WHERE s.owner_id <> p.owner_id",
            "message/session": "SELECT count(*) FROM chat_messages m JOIN chat_sessions s ON s.id = m.session_id WHERE m.owner_id <> s.owner_id",
            "note/project": "SELECT count(*) FROM notes n JOIN projects p ON p.id = n.project_id WHERE n.owner_id <> p.owner_id",
        }
        for name, statement in checks.items():
            mismatches = int(self.session.scalar(text(statement)) or 0)
            if mismatches:
                raise RestoreVerificationError(
                    f"owner chain mismatch for {name}: {mismatches}"
                )

    def _verify_files(self, documents: Sequence[Document]) -> int:
        file_count = 0
        for document in documents:
            try:
                with self.storage.open(document.file_key) as source:
                    digest = hashlib.sha256()
                    size = 0
                    while chunk := source.read(1024 * 1024):
                        digest.update(chunk)
                        size += len(chunk)
            except Exception as exc:
                raise RestoreVerificationError(
                    f"source file is unavailable: {document.id}"
                ) from exc
            if (
                size != document.file_size_bytes
                or digest.hexdigest() != document.checksum
            ):
                raise RestoreVerificationError(
                    f"source file checksum mismatch: {document.id}"
                )
            file_count += 1
            if document.extraction_file_key is not None:
                try:
                    load_artifact(
                        self.storage,
                        document.extraction_file_key,
                        document_id=document.id,
                        source_checksum=document.checksum,
                    )
                except Exception as exc:
                    raise RestoreVerificationError(
                        f"extraction artifact is invalid: {document.id}"
                    ) from exc
                file_count += 1
        return file_count

    def _active_chunks(self) -> list[tuple[Chunk, Document]]:
        rows = self.session.execute(
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Document.processing_status != DocumentProcessingStatus.DELETED,
                Document.index_version.is_not(None),
                Chunk.index_version == Document.index_version,
                Chunk.embedding_status == EmbeddingStatus.INDEXED,
                Chunk.vector_id.is_not(None),
            )
            .order_by(Chunk.vector_id)
        ).all()
        return [(row[0], row[1]) for row in rows]

    def _verify_vectors(self, chunks: list[tuple[Chunk, Document]]) -> None:
        for offset in range(0, len(chunks), 200):
            batch = chunks[offset : offset + 200]
            ids = [str(chunk.vector_id) for chunk, _document in batch]
            metadata_by_id = self.vector_store.get_metadata(ids)
            if set(metadata_by_id) != set(ids):
                raise RestoreVerificationError("active vectors are missing from Chroma")
            for chunk, document in batch:
                metadata = metadata_by_id[str(chunk.vector_id)]
                expected: dict[str, str | int] = {
                    "user_id": str(document.owner_id),
                    "project_id": str(document.project_id),
                    "document_id": str(document.id),
                    "chunk_id": str(chunk.id),
                    "chunk_index": chunk.chunk_index,
                    "index_version": chunk.index_version,
                    "source_checksum": chunk.source_checksum,
                }
                if chunk.page_number is not None:
                    expected["page_number"] = chunk.page_number
                if any(metadata.get(key) != value for key, value in expected.items()):
                    raise RestoreVerificationError(
                        f"vector metadata mismatch: {chunk.vector_id}"
                    )

    def _verify_citations(self, chunks: list[tuple[Chunk, Document]]) -> int:
        chunks_by_id = {chunk.id: chunk for chunk, _document in chunks}
        document_ids = {document.id for _chunk, document in chunks}
        payloads = [
            *self.session.scalars(select(ChatMessage.citations_json)).all(),
            *self.session.scalars(select(Note.citations_json)).all(),
        ]
        count = 0
        for payload in payloads:
            for citation in payload:
                self._verify_citation(citation, chunks_by_id, document_ids)
                count += 1
        return count

    @staticmethod
    def _verify_citation(
        citation: dict[str, Any],
        chunks_by_id: dict[uuid.UUID, Chunk],
        document_ids: set[uuid.UUID],
    ) -> None:
        try:
            document_id = uuid.UUID(str(citation["document_id"]))
            chunk_id = uuid.UUID(str(citation["chunk_id"]))
            chunk = chunks_by_id[chunk_id]
        except (KeyError, TypeError, ValueError) as exc:
            raise RestoreVerificationError("citation identity is invalid") from exc
        if document_id not in document_ids or chunk.document_id != document_id:
            raise RestoreVerificationError("citation document is invalid")
        expected = {
            "page_number": chunk.page_number,
            "char_start": chunk.char_start,
            "char_end": chunk.char_end,
        }
        if any(citation.get(key) != value for key, value in expected.items()):
            raise RestoreVerificationError("citation provenance is invalid")
