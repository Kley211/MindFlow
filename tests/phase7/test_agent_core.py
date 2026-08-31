import pytest

from apps.api.app.agent import AgentExecutor, AgentPlanner


def test_planner_creates_bounded_evidence_first_question_plan() -> None:
    plan = AgentPlanner().plan("这个项目如何处理向量归属？")

    assert plan.intent == "question"
    assert [step.tool for step in plan.steps] == [
        "retrieve_knowledge",
        "answer_question",
    ]
    assert plan.steps[1].depends_on == ("retrieve",)
    assert all(step.requires_evidence for step in plan.steps)


def test_planner_selects_practice_plan_and_normalizes_goal() -> None:
    plan = AgentPlanner(max_steps=3).plan("  总结这份资料并生成练习题  ")

    assert plan.goal == "总结这份资料并生成练习题"
    assert plan.intent == "practice"
    assert len(plan.steps) == 3


def test_executor_returns_replayable_success_trace() -> None:
    calls: list[str] = []
    executor = AgentExecutor(
        {
            "retrieve_knowledge": lambda payload: (
                calls.append(payload["step"]) or ["S1"]
            ),
            "answer_question": lambda payload: {
                "answer": "grounded",
                "sources": payload["retrieve"],
            },
        }
    )
    trace = executor.execute(AgentPlanner().plan("回答资料中的问题"))

    assert trace.status == "completed"
    assert calls == ["retrieve"]
    assert [result.status for result in trace.results] == ["succeeded", "succeeded"]
    assert trace.results[1].output == {"answer": "grounded", "sources": ["S1"]}


def test_executor_fails_closed_for_missing_tool_or_dependency() -> None:
    plan = AgentPlanner().plan("生成练习题")
    trace = AgentExecutor({"retrieve_knowledge": lambda _payload: []}).execute(plan)

    assert trace.status == "failed"
    assert trace.results[-1].status == "failed"
    assert "not enabled" in (trace.results[-1].error or "")


def test_planner_rejects_empty_or_oversized_goals() -> None:
    planner = AgentPlanner()
    with pytest.raises(ValueError, match="empty"):
        planner.plan("  ")
    with pytest.raises(ValueError, match="10000"):
        planner.plan("x" * 10001)
