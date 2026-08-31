from apps.api.app.agent.models import AgentPlan, AgentStep, AgentStepResult, AgentTrace
from apps.api.app.agent.router import _serialize_trace


def test_agent_trace_serialization_is_stable_for_api_clients() -> None:
    trace = AgentTrace(
        AgentPlan(
            "总结资料",
            "summary",
            (AgentStep("retrieve", "retrieve_knowledge", "Find evidence", True),),
        ),
        "completed",
        (AgentStepResult("retrieve", "succeeded", {"count": 1}),),
    )

    response = _serialize_trace(trace)

    assert response.status == "completed"
    assert response.plan.steps[0].tool == "retrieve_knowledge"
    assert response.results[0].output == {"count": 1}
