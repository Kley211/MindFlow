import uuid
from datetime import datetime

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from ..ops.dependencies import enforce_login_rate_limit
from .dependencies import AuthServiceDependency, CurrentUser
from .schemas import (
    ChangePasswordRequest,
    InvitationCreateRequest,
    InvitationResponse,
    LoginRequest,
    RegisterRequest,
    SessionResponse,
    UserListResponse,
    UserResponse,
    UserStatusRequest,
)
from .service import SessionGrant

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
admin_router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _set_session(response: Response, request: Request, grant: SessionGrant) -> None:
    settings = request.app.state.settings
    max_age = max(
        0,
        int((grant.expires_at - datetime.now(grant.expires_at.tzinfo)).total_seconds()),
    )
    response.set_cookie(
        settings.session_cookie_name,
        grant.session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        grant.csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


@router.post("/login", response_model=SessionResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: AuthServiceDependency,
) -> SessionResponse:
    enforce_login_rate_limit(request, str(payload.email))
    grant = await run_in_threadpool(
        service.authenticate,
        str(payload.email),
        payload.password,
        getattr(request.state, "request_id", None),
    )
    _set_session(response, request, grant)
    return SessionResponse(
        user=UserResponse.from_entity(grant.user), expires_at=grant.expires_at
    )


@router.post("/register", response_model=SessionResponse, status_code=201)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    service: AuthServiceDependency,
) -> SessionResponse:
    grant = await run_in_threadpool(
        service.register,
        payload.invitation_token,
        str(payload.email),
        payload.password,
        getattr(request.state, "request_id", None),
    )
    _set_session(response, request, grant)
    return SessionResponse(
        user=UserResponse.from_entity(grant.user), expires_at=grant.expires_at
    )


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUser) -> UserResponse:
    return UserResponse.from_entity(user)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    service: AuthServiceDependency,
) -> Response:
    settings = request.app.state.settings
    await run_in_threadpool(
        service.logout,
        request.cookies.get(settings.session_cookie_name),
        getattr(request.state, "request_id", None),
    )
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    response.status_code = 204
    return response


@router.post("/password", status_code=204)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: CurrentUser,
    service: AuthServiceDependency,
) -> Response:
    await run_in_threadpool(
        service.change_password,
        user.id,
        payload.current_password,
        payload.new_password,
        getattr(request.state, "request_id", None),
    )
    return Response(status_code=204)


@admin_router.post("/invitations", response_model=InvitationResponse, status_code=201)
async def create_invitation(
    payload: InvitationCreateRequest,
    request: Request,
    user: CurrentUser,
    service: AuthServiceDependency,
) -> InvitationResponse:
    invitation, token = await run_in_threadpool(
        service.create_invitation,
        user,
        str(payload.email),
        payload.expires_in_hours,
        getattr(request.state, "request_id", None),
    )
    return InvitationResponse(
        id=invitation.id,
        email=invitation.email,
        token=token,
        expires_at=invitation.expires_at,
    )


@admin_router.get("/users", response_model=UserListResponse)
async def list_users(
    user: CurrentUser, service: AuthServiceDependency
) -> UserListResponse:
    items = await run_in_threadpool(service.list_users, user)
    return UserListResponse(
        items=[UserResponse.from_entity(item) for item in items], total=len(items)
    )


@admin_router.put("/users/{user_id}/status", response_model=UserResponse)
async def set_user_status(
    user_id: uuid.UUID,
    payload: UserStatusRequest,
    request: Request,
    user: CurrentUser,
    service: AuthServiceDependency,
) -> UserResponse:
    saved = await run_in_threadpool(
        service.set_user_active,
        user,
        user_id,
        payload.is_active,
        getattr(request.state, "request_id", None),
    )
    return UserResponse.from_entity(saved)
