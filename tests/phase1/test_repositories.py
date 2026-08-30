import uuid

from sqlalchemy import delete

from apps.api.app.db.enums import (
    AnswerMode,
    ChatRole,
    DocumentType,
    EmbeddingStatus,
    RetrievalStatus,
)
from apps.api.app.db.models import ChatMessage, ChatSession, Chunk, Note
from apps.api.app.services import DocumentRegistrationService
from apps.api.app.storage import StoredFile


def create_document(uow_factory, project_id: uuid.UUID, key: str):
    return (
        DocumentRegistrationService(uow_factory)
        .register(
            project_id=project_id,
            original_filename="source.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
            stored_file=StoredFile(key, key[0] * 64, 10),
        )
        .document
    )


def test_document_and_chunk_repositories_are_scoped(
    uow_factory, project_factory
) -> None:
    first_project = project_factory()
    second_project = project_factory()
    document = create_document(uow_factory, first_project, "a" * 32)
    create_document(uow_factory, second_project, "b" * 32)
    with uow_factory() as uow:
        uow.chunks.add(
            Chunk(
                document_id=document.id,
                chunk_index=0,
                text="content",
                char_start=0,
                char_end=7,
                token_count=1,
                chunking_version="legacy",
                source_checksum=document.checksum,
                embedding_status=EmbeddingStatus.PENDING,
                index_version="v1",
            )
        )
        uow.commit()
    with uow_factory() as uow:
        assert [item.id for item in uow.documents.list_for_project(first_project)] == [
            document.id
        ]
        assert uow.documents.get_for_project(second_project, document.id) is None
        chunks = uow.chunks.list_for_document(document.id, "v1")
        assert len(chunks) == 1
        assert chunks[0].text == "content"


def test_chat_message_and_note_repositories(uow_factory, project_factory) -> None:
    project_id = project_factory()
    with uow_factory() as uow:
        session = uow.chat_sessions.add(
            ChatSession(project_id=project_id, title="Question")
        )
        uow.flush()
        user_message = uow.chat_messages.add(
            ChatMessage(
                session_id=session.id, role=ChatRole.USER, content="What is MindFlow?"
            )
        )
        assistant_message = uow.chat_messages.add(
            ChatMessage(
                session_id=session.id,
                role=ChatRole.ASSISTANT,
                content="A local knowledge assistant.",
                answer_mode=AnswerMode.KNOWLEDGE_BASE,
                retrieval_status=RetrievalStatus.SUFFICIENT,
                citations_json=[],
            )
        )
        uow.flush()
        note = uow.notes.add(
            Note(
                project_id=project_id,
                source_message_id=assistant_message.id,
                question=user_message.content,
                answer=assistant_message.content,
                citations_json=[],
            )
        )
        uow.commit()
        note_id = note.id
        assistant_id = assistant_message.id
        session_id = session.id

    with uow_factory() as uow:
        assert len(uow.chat_messages.list_for_session(session_id)) == 2
        assert uow.notes.get_for_project(project_id, note_id) is not None
        uow.session.execute(delete(ChatMessage).where(ChatMessage.id == assistant_id))
        uow.commit()

    with uow_factory() as uow:
        saved_note = uow.notes.get_for_project(project_id, note_id)
        assert saved_note is not None
        assert saved_note.source_message_id is None


def test_session_and_note_project_scope(uow_factory, project_factory) -> None:
    owner = project_factory()
    stranger = project_factory()
    with uow_factory() as uow:
        session = uow.chat_sessions.add(ChatSession(project_id=owner, title="Owned"))
        note = uow.notes.add(
            Note(project_id=owner, question="q", answer="a", citations_json=[])
        )
        uow.commit()
        session_id = session.id
        note_id = note.id
    with uow_factory() as uow:
        assert uow.chat_sessions.get_for_project(stranger, session_id) is None
        assert uow.notes.get_for_project(stranger, note_id) is None
