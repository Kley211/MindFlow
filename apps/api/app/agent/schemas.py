import uuid
from typing import Any

from pydantic import BaseModel, Field


class AgentRunRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=10000)
    session_id: uuid.UUID | None = None
    top_k: int = Field(default=8, ge=1, le=100)
    context_token_budget: int = Field(default=3000, ge=128, le=32000)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    confirm: bool = False


class AgentStepResponse(BaseModel):
    id: str
    tool: str
    purpose: str
    requires_evidence: bool
    depends_on: list[str]


class AgentPlanResponse(BaseModel):
    goal: str
    intent: str
    max_steps: int
    requires_user_confirmation: bool
    steps: list[AgentStepResponse]


class AgentStepResultResponse(BaseModel):
    step_id: str
    status: str
    output: Any = None
    error: str | None = None


class AgentRunResponse(BaseModel):
    status: str
    plan: AgentPlanResponse
    results: list[AgentStepResultResponse]
