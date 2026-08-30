import uuid

from apps.api.app.rag.citation import CitationBuilder
from apps.api.app.rag.context import ContextBuilder
from apps.api.app.rag.errors import RagError
from apps.api.app.rag.evidence import EvidencePolicy
from apps.api.app.rag.models import LLMResponse, RetrievedChunk


class Counter:
    def count(self, text: str) -> int:
        return len(text.split())


def chunk(page: int, score: float = 0.8) -> RetrievedChunk:
    identifier = uuid.uuid4()
    return RetrievedChunk(
        identifier,
        uuid.uuid4(),
        "doc.pdf",
        page,
        0,
        10,
        "one two three",
        "a" * 64,
        "v1",
        score,
    )


def test_evidence_policy_filters_low_score_and_limits_page() -> None:
    policy = EvidencePolicy(min_chunks=1, min_score=0.5, max_chunks_per_page=1)
    decision = policy.evaluate((chunk(1, 0.9), chunk(1, 0.8), chunk(2, 0.2)))
    assert decision.sufficient
    assert len(decision.evidence) == 1


def test_context_builder_assigns_source_tokens_and_budget() -> None:
    context = ContextBuilder(Counter()).build((chunk(1), chunk(2)), 3)
    assert context.token_count == 3
    assert set(context.source_map) == {"S1"}


def test_citation_builder_rejects_unknown_token() -> None:
    response = LLMResponse("answer", ("S9",), "test")
    try:
        CitationBuilder().build(response, {})
    except RagError as error:
        assert error.code.value == "CITATION_INVALID"
    else:
        raise AssertionError("expected citation validation failure")
