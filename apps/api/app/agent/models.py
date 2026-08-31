from dataclasses import dataclass, field
from typing import Any, Literal

AgentStepStatus = Literal["pending", "running", "succeeded", "failed", "skipped"]
AgentTraceStatus = Literal["planned", "completed", "failed"]


@dataclass(frozen=True)
class AgentStep:
    id: str
    tool: str
    purpose: str
    requires_evidence: bool = False
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class AgentPlan:
    goal: str
    intent: str
    steps: tuple[AgentStep, ...]
    max_steps: int = 3
    requires_user_confirmation: bool = False


@dataclass(frozen=True)
class AgentStepResult:
    step_id: str
    status: AgentStepStatus
    output: Any = None
    error: str | None = None


@dataclass(frozen=True)
class AgentTrace:
    plan: AgentPlan
    status: AgentTraceStatus
    results: tuple[AgentStepResult, ...] = field(default_factory=tuple)
