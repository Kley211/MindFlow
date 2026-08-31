from enum import Enum


class RagErrorCode(str, Enum):
    INVALID_QUERY = "INVALID_QUERY"
    PROJECT_NOT_FOUND = "PROJECT_NOT_FOUND"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    INDEX_NOT_READY = "INDEX_NOT_READY"
    EMBEDDING_PROVIDER_UNAVAILABLE = "EMBEDDING_PROVIDER_UNAVAILABLE"
    VECTOR_STORE_UNAVAILABLE = "VECTOR_STORE_UNAVAILABLE"
    RETRIEVAL_RESPONSE_INVALID = "RETRIEVAL_RESPONSE_INVALID"
    LLM_PROVIDER_UNAVAILABLE = "LLM_PROVIDER_UNAVAILABLE"
    LLM_RESPONSE_INVALID = "LLM_RESPONSE_INVALID"
    CITATION_INVALID = "CITATION_INVALID"
    CHAT_PERSISTENCE_FAILED = "CHAT_PERSISTENCE_FAILED"
    MODEL_QUOTA_EXCEEDED = "MODEL_QUOTA_EXCEEDED"


class RagError(Exception):
    def __init__(
        self,
        code: RagErrorCode,
        message: str,
        *,
        retryable: bool = False,
        retry_after_seconds: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.safe_message = message
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
