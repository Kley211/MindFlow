from enum import Enum


class ProcessingErrorCode(str, Enum):
    SOURCE_FILE_UNAVAILABLE = "SOURCE_FILE_UNAVAILABLE"
    PDF_EXTRACTION_FAILED = "PDF_EXTRACTION_FAILED"
    PDF_RENDER_FAILED = "PDF_RENDER_FAILED"
    OCR_TIMEOUT = "OCR_TIMEOUT"
    OCR_PROVIDER_UNAVAILABLE = "OCR_PROVIDER_UNAVAILABLE"
    OCR_INVALID_RESPONSE = "OCR_INVALID_RESPONSE"
    OCR_RECOGNITION_FAILED = "OCR_RECOGNITION_FAILED"
    NO_EXTRACTABLE_TEXT = "NO_EXTRACTABLE_TEXT"
    EXTRACTION_ARTIFACT_WRITE_FAILED = "EXTRACTION_ARTIFACT_WRITE_FAILED"
    WORKER_INTERRUPTED = "WORKER_INTERRUPTED"


class ProcessingError(RuntimeError):
    def __init__(
        self, code: ProcessingErrorCode, message: str, *, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.code = code
        self.safe_message = message[:500]
        self.retryable = retryable
