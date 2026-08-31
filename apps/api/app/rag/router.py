import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from ..auth.dependencies import get_current_user
from ..ops.dependencies import QueryRateLimit
from .dependencies import RagServices, get_rag_services
from .models import QueryRequest
from .schemas import QueryRequestSchema, QueryResponse

router = APIRouter(
    prefix="/api/v1/projects/{project_id}", dependencies=[Depends(get_current_user)]
)
RagServicesDependency = Annotated[RagServices, Depends(get_rag_services)]


@router.post("/query", response_model=QueryResponse, dependencies=[QueryRateLimit])
async def query_project(
    project_id: uuid.UUID,
    payload: QueryRequestSchema,
    request: Request,
    services: RagServicesDependency,
) -> QueryResponse:
    result = await run_in_threadpool(
        services.rag.process,
        QueryRequest(
            project_id,
            payload.question,
            payload.answer_mode,
            payload.session_id,
            payload.top_k or services.top_k,
            payload.context_token_budget or services.context_token_budget,
            tuple(payload.document_ids or ()),
        ),
    )
    return QueryResponse.from_result(result)
