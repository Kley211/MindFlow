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

from .config import Settings, get_settings
from .documents.errors import DocumentApiError
from .documents.router import router as documents_router
from .health import Checker, check_dependency, serialize_status
from .logging_config import configure_logging
from .readiness import build_default_readiness_checks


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

    app = FastAPI(title="MindFlow API", version=settings.app_version, lifespan=lifespan)
    app.state.settings = settings
    app.state.document_services_lock = threading.Lock()
    app.include_router(documents_router)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_methods=["*"],
        allow_headers=["*"],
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
