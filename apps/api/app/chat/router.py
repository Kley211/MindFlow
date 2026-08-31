import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from ..auth.dependencies import get_current_user
from ..ops.dependencies import QueryRateLimit
from ..rag.dependencies import RagServices, get_rag_services
from ..rag.errors import RagError
from ..rag.models import QueryRequest
from ..rag.schemas import QueryRequestSchema, QueryResponse
from .schemas import (
    MessageListResponse,
    MessageResponse,
    NoteCreateRequest,
    NoteListResponse,
    NoteResponse,
    NoteUpdateRequest,
    SessionCreateRequest,
    SessionListResponse,
    SessionResponse,
)
from .service import ChatService

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/chat",
    dependencies=[Depends(get_current_user)],
)


def get_chat_service(request: Request) -> ChatService:
    services = getattr(request.app.state, "chat_service", None)
    if services is None:
        raise RuntimeError("chat services are not configured")
    return services


ChatDependency = Annotated[ChatService, Depends(get_chat_service)]
RagDependency = Annotated[RagServices, Depends(get_rag_services)]


@router.post("/sessions", response_model=SessionResponse, status_code=201)
async def create_session(
    project_id: uuid.UUID, payload: SessionCreateRequest, service: ChatDependency
) -> SessionResponse:
    return SessionResponse.from_entity(
        await run_in_threadpool(service.create_session, project_id, payload.title)
    )


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    project_id: uuid.UUID, service: ChatDependency
) -> SessionListResponse:
    items = await run_in_threadpool(service.list_sessions, project_id)
    return SessionListResponse(
        items=[SessionResponse.from_entity(item) for item in items], total=len(items)
    )


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(
    project_id: uuid.UUID, session_id: uuid.UUID, service: ChatDependency
) -> SessionResponse:
    return SessionResponse.from_entity(
        await run_in_threadpool(service.get_session, project_id, session_id)
    )


@router.get("/sessions/{session_id}/messages", response_model=MessageListResponse)
async def list_messages(
    project_id: uuid.UUID, session_id: uuid.UUID, service: ChatDependency
) -> MessageListResponse:
    items = await run_in_threadpool(service.list_messages, project_id, session_id)
    return MessageListResponse(
        items=[MessageResponse.from_entity(item) for item in items], total=len(items)
    )


@router.post(
    "/sessions/{session_id}/messages",
    response_model=QueryResponse,
    dependencies=[QueryRateLimit],
)
async def send_message(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    payload: QueryRequestSchema,
    rag: RagDependency,
) -> QueryResponse:
    result = await run_in_threadpool(
        rag.rag.process,
        QueryRequest(
            project_id,
            payload.question,
            payload.answer_mode,
            session_id,
            payload.top_k or rag.top_k,
            payload.context_token_budget or rag.context_token_budget,
            tuple(payload.document_ids or ()),
        ),
    )
    return QueryResponse.from_result(result)


@router.post("/sessions/{session_id}/messages/stream", dependencies=[QueryRateLimit])
async def stream_message(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    payload: QueryRequestSchema,
    rag: RagDependency,
) -> StreamingResponse:
    async def events():
        yield f"event: message_started\ndata: {json.dumps({'session_id': str(session_id), 'answer_mode': payload.answer_mode})}\n\n"
        try:
            result = await run_in_threadpool(
                rag.rag.process,
                QueryRequest(
                    project_id,
                    payload.question,
                    payload.answer_mode,
                    session_id,
                    payload.top_k or rag.top_k,
                    payload.context_token_budget or rag.context_token_budget,
                    tuple(payload.document_ids or ()),
                ),
            )
            yield f"event: delta\ndata: {json.dumps({'content': result.content})}\n\n"
            for citation in result.citations:
                yield f"event: citation\ndata: {json.dumps(citation.__dict__, default=str)}\n\n"
            yield f"event: message_completed\ndata: {json.dumps(QueryResponse.from_result(result).model_dump(), default=str)}\n\n"
        except RagError as error:
            yield f"event: error\ndata: {json.dumps({'code': error.code.value, 'message': error.safe_message})}\n\n"
        except Exception:  # noqa: BLE001 - stream must emit a terminal error event.
            yield f"event: error\ndata: {json.dumps({'code': 'CHAT_FAILED', 'message': 'The chat request failed.'})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/notes", response_model=NoteResponse, status_code=201)
async def save_note(
    project_id: uuid.UUID, payload: NoteCreateRequest, service: ChatDependency
) -> NoteResponse:
    result = await run_in_threadpool(
        service.save_note, project_id, payload.source_message_id
    )
    return NoteResponse.from_entity(result.note)


@router.get("/notes", response_model=NoteListResponse)
async def list_notes(
    project_id: uuid.UUID,
    service: ChatDependency,
    q: str = Query(default="", max_length=200),
    limit: int = Query(default=100, ge=1, le=100),
) -> NoteListResponse:
    items = await run_in_threadpool(service.list_notes, project_id, q, limit)
    return NoteListResponse(
        items=[NoteResponse.from_entity(item) for item in items], total=len(items)
    )


@router.get("/notes/{note_id}", response_model=NoteResponse)
async def get_note(
    project_id: uuid.UUID, note_id: uuid.UUID, service: ChatDependency
) -> NoteResponse:
    return NoteResponse.from_entity(
        await run_in_threadpool(service.get_note, project_id, note_id)
    )


@router.put("/notes/{note_id}", response_model=NoteResponse)
async def update_note(
    project_id: uuid.UUID,
    note_id: uuid.UUID,
    payload: NoteUpdateRequest,
    service: ChatDependency,
) -> NoteResponse:
    return NoteResponse.from_entity(
        await run_in_threadpool(
            service.update_note, project_id, note_id, payload.addition
        )
    )


@router.delete("/notes/{note_id}", status_code=204)
async def delete_note(
    project_id: uuid.UUID, note_id: uuid.UUID, service: ChatDependency
) -> Response:
    await run_in_threadpool(service.delete_note, project_id, note_id)
    return Response(status_code=204)
