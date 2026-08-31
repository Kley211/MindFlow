import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from ..auth.dependencies import get_current_user
from ..ops.dependencies import QueryRateLimit
from .executor import AgentExecutor
from .models import AgentPlan, AgentTrace
from .planner import AgentPlanner
from .schemas import (
    AgentPlanResponse,
    AgentRunRequest,
    AgentRunResponse,
    AgentStepResponse,
    AgentStepResultResponse,
)
from .tools import build_agent_tools

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/agent",
    dependencies=[Depends(get_current_user), QueryRateLimit],
)


def _serialize_plan(plan: AgentPlan) -> AgentPlanResponse:
    return AgentPlanResponse(
        goal=plan.goal,
        intent=plan.intent,
        max_steps=plan.max_steps,
        requires_user_confirmation=plan.requires_user_confirmation,
        steps=[
            AgentStepResponse(
                id=step.id,
                tool=step.tool,
                purpose=step.purpose,
                requires_evidence=step.requires_evidence,
                depends_on=list(step.depends_on),
            )
            for step in plan.steps
        ],
    )


def _serialize_trace(trace: AgentTrace) -> AgentRunResponse:
    return AgentRunResponse(
        status=trace.status,
        plan=_serialize_plan(trace.plan),
        results=[
            AgentStepResultResponse(
                step_id=result.step_id,
                status=result.status,
                output=result.output,
                error=result.error,
            )
            for result in trace.results
        ],
    )


@router.post("/run", response_model=AgentRunResponse)
async def run_agent(
    project_id: uuid.UUID, payload: AgentRunRequest, request: Request
) -> AgentRunResponse:
    services = request.app.state.rag_services
    try:
        plan = AgentPlanner().plan(payload.goal)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    executor = AgentExecutor(
        build_agent_tools(
            services.rag.retriever,
            services.rag,
            request.app.state.chat_service,
        )
    )
    trace = await run_in_threadpool(
        executor.execute,
        plan,
        {
            "project_id": str(project_id),
            "session_id": str(payload.session_id) if payload.session_id else None,
            "top_k": payload.top_k,
            "context_token_budget": payload.context_token_budget,
            "document_ids": [str(item) for item in payload.document_ids],
            "confirm": payload.confirm,
        },
    )
    return _serialize_trace(trace)
