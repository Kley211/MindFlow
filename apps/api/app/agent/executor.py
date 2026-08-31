from collections.abc import Callable, Mapping
from typing import Any

from .models import AgentPlan, AgentStepResult, AgentTrace


class AgentToolError(RuntimeError):
    pass


class AgentExecutor:
    """Execute only tools declared by a plan, preserving a replayable trace."""

    def __init__(self, tools: Mapping[str, Callable[[dict[str, Any]], Any]]) -> None:
        self.tools = dict(tools)

    def execute(
        self, plan: AgentPlan, context: dict[str, Any] | None = None
    ) -> AgentTrace:
        values = dict(context or {})
        results: list[AgentStepResult] = []
        completed: set[str] = set()
        for step in plan.steps:
            missing = [
                dependency
                for dependency in step.depends_on
                if dependency not in completed
            ]
            if missing:
                results.append(
                    AgentStepResult(
                        step.id,
                        "skipped",
                        error=f"missing dependencies: {', '.join(missing)}",
                    )
                )
                return AgentTrace(plan, "failed", tuple(results))
            tool = self.tools.get(step.tool)
            if tool is None:
                results.append(
                    AgentStepResult(
                        step.id, "failed", error=f"tool is not enabled: {step.tool}"
                    )
                )
                return AgentTrace(plan, "failed", tuple(results))
            try:
                output = tool(
                    {
                        "goal": plan.goal,
                        "intent": plan.intent,
                        "step": step.id,
                        **values,
                    }
                )
            except (
                AgentToolError,
                KeyError,
                TypeError,
                ValueError,
                RuntimeError,
            ) as error:
                results.append(AgentStepResult(step.id, "failed", error=str(error)))
                return AgentTrace(plan, "failed", tuple(results))
            results.append(AgentStepResult(step.id, "succeeded", output=output))
            values[step.id] = output
            completed.add(step.id)
        return AgentTrace(plan, "completed", tuple(results))
