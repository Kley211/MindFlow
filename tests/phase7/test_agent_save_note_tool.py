import uuid
from types import SimpleNamespace

import pytest

from apps.api.app.agent import SaveNoteTool
from apps.api.app.agent.executor import AgentToolError
from apps.api.app.chat.service import NoteResult


class StubChat:
    def __init__(self) -> None:
        self.args = None

    def save_note(self, project_id, message_id):
        self.args = (project_id, message_id)
        return NoteResult(
            SimpleNamespace(
                id=uuid.UUID("30000000-0000-0000-0000-000000000003"),
                project_id=project_id,
                source_message_id=message_id,
                question="问题",
                answer="已验证答案",
                citations_json=[{"source_token": "S1"}],
            ),
            True,
        )


def test_save_note_requires_confirmation_and_persists_verified_answer() -> None:
    chat = StubChat()
    project_id = uuid.uuid4()
    message_id = uuid.uuid4()
    output = SaveNoteTool(chat)(
        {
            "confirm": True,
            "project_id": str(project_id),
            "answer": {
                "message_id": str(message_id),
                "retrieval_status": "sufficient",
            },
        }
    )

    assert chat.args == (project_id, message_id)
    assert output["created"] is True
    assert output["note_id"] == "30000000-0000-0000-0000-000000000003"


def test_save_note_fails_closed_without_confirmation_or_verified_answer() -> None:
    tool = SaveNoteTool(StubChat())
    base = {
        "project_id": str(uuid.uuid4()),
        "answer": {"message_id": str(uuid.uuid4()), "retrieval_status": "sufficient"},
    }
    with pytest.raises(AgentToolError, match="confirmation"):
        tool(base)
    with pytest.raises(AgentToolError, match="sufficient evidence"):
        tool(
            {
                **base,
                "confirm": True,
                "answer": {
                    "message_id": str(uuid.uuid4()),
                    "retrieval_status": "insufficient",
                },
            }
        )
