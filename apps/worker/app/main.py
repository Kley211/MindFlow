import logging
import signal
import time
from pathlib import Path

from apps.api.app.config import get_settings
from apps.api.app.health import check_dependency
from apps.api.app.logging_config import configure_logging
from apps.api.app.readiness import build_ocr, ocr_checker, postgres_checker

from .processor import WorkerProcessor
from .runtime import WorkerRuntime, build_worker_runtime


def run() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger("mindflow.worker")
    stopping = False
    health_file = Path(settings.worker_health_file)
    ocr = build_ocr(settings)
    runtime: WorkerRuntime | None = None
    processor: WorkerProcessor | None = None

    def stop(_signum, _frame) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    logger.info("worker started", extra={"service": "worker", "operation": "startup"})
    try:
        while not stopping:
            postgres = check_dependency(lambda: postgres_checker(settings.database_url))
            if postgres.status == "ok" and runtime is None:
                runtime = build_worker_runtime(settings)
                processor = WorkerProcessor(runtime)
                processor.recover()
            ocr_ready = (
                not settings.ocr_required
                or check_dependency(lambda: ocr_checker(ocr)).status == "ok"
            )
            is_ready = postgres.status == "ok" and ocr_ready
            if not is_ready:
                health_file.unlink(missing_ok=True)
                time.sleep(settings.worker_poll_interval_seconds)
                continue
            health_file.parent.mkdir(parents=True, exist_ok=True)
            health_file.write_text("ready\n", encoding="ascii")
            assert processor is not None
            if not processor.process_one():
                time.sleep(settings.worker_poll_interval_seconds)
    finally:
        health_file.unlink(missing_ok=True)
        if runtime is not None:
            runtime.close()
        logger.info(
            "worker stopped", extra={"service": "worker", "operation": "shutdown"}
        )


if __name__ == "__main__":
    run()
