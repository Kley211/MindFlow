import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.api.app.config import Settings
from apps.api.app.db.enums import (
    AnswerMode,
    ChatRole,
    DocumentProcessingStatus,
    DocumentType,
    EmbeddingStatus,
    RetrievalStatus,
)
from apps.api.app.db.models import (
    ChatMessage,
    ChatSession,
    Chunk,
    Document,
    Note,
    Project,
    User,
)
from apps.api.app.documents.extraction_artifacts import write_artifact
from apps.api.app.documents.extraction_models import (
    ExtractionArtifact,
    ExtractionSummary,
    ExtractionUnit,
)
from apps.api.app.indexing.models import VectorRecord
from apps.api.app.indexing.vector_store import ChromaVectorStore
from apps.api.app.storage import SecureFileStorage


def main() -> None:
    settings = Settings()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    storage = SecureFileStorage(settings.storage_root)
    source_bytes = b"MindFlow isolated restore verifies citation provenance."
    checksum = hashlib.sha256(source_bytes).hexdigest()
    stored = storage.write([source_bytes])
    owner_id = uuid.uuid4()
    project_id = uuid.uuid4()
    document_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    vector_id = str(uuid.uuid4())
    artifact = ExtractionArtifact(
        document_id,
        checksum,
        [ExtractionUnit(0, 1, source_bytes.decode(), 0, len(source_bytes), "native")],
        ExtractionSummary(1, 1, 0, [], len(source_bytes)),
    )
    extraction = write_artifact(storage, artifact)
    citation = {
        "source_token": "S1",
        "document_id": str(document_id),
        "chunk_id": str(chunk_id),
        "document_filename": "restore.txt",
        "page_number": 1,
        "char_start": 0,
        "char_end": len(source_bytes),
    }
    with session_factory.begin() as session:
        user = User(
            id=owner_id,
            email="restore-user@example.com",
            password_hash="restore-test-only",
        )
        session.add(user)
        session.flush()
        project = Project(id=project_id, owner_id=owner_id, name="Restore project")
        document = Document(
            id=document_id,
            owner_id=owner_id,
            project=project,
            original_filename="restore.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
            file_size_bytes=len(source_bytes),
            page_count=1,
            checksum=checksum,
            file_key=stored.file_key,
            extraction_file_key=extraction.file_key,
            extraction_version=artifact.version,
            extraction_summary_json=artifact.summary.as_dict(),
            extracted_at=datetime.now(UTC),
            index_version=settings.index_version,
            chunking_version="phase4-chunking-v1",
            embedding_model="restore-test-embedding",
            indexed_at=datetime.now(UTC),
            processing_status=DocumentProcessingStatus.COMPLETED,
        )
        chunk = Chunk(
            id=chunk_id,
            document=document,
            page_number=1,
            chunk_index=0,
            text=source_bytes.decode(),
            char_start=0,
            char_end=len(source_bytes),
            token_count=8,
            chunking_version="phase4-chunking-v1",
            source_checksum=checksum,
            embedding_status=EmbeddingStatus.INDEXED,
            vector_id=vector_id,
            embedding_model="restore-test-embedding",
            index_version=settings.index_version,
        )
        chat_session = ChatSession(
            owner_id=owner_id, project=project, title="Restore verification"
        )
        assistant = ChatMessage(
            owner_id=owner_id,
            session=chat_session,
            role=ChatRole.ASSISTANT,
            content="Verified answer",
            answer_mode=AnswerMode.KNOWLEDGE_BASE,
            retrieval_status=RetrievalStatus.SUFFICIENT,
            citations_json=[citation],
        )
        note = Note(
            owner_id=owner_id,
            project=project,
            source_message=assistant,
            question="What is verified?",
            answer="Citation provenance.",
            citations_json=[citation],
        )
        session.add_all([project, document, chunk, chat_session, assistant, note])

    store = ChromaVectorStore(settings.chroma_url, settings.chroma_collection)
    try:
        store.ensure_collection(3)
        store.upsert(
            [
                VectorRecord(
                    vector_id,
                    (1.0, 0.0, 0.0),
                    source_bytes.decode(),
                    {
                        "user_id": str(owner_id),
                        "project_id": str(project_id),
                        "document_id": str(document_id),
                        "chunk_id": str(chunk_id),
                        "chunk_index": 0,
                        "page_number": 1,
                        "index_version": settings.index_version,
                        "chunking_version": "phase4-chunking-v1",
                        "embedding_model": "restore-test-embedding",
                        "source_checksum": checksum,
                    },
                )
            ]
        )
    finally:
        store.close()
        engine.dispose()


if __name__ == "__main__":
    main()
