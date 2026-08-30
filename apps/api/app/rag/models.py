import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

AnswerModeValue = Literal["knowledge_base", "general_knowledge"]


@dataclass(frozen=True)
class QueryRequest:
    project_id: uuid.UUID
    question: str
    answer_mode: AnswerModeValue = "knowledge_base"
    session_id: uuid.UUID | None = None
    top_k: int = 8
    context_token_budget: int = 3000
    document_ids: tuple[uuid.UUID, ...] = ()


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_filename: str
    page_number: int | None
    char_start: int
    char_end: int
    text: str
    source_checksum: str
    index_version: str
    score: float


@dataclass(frozen=True)
class Context:
    text: str
    source_map: dict[str, RetrievedChunk]
    token_count: int


@dataclass(frozen=True)
class Citation:
    source_token: str
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    document_filename: str
    page_number: int | None
    char_start: int
    char_end: int


@dataclass(frozen=True)
class LLMResponse:
    content: str
    source_tokens: tuple[str, ...] = ()
    model: str = ""
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass(frozen=True)
class QueryTelemetry:
    retrieval_count: int = 0
    valid_evidence_count: int = 0
    retrieved_documents: tuple[str, ...] = ()
    refusal_reason: str | None = None
    embedding_model: str | None = None
    llm_model: str | None = None
    prompt_version: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    estimated_cost: Decimal | None = None
    stage_latency_ms: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class QueryResult:
    content: str
    answer_mode: AnswerModeValue
    retrieval_status: str
    citations: tuple[Citation, ...] = ()
    telemetry: QueryTelemetry = field(default_factory=QueryTelemetry)
    session_id: uuid.UUID | None = None
    message_id: uuid.UUID | None = None
    refusal_reason: str | None = None
