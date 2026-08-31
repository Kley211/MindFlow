import uuid

import pytest

from apps.api.app.agent import SummarizeKnowledgeTool
from apps.api.app.agent.executor import AgentToolError
from apps.api.app.rag.models import QueryResult


class StubRag:
    def __init__(self) -> None:
        self.request = None

    def process(self, request):
        self.request = request
        return QueryResult("资料总结", "knowledge_base", "sufficient")


def test_summary_requires_retrieval_and_delegates_with_summary_instruction() -> None:
    rag = StubRag()
    project_id = uuid.uuid4()
    tool = SummarizeKnowledgeTool(rag)

    output = tool(
        {
            "goal": "向量归属",
            "project_id": str(project_id),
            "retrieve": {"count": 1, "evidence": [{"text": "evidence"}]},
        }
    )

    assert rag.request.project_id == project_id
    assert rag.request.question == "总结以下项目资料相关问题：向量归属"
    assert output["content"] == "资料总结"


def test_summary_fails_closed_when_retrieval_is_empty() -> None:
    with pytest.raises(AgentToolError, match="non-empty retrieved evidence"):
        SummarizeKnowledgeTool(StubRag())(
            {"goal": "总结", "project_id": str(uuid.uuid4()), "retrieve": {"count": 0}}
        )


def test_summary_fails_closed_when_retrieval_result_is_missing() -> None:
    with pytest.raises(AgentToolError, match="requires"):
        SummarizeKnowledgeTool(StubRag())(
            {"goal": "总结", "project_id": str(uuid.uuid4())}
        )
