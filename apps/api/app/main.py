import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import Settings, get_settings
from .health import Checker, check_dependency, serialize_status
from .logging_config import configure_logging


def create_app(
    settings: Settings | None = None, readiness_checks: dict[str, Checker] | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="MindFlow API", version=settings.app_version)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    logger = logging.getLogger("mindflow.api")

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
    async def ready(request: Request):
        checks = readiness_checks or {}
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

    return app


app = create_app()
