from enum import Enum


class DocumentType(str, Enum):
    PDF = "pdf"
    MARKDOWN = "markdown"
    TEXT = "text"


class DocumentProcessingStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    DELETED = "deleted"


class EmbeddingStatus(str, Enum):
    PENDING = "pending"
    INDEXED = "indexed"
    FAILED = "failed"


class DocumentJobStatus(str, Enum):
    PENDING = "Pending"
    PROCESSING = "Processing"
    COMPLETED = "Completed"
    FAILED = "Failed"


class DocumentJobStage(str, Enum):
    QUEUED = "queued"
    EXTRACTING = "extracting"
    OCR = "ocr"
    FINALIZING = "finalizing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXING = "indexing"
    COMPLETED = "completed"
    FAILED = "failed"


class ChatRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


class AnswerMode(str, Enum):
    KNOWLEDGE_BASE = "knowledge_base"
    GENERAL_KNOWLEDGE = "general_knowledge"


class RetrievalStatus(str, Enum):
    NOT_APPLICABLE = "not_applicable"
    SUFFICIENT = "sufficient"
    INSUFFICIENT = "insufficient"
    FAILED = "failed"


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    DELETING = "deleting"
