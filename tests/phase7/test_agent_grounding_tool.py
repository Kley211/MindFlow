import uuid

import pytest

from apps.api.app.agent import GroundingCheckTool
from apps.api.app.agent.executor import AgentToolError


def evidence() -> dict[str, object]:
    return {
        "evidence": [
            {
                "document_id": "10000000-0000-0000-0000-000000000001",
                "chunk_id": "20000000-0000-0000-0000-000000000002",
                "page_number": 4,
                "char_start": 12,
                "char_end": 32,
            }
        ]
    }


def citation() -> dict[str, object]:
    return {
        "source_token": "S1",
        "document_id": "10000000-0000-0000-0000-000000000001",
        "chunk_id": "20000000-0000-0000-0000-000000000002",
        "page_number": 4,
        "char_start": 12,
        "char_end": 32,
    }


def test_grounding_check_accepts_matching_citation() -> None:
    result = GroundingCheckTool()(
        {"retrieve": evidence(), "answer": {"citations": [citation()]}}
    )

    assert result == {
        "grounded": True,
        "checked_citations": 1,
        "citation_count": 1,
        "issues": [],
    }


@pytest.mark.parametrize(
    "bad_citation",
    [
        {**citation(), "source_token": "S9"},
        {**citation(), "char_end": 99},
        {**citation(), "chunk_id": str(uuid.uuid4())},
    ],
)
def test_grounding_check_rejects_unverifiable_citation(
    bad_citation: dict[str, object],
) -> None:
    result = GroundingCheckTool()(
        {"retrieve": evidence(), "draft": {"citations": [bad_citation]}}
    )

    assert result["grounded"] is False
    assert result["checked_citations"] == 0
    assert result["issues"]


def test_grounding_check_requires_prior_outputs() -> None:
    with pytest.raises(AgentToolError, match="retrieval and answer"):
        GroundingCheckTool()({"retrieve": evidence()})
