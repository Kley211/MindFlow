from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request

from ..auth.dependencies import get_current_user
from ..db.models import User
from .rate_limit import RateLimitError, SlidingWindowRateLimiter


def _enforce(
    request: Request,
    key: str,
    limit: int,
    window_seconds: int,
) -> None:
    limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
    decision = limiter.check(key, limit, window_seconds)
    if not decision.allowed:
        raise RateLimitError(decision.retry_after_seconds)


def user_rate_limit(
    scope: str,
    limit_setting: str,
    window_setting: str,
) -> Callable[..., Awaitable[None]]:
    async def dependency(
        request: Request,
        user: Annotated[User, Depends(get_current_user)],
    ) -> None:
        settings = request.app.state.settings
        _enforce(
            request,
            f"{scope}:user:{user.id}",
            getattr(settings, limit_setting),
            getattr(settings, window_setting),
        )

    return dependency


def enforce_login_rate_limit(request: Request, email: str) -> None:
    settings = request.app.state.settings
    client = request.client.host if request.client is not None else "unknown"
    normalized_email = email.strip().lower()
    _enforce(
        request,
        f"login:{client}:{normalized_email}",
        settings.login_rate_limit_requests,
        settings.login_rate_limit_window_seconds,
    )


UploadRateLimit = Depends(
    user_rate_limit(
        "upload", "upload_rate_limit_requests", "upload_rate_limit_window_seconds"
    )
)
QueryRateLimit = Depends(
    user_rate_limit(
        "query", "query_rate_limit_requests", "query_rate_limit_window_seconds"
    )
)
FileRateLimit = Depends(
    user_rate_limit(
        "file", "file_rate_limit_requests", "file_rate_limit_window_seconds"
    )
)
