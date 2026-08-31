import re

from .models import AgentPlan, AgentStep


class AgentPlanner:
    """Create a deterministic, bounded plan before any model/tool execution."""

    _PRACTICE_TERMS = re.compile(r"练习|题目|测验|quiz|practice", re.IGNORECASE)
    _SUMMARY_TERMS = re.compile(r"总结|摘要|概括|梳理|summary", re.IGNORECASE)

    def __init__(self, max_steps: int = 3) -> None:
        if max_steps < 1 or max_steps > 5:
            raise ValueError("max_steps must be between 1 and 5")
        self.max_steps = max_steps

    def plan(self, goal: str) -> AgentPlan:
        normalized = " ".join(goal.split())
        if not normalized:
            raise ValueError("goal must not be empty")
        if len(normalized) > 10000:
            raise ValueError("goal must not exceed 10000 characters")

        steps: tuple[AgentStep, ...]
        if self._PRACTICE_TERMS.search(normalized):
            intent = "practice"
            steps = (
                AgentStep(
                    "retrieve",
                    "retrieve_knowledge",
                    "Find relevant project evidence",
                    True,
                ),
                AgentStep(
                    "draft",
                    "draft_practice",
                    "Draft exercises from verified evidence",
                    True,
                    ("retrieve",),
                ),
                AgentStep(
                    "check",
                    "check_grounding",
                    "Check that exercises are grounded",
                    True,
                    ("draft",),
                ),
            )
        elif self._SUMMARY_TERMS.search(normalized):
            intent = "summary"
            steps = (
                AgentStep(
                    "retrieve",
                    "retrieve_knowledge",
                    "Find relevant project evidence",
                    True,
                ),
                AgentStep(
                    "summarize",
                    "summarize_knowledge",
                    "Summarize the verified evidence",
                    True,
                    ("retrieve",),
                ),
            )
        else:
            intent = "question"
            steps = (
                AgentStep(
                    "retrieve",
                    "retrieve_knowledge",
                    "Find relevant project evidence",
                    True,
                ),
                AgentStep(
                    "answer",
                    "answer_question",
                    "Answer using verified evidence or refuse",
                    True,
                    ("retrieve",),
                ),
            )
        return AgentPlan(normalized, intent, steps[: self.max_steps], self.max_steps)
