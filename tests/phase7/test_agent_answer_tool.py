import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.api.app.agent import AnswerQuestionTool
from apps.api.app.agent.executor import AgentToolError
from apps.api.app.rag.models import Citation, QueryResult, QueryTelemetry


class StubRag:
    def __init__(self, result=None, error=None) -> None:
        self.result = result
        self.error = error
        self.request = None

    def process(self, request):
        self.request = request
        if self.error:
            raise self.error
        return self.result


def result(project_id: uuid.UUID) -> QueryResult:
    return QueryResult(
        "答案",
        "knowledge_base",
        "sufficient",
        (
            Citation(
                "S1",
                uuid.UUID("10000000-0000-0000-0000-000000000001"),
                uuid.UUID("20000000-0000-0000-0000-000000000002"),
                "guide.pdf",
                4,
                12,
                32,
            ),
        ),
        QueryTelemetry(
            retrieval_count=2,
            valid_evidence_count=1,
            llm_model="test-model",
            estimated_cost=Decimal("0.12"),
        ),
        session_id=project_id,
        message_id=uuid.UUID("30000000-0000-0000-0000-000000000003"),
    )


def test_answer_tool_delegates_to_rag_and_serializes_citations() -> None:
    project_id = uuid.uuid4()
    session_id = uuid.uuid4()
    rag = StubRag(result(project_id))

    output = AnswerQuestionTool(rag)(
        {
            "goal": "  解释向量归属  ",
            "project_id": str(project_id),
            "session_id": str(session_id),
            "top_k": 5,
        }
    )

    assert rag.request.project_id == project_id
    assert rag.request.session_id == session_id
    assert rag.request.question == "解释向量归属"
    assert output["content"] == "答案"
    assert output["citations"][0]["source_token"] == "S1"
    assert output["telemetry"]["estimated_cost"] == "0.12"


def test_answer_tool_preserves_rag_failures_at_tool_boundary() -> None:
    from apps.api.app.rag.errors import RagError, RagErrorCode

    rag = StubRag(error=RagError(RagErrorCode.PROJECT_NOT_FOUND, "project unavailable"))
    with pytest.raises(AgentToolError, match="RAG PROJECT_NOT_FOUND"):
        AnswerQuestionTool(rag)({"goal": "问题", "project_id": str(uuid.uuid4())})


def test_answer_tool_rejects_invalid_session() -> None:
    with pytest.raises(AgentToolError, match="session_id"):
        AnswerQuestionTool(StubRag(result=SimpleNamespace()))(
            {"goal": "问题", "project_id": str(uuid.uuid4()), "session_id": "bad"}
        )
