import logging

from .runtime import WorkerRuntime


class WorkerProcessor:
    def __init__(self, runtime: WorkerRuntime) -> None:
        self.runtime = runtime
        self.logger = logging.getLogger("mindflow.worker")

    def recover(self) -> None:
        recovered = self.runtime.jobs.recover_interrupted()
        removed = self.runtime.cleanup.cleanup()
        self.logger.info(
            "worker startup recovery completed",
            extra={
                "service": "worker",
                "operation": "startup_recovery",
                "recovered_jobs": recovered,
                "removed_count": len(removed),
            },
        )

    def process_one(self) -> bool:
        claimed = self.runtime.jobs.claim_next()
        if claimed is None:
            return False
        self.logger.info(
            "document job claimed",
            extra={
                "service": "worker",
                "operation": "process_document",
                "job_id": str(claimed.job_id),
                "document_id": str(claimed.document.id),
            },
        )
        self.runtime.jobs.process(claimed)
        return True
