import uuid

import pytest

from apps.api.app.agent import DraftPracticeTool
from apps.api.app.agent.executor import AgentToolError
from apps.api.app.rag.models import Citation, QueryResult


class StubRag:
    def __init__(self, result: QueryResult) -> None:
        self.result = result
        self.question = None

    def process(self, request):
        self.question = request.question
        return self.result


def retrieval() -> dict[str, object]:
    return {"count": 1, "evidence": [{"text": "verified evidence"}]}


def cited_result() -> QueryResult:
    return QueryResult(
        "1. 题目 [S1]\n2. 题目 [S1]\n3. 题目 [S1]",
        "knowledge_base",
        "sufficient",
        (
            Citation(
                "S1",
                uuid.uuid4(),
                uuid.uuid4(),
                "guide.pdf",
                2,
                0,
                20,
            ),
        ),
    )


def test_practice_tool_requires_retrieval_and_returns_citations() -> None:
    rag = StubRag(cited_result())
    project_id = uuid.uuid4()
    output = DraftPracticeTool(rag)(
        {"goal": "向量归属", "project_id": str(project_id), "retrieve": retrieval()}
    )

    assert rag.question.startswith(
        "总结以下项目资料相关问题：基于项目资料生成三道练习题"
    )
    assert output["content"].startswith("1.")
    assert len(output["citations"]) == 1


def test_practice_tool_rejects_uncited_or_insufficient_model_result() -> None:
    with pytest.raises(AgentToolError, match="cited evidence"):
        DraftPracticeTool(StubRag(QueryResult("题目", "knowledge_base", "sufficient")))(
            {"goal": "练习", "project_id": str(uuid.uuid4()), "retrieve": retrieval()}
        )
    with pytest.raises(AgentToolError, match="sufficient evidence"):
        DraftPracticeTool(
            StubRag(QueryResult("拒答", "knowledge_base", "insufficient"))
        )({"goal": "练习", "project_id": str(uuid.uuid4()), "retrieve": retrieval()})
