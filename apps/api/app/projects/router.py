import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool

from ..auth.dependencies import CurrentUser
from .schemas import (
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)
from .service import ProjectService

router = APIRouter(prefix="/api/v1/projects")


def get_project_service(request: Request) -> ProjectService:
    service = getattr(request.app.state, "project_service", None)
    if service is None:
        raise RuntimeError("project services are not configured")
    return service


ProjectDependency = Annotated[ProjectService, Depends(get_project_service)]


@router.post("", response_model=ProjectResponse, status_code=201)
async def create_project(
    payload: ProjectCreateRequest, service: ProjectDependency, _user: CurrentUser
) -> ProjectResponse:
    project = await run_in_threadpool(service.create, payload.name, payload.description)
    return ProjectResponse.from_entity(project)


@router.get("", response_model=ProjectListResponse)
async def list_projects(
    service: ProjectDependency, _user: CurrentUser
) -> ProjectListResponse:
    items = await run_in_threadpool(service.list)
    return ProjectListResponse(
        items=[ProjectResponse.from_entity(item) for item in items], total=len(items)
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: uuid.UUID, service: ProjectDependency, _user: CurrentUser
) -> ProjectResponse:
    return ProjectResponse.from_entity(await run_in_threadpool(service.get, project_id))


@router.put("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdateRequest,
    service: ProjectDependency,
    _user: CurrentUser,
) -> ProjectResponse:
    project = await run_in_threadpool(
        service.update, project_id, payload.name, payload.description
    )
    return ProjectResponse.from_entity(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID, service: ProjectDependency, _user: CurrentUser
) -> Response:
    await run_in_threadpool(service.delete, project_id)
    return Response(status_code=204)
