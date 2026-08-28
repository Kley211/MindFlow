import logging
import signal
import time

from apps.api.app.config import get_settings
from apps.api.app.logging_config import configure_logging


def run() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger("mindflow.worker")
    stopping = False

    def stop(_signum, _frame) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    logger.info("worker started", extra={"service": "worker", "operation": "startup"})
    while not stopping:
        time.sleep(1)
    logger.info("worker stopped", extra={"service": "worker", "operation": "shutdown"})


if __name__ == "__main__":
    run()
