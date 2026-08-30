import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)


class NoteCreateRequest(BaseModel):
    source_message_id: uuid.UUID


class NoteUpdateRequest(BaseModel):
    addition: str = Field(default="", max_length=4000)


class SessionResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, entity) -> "SessionResponse":
        return cls.model_validate(entity, from_attributes=True)


class SessionListResponse(BaseModel):
    items: list[SessionResponse]
    total: int


class MessageResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    answer_mode: str | None
    retrieval_status: str | None
    citations: list[dict[str, Any]]
    embedding_model: str | None
    llm_model: str | None
    prompt_version: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    estimated_cost: float | None
    created_at: datetime

    @classmethod
    def from_entity(cls, entity) -> "MessageResponse":
        cost = (
            float(entity.estimated_cost) if entity.estimated_cost is not None else None
        )
        return cls(
            id=entity.id,
            session_id=entity.session_id,
            role=entity.role.value,
            content=entity.content,
            answer_mode=entity.answer_mode.value if entity.answer_mode else None,
            retrieval_status=entity.retrieval_status.value
            if entity.retrieval_status
            else None,
            citations=list(entity.citations_json),
            embedding_model=entity.embedding_model,
            llm_model=entity.llm_model,
            prompt_version=entity.prompt_version,
            prompt_tokens=entity.prompt_tokens,
            completion_tokens=entity.completion_tokens,
            estimated_cost=cost,
            created_at=entity.created_at,
        )


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    total: int


class NoteResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    source_message_id: uuid.UUID | None
    question: str
    answer: str
    addition: str | None
    answer_mode: str
    citations: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, entity) -> "NoteResponse":
        return cls(
            id=entity.id,
            project_id=entity.project_id,
            source_message_id=entity.source_message_id,
            question=entity.question,
            answer=entity.answer,
            addition=getattr(entity, "addition", None),
            answer_mode=getattr(
                getattr(entity, "answer_mode", "knowledge_base"),
                "value",
                getattr(entity, "answer_mode", "knowledge_base"),
            ),
            citations=list(entity.citations_json),
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )


class NoteListResponse(BaseModel):
    items: list[NoteResponse]
    total: int
