import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class SourceUnit:
    unit_index: int
    page_number: int | None
    text: str
    char_start: int
    char_end: int
    extraction_method: str


@dataclass(frozen=True)
class ChunkDraft:
    id: uuid.UUID
    page_number: int | None
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    token_count: int
    vector_id: str


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: tuple[tuple[float, ...], ...]
    model: str
    dimension: int


@dataclass(frozen=True)
class VectorRecord:
    id: str
    embedding: tuple[float, ...]
    document: str
    metadata: dict[str, str | int | float | bool]


@dataclass(frozen=True)
class VectorMetadataRecord:
    id: str
    metadata: dict[str, str | int | float | bool]


@dataclass(frozen=True)
class IndexingResult:
    chunk_count: int
    vector_dimension: int
    index_version: str
