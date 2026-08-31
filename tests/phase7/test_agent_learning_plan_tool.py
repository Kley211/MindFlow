import pytest

from apps.api.app.agent import BuildLearningPlanTool
from apps.api.app.agent.executor import AgentToolError


def retrieval() -> dict[str, object]:
    return {
        "evidence": [
            {"document_filename": "guide.pdf", "page_number": 2},
            {"document_filename": "guide.pdf", "page_number": 3},
        ]
    }


def test_learning_plan_is_evidence_linked_and_has_practice_checkpoint() -> None:
    result = BuildLearningPlanTool()(
        {
            "goal": "掌握向量归属",
            "retrieve": retrieval(),
            "draft": {"citations": [{"source_token": "S1"}]},
        }
    )

    assert result["status"] == "draft"
    assert result["goal"] == "掌握向量归属"
    assert result["units"][0]["source_tokens"] == ["S1", "S2"]
    assert "练习题" in result["units"][1]["action"]
    assert result["sources"][1] == {
        "source_token": "S2",
        "document_filename": "guide.pdf",
        "page_number": 3,
    }


def test_learning_plan_uses_review_checkpoint_without_practice() -> None:
    result = BuildLearningPlanTool()({"retrieve": retrieval()})

    assert "复述" in result["units"][1]["action"]


@pytest.mark.parametrize(
    "payload",
    [{}, {"retrieve": {"evidence": []}}, {"retrieve": {"evidence": "bad"}}],
)
def test_learning_plan_requires_evidence(payload: dict[str, object]) -> None:
    with pytest.raises(AgentToolError, match="evidence"):
        BuildLearningPlanTool()(payload)
