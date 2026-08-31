import logging
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .agent.router import router as agent_router
from .auth.errors import AuthError
from .auth.router import admin_router
from .auth.router import router as auth_router
from .auth.service import AuthService
from .chat.errors import ChatError
from .chat.router import router as chat_router
from .chat.service import ChatService
from .config import Settings, get_settings
from .documents.errors import DocumentApiError
from .documents.router import router as documents_router
from .health import Checker, check_dependency, serialize_status
from .logging_config import configure_logging
from .ops.metrics import MetricsCollector
from .ops.rate_limit import RateLimitError, SlidingWindowRateLimiter
from .ops.router import router as ops_router
from .projects.errors import ProjectError
from .projects.router import router as projects_router
from .projects.service import ProjectService
from .rag.dependencies import build_rag_services
from .rag.errors import RagError
from .rag.router import router as rag_router
from .readiness import build_default_readiness_checks
from .storage import SecureFileStorage


def create_app(
    settings: Settings | None = None, readiness_checks: dict[str, Checker] | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        yield
        services = getattr(application.state, "document_services", None)
        if services is not None:
            services.close()
        rag_services = getattr(application.state, "rag_services", None)
        if rag_services is not None:
            rag_services.close()

    app = FastAPI(title="MindFlow API", version=settings.app_version, lifespan=lifespan)
    app.state.settings = settings
    app.state.document_services_lock = threading.Lock()
    app.state.metrics_collector = MetricsCollector()
    app.state.rate_limiter = SlidingWindowRateLimiter()
    app.state.rag_services = build_rag_services(settings)
    app.state.auth_service = AuthService(
        app.state.rag_services.rag.uow_factory,
        settings.session_ttl_hours,
        settings.invitation_ttl_hours,
    )
    if settings.auth_enabled:
        app.state.auth_service.ensure_initial_admin(
            settings.initial_admin_email, settings.initial_admin_password
        )
    app.state.chat_service = ChatService(app.state.rag_services.rag.uow_factory)
    app.state.project_service = ProjectService(
        app.state.rag_services.rag.uow_factory,
        SecureFileStorage(settings.storage_root),
        app.state.rag_services.vector_store,
        settings.user_max_projects,
    )
    app.include_router(projects_router)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(documents_router)
    app.include_router(rag_router)
    app.include_router(chat_router)
    app.include_router(agent_router)
    app.include_router(ops_router)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=True,
    )
    logger = logging.getLogger("mindflow.api")
    checks = (
        build_default_readiness_checks(settings)
        if readiness_checks is None
        else readiness_checks
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = None
        try:
            response = await call_next(request)
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            if response is not None:
                response.headers["X-Request-ID"] = request_id
            logger.info(
                "request completed",
                extra={
                    "service": "api",
                    "request_id": request_id,
                    "operation": request.url.path,
                    "duration_ms": duration_ms,
                },
            )
            app.state.metrics_collector.record(
                request.url.path,
                response.status_code if response is not None else 500,
                duration_ms,
            )

    @app.get("/health")
    async def health(request: Request):
        return {
            "status": "ok",
            "service": "api",
            "version": settings.app_version,
            "request_id": request.state.request_id,
        }

    @app.get("/ready")
    def ready(request: Request):
        dependencies = {
            name: serialize_status(check_dependency(checker))
            for name, checker in checks.items()
        }
        required_names = {"postgres", "chroma"}
        if settings.ocr_required:
            required_names.add("ocr")
        required_missing = required_names - dependencies.keys()
        unavailable = any(
            dependencies.get(name, {}).get("status") != "ok" for name in required_names
        )
        is_ready = not required_missing and not unavailable
        payload = {
            "status": "ready" if is_ready else "not_ready",
            "service": "api",
            "dependencies": dependencies,
            "request_id": request.state.request_id,
        }
        return JSONResponse(payload, status_code=200 if is_ready else 503)

    @app.exception_handler(DocumentApiError)
    async def document_error(request: Request, error: DocumentApiError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            {
                "error": {
                    "code": error.code,
                    "message": error.message,
                    "details": error.details,
                },
                "request_id": request_id,
            },
            status_code=error.status_code,
            headers={**error.headers, "X-Request-ID": request_id},
        )

    @app.exception_handler(AuthError)
    async def auth_error(request: Request, error: AuthError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            {
                "error": {
                    "code": error.code,
                    "message": error.safe_message,
                    "details": {},
                },
                "request_id": request_id,
            },
            status_code=error.status_code,
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(ProjectError)
    async def project_error(request: Request, error: ProjectError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            {
                "error": {
                    "code": error.code,
                    "message": error.safe_message,
                    "details": {},
                },
                "request_id": request_id,
            },
            status_code=error.status_code,
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(RagError)
    async def rag_error(request: Request, error: RagError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        status = 503 if error.retryable else 502
        headers = {"X-Request-ID": request_id}
        if error.code.value in {"INVALID_QUERY"}:
            status = 422
        if error.code.value in {"SESSION_NOT_FOUND", "PROJECT_NOT_FOUND"}:
            status = 404
        if error.code.value == "MODEL_QUOTA_EXCEEDED":
            status = 429
            if error.retry_after_seconds is not None:
                headers["Retry-After"] = str(error.retry_after_seconds)
        return JSONResponse(
            {
                "error": {
                    "code": error.code.value,
                    "message": error.safe_message,
                    "details": {},
                },
                "request_id": request_id,
            },
            status_code=status,
            headers=headers,
        )

    @app.exception_handler(RateLimitError)
    async def rate_limit_error(request: Request, error: RateLimitError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            {
                "error": {
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Too many requests. Try again later.",
                    "details": {
                        "retry_after_seconds": error.retry_after_seconds,
                    },
                },
                "request_id": request_id,
            },
            status_code=429,
            headers={
                "Retry-After": str(error.retry_after_seconds),
                "X-Request-ID": request_id,
            },
        )

    @app.exception_handler(ChatError)
    async def chat_error(request: Request, error: ChatError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        status = error.status_code or (
            404 if error.code.value.endswith("NOT_FOUND") else 409
        )
        return JSONResponse(
            {
                "error": {
                    "code": error.code.value,
                    "message": error.safe_message,
                    "details": {},
                },
                "request_id": request_id,
            },
            status_code=status,
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_error(request: Request, error: RequestValidationError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            {
                "error": {
                    "code": "INVALID_REQUEST",
                    "message": "The request parameters are invalid.",
                    "details": {"errors": jsonable_encoder(error.errors())},
                },
                "request_id": request_id,
            },
            status_code=422,
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, _error: Exception):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.exception(
            "unhandled request error",
            extra={
                "service": "api",
                "request_id": request_id,
                "operation": request.url.path,
                "error_code": "INTERNAL_ERROR",
            },
        )
        return JSONResponse(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected error occurred.",
                    "details": {},
                },
                "request_id": request_id,
            },
            status_code=500,
            headers={"X-Request-ID": request_id},
        )

    return app


app = create_app()
