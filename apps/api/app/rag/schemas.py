import uuid
from typing import Literal

from pydantic import BaseModel, Field

from .models import QueryResult


class QueryRequestSchema(BaseModel):
    question: str = Field(min_length=1, max_length=10000)
    answer_mode: Literal["knowledge_base", "general_knowledge"] = "knowledge_base"
    session_id: uuid.UUID | None = None
    top_k: int | None = Field(default=None, ge=1, le=100)
    context_token_budget: int | None = Field(default=None, ge=128, le=32000)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)


class CitationResponse(BaseModel):
    source_token: str
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    document_filename: str
    page_number: int | None
    char_start: int
    char_end: int


class QueryResponse(BaseModel):
    message_id: uuid.UUID | None
    session_id: uuid.UUID | None
    content: str
    answer_mode: str
    retrieval_status: str
    citations: list[CitationResponse]
    telemetry: dict[str, object]
    refusal_reason: str | None = None

    @classmethod
    def from_result(cls, result: QueryResult) -> "QueryResponse":
        return cls(
            message_id=result.message_id,
            session_id=result.session_id,
            content=result.content,
            answer_mode=result.answer_mode,
            retrieval_status=result.retrieval_status,
            citations=[
                CitationResponse(**citation.__dict__) for citation in result.citations
            ],
            telemetry={
                "retrieval_count": result.telemetry.retrieval_count,
                "valid_evidence_count": result.telemetry.valid_evidence_count,
                "retrieved_documents": list(result.telemetry.retrieved_documents),
                "embedding_model": result.telemetry.embedding_model,
                "llm_model": result.telemetry.llm_model,
                "prompt_version": result.telemetry.prompt_version,
                "prompt_tokens": result.telemetry.prompt_tokens,
                "completion_tokens": result.telemetry.completion_tokens,
                "estimated_cost": result.telemetry.estimated_cost,
                "stage_latency_ms": result.telemetry.stage_latency_ms,
            },
            refusal_reason=result.refusal_reason,
        )
