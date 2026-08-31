import uuid

import pytest

from apps.api.app.agent import KnowledgeRetrievalTool
from apps.api.app.agent.executor import AgentToolError
from apps.api.app.rag.models import RetrievedChunk


class StubRetriever:
    embedding_model = "test-embedding"

    def __init__(self) -> None:
        self.calls: list[tuple[uuid.UUID, str, int, tuple[uuid.UUID, ...]]] = []

    def retrieve(self, project_id, question, top_k, document_ids=()):
        self.calls.append((project_id, question, top_k, document_ids))
        return (
            RetrievedChunk(
                uuid.UUID("10000000-0000-0000-0000-000000000001"),
                uuid.UUID("20000000-0000-0000-0000-000000000002"),
                "guide.pdf",
                4,
                12,
                32,
                "verified evidence",
                "a" * 64,
                "phase4-index-v1",
                0.91,
            ),
        )


def test_retrieval_tool_forwards_scope_and_serializes_evidence() -> None:
    retriever = StubRetriever()
    tool = KnowledgeRetrievalTool(retriever)
    project_id = uuid.uuid4()
    document_id = uuid.uuid4()

    result = tool(
        {
            "goal": "  查找向量归属  ",
            "project_id": str(project_id),
            "top_k": 5,
            "document_ids": [str(document_id)],
        }
    )

    assert retriever.calls == [(project_id, "查找向量归属", 5, (document_id,))]
    assert result["count"] == 1
    assert result["evidence"][0]["chunk_id"] == "10000000-0000-0000-0000-000000000001"
    assert result["evidence"][0]["source_checksum"] == "a" * 64


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"goal": "question"}, "project_id"),
        ({"goal": "question", "project_id": "invalid"}, "project_id"),
        ({"goal": "question", "project_id": str(uuid.uuid4()), "top_k": 0}, "top_k"),
        (
            {
                "goal": "question",
                "project_id": str(uuid.uuid4()),
                "document_ids": "bad",
            },
            "document_ids",
        ),
    ],
)
def test_retrieval_tool_rejects_invalid_input(
    payload: dict[str, object], message: str
) -> None:
    with pytest.raises(AgentToolError, match=message):
        KnowledgeRetrievalTool(StubRetriever())(payload)
