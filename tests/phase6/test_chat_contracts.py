import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from apps.api.app.chat.errors import ChatError, ChatErrorCode
from apps.api.app.chat.schemas import MessageResponse, NoteCreateRequest, NoteResponse


def test_message_response_preserves_verified_citation_snapshot() -> None:
    message = SimpleNamespace(
        id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        role=SimpleNamespace(value="assistant"),
        content="Grounded answer",
        answer_mode=SimpleNamespace(value="knowledge_base"),
        retrieval_status=SimpleNamespace(value="sufficient"),
        citations_json=[{"source_token": "S1", "page_number": 4}],
        embedding_model="embed",
        llm_model="llm",
        prompt_version="p1",
        prompt_tokens=10,
        completion_tokens=5,
        estimated_cost=1.25,
        created_at=datetime.now(UTC),
    )
    result = MessageResponse.from_entity(message)
    assert result.citations == [{"source_token": "S1", "page_number": 4}]
    assert result.estimated_cost == 1.25


def test_note_create_requires_source_message_id() -> None:
    message_id = uuid.uuid4()
    assert (
        NoteCreateRequest(source_message_id=message_id).source_message_id == message_id
    )
    with pytest.raises(ValueError):
        NoteCreateRequest(source_message_id="invalid")


def test_chat_error_has_stable_code() -> None:
    error = ChatError(ChatErrorCode.MESSAGE_NOT_ASSISTANT, "not assistant")
    assert error.code.value == "MESSAGE_NOT_ASSISTANT"


def test_note_response_keeps_snapshot_after_source_message_is_null() -> None:
    note = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        source_message_id=None,
        question="q",
        answer="a",
        citations_json=[{"source_token": "S1", "document_filename": "gone.pdf"}],
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    result = NoteResponse.from_entity(note)
    assert result.source_message_id is None
    assert result.citations[0]["document_filename"] == "gone.pdf"
