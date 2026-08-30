from typing import Annotated

from fastapi import Depends, Request

from ..db.models import User
from .context import current_user_id
from .service import AuthService


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


async def get_current_user(
    request: Request, service: Annotated[AuthService, Depends(get_auth_service)]
) -> User:
    settings = request.app.state.settings
    if not settings.auth_enabled:
        with service.uow_factory() as uow:
            user = uow.users.get(
                __import__("uuid").UUID("00000000-0000-0000-0000-000000000001")
            )
        if user is None:
            raise RuntimeError("initial administrator is missing")
        current_user_id.set(user.id)
        request.state.current_user = user
        return user
    user, session = service.resolve_session(
        request.cookies.get(settings.session_cookie_name)
    )
    request.state.current_user = user
    request.state.auth_session = session
    current_user_id.set(user.id)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        service.verify_csrf(
            session,
            request.cookies.get(settings.csrf_cookie_name),
            request.headers.get("X-CSRF-Token"),
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
AuthServiceDependency = Annotated[AuthService, Depends(get_auth_service)]
