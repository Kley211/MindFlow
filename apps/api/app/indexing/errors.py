from enum import Enum


class IndexingErrorCode(str, Enum):
    EXTRACTION_ARTIFACT_INVALID = "EXTRACTION_ARTIFACT_INVALID"
    CHUNKING_FAILED = "CHUNKING_FAILED"
    EMBEDDING_PROVIDER_UNAVAILABLE = "EMBEDDING_PROVIDER_UNAVAILABLE"
    EMBEDDING_RESPONSE_INVALID = "EMBEDDING_RESPONSE_INVALID"
    EMBEDDING_DIMENSION_MISMATCH = "EMBEDDING_DIMENSION_MISMATCH"
    VECTOR_STORE_UNAVAILABLE = "VECTOR_STORE_UNAVAILABLE"
    VECTOR_WRITE_FAILED = "VECTOR_WRITE_FAILED"
    INDEX_ACTIVATION_FAILED = "INDEX_ACTIVATION_FAILED"
    INDEX_CLEANUP_FAILED = "INDEX_CLEANUP_FAILED"


class IndexingError(Exception):
    def __init__(
        self,
        code: IndexingErrorCode,
        safe_message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable
