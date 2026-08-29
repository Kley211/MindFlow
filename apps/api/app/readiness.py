from collections.abc import Callable

import httpx
import psycopg

from .config import Settings
from .health import Checker, DependencyStatus
from .ocr import OCRProvider, build_ocr_provider


def postgres_checker(database_url: str) -> DependencyStatus:
    psycopg_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with (
        psycopg.connect(psycopg_url, connect_timeout=2) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return DependencyStatus(status="ok")


def chroma_checker(chroma_url: str) -> DependencyStatus:
    response = httpx.get(
        f"{chroma_url.rstrip('/')}/api/v2/heartbeat", timeout=2, trust_env=False
    )
    response.raise_for_status()
    return DependencyStatus(status="ok")


def ocr_checker(provider: OCRProvider) -> DependencyStatus:
    if provider.probe():
        return DependencyStatus(status="ok", provider=provider.name)
    return DependencyStatus(
        status="error", reason="unavailable", provider=provider.name
    )


def build_ocr(settings: Settings) -> OCRProvider:
    return build_ocr_provider(
        settings.ocr_provider,
        settings.ocr_fallback_enabled,
        settings.umi_ocr_url,
        settings.ocr_timeout_seconds,
    )


def build_default_readiness_checks(settings: Settings) -> dict[str, Checker]:
    provider = build_ocr(settings)
    checks: dict[str, Callable[[], DependencyStatus]] = {
        "postgres": lambda: postgres_checker(settings.database_url),
        "chroma": lambda: chroma_checker(settings.chroma_url),
        "ocr": lambda: ocr_checker(provider),
    }
    return checks
