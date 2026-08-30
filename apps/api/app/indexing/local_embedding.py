from __future__ import annotations

from collections.abc import Sequence
from importlib import import_module
from typing import Any

from .errors import IndexingError, IndexingErrorCode
from .models import EmbeddingBatch


class LocalBGEEmbeddingProvider:
    """Lazy CPU/CUDA BGE provider backed by sentence-transformers."""

    def __init__(
        self,
        model_name: str,
        model_path: str | None = None,
        device: str | None = None,
        normalize: bool = True,
        expected_dimension: int | None = None,
    ) -> None:
        self.model_name = model_name
        self.model_path = model_path or model_name
        self.device = device or None
        self.normalize = normalize
        self.expected_dimension = expected_dimension
        self._model: Any | None = None

    def _load(self) -> Any:
        if self._model is None:
            try:
                sentence_transformers = import_module("sentence_transformers")
            except ImportError as exc:
                raise IndexingError(
                    IndexingErrorCode.EMBEDDING_PROVIDER_UNAVAILABLE,
                    "The local embedding runtime is not installed.",
                ) from exc
            self._model = sentence_transformers.SentenceTransformer(
                self.model_path, device=self.device
            )
        return self._model

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        if not texts:
            raise ValueError("embedding input must not be empty")
        try:
            vectors = self._load().encode(
                list(texts), normalize_embeddings=self.normalize, convert_to_numpy=True
            )
            rows = [tuple(float(value) for value in row) for row in vectors]
        except IndexingError:
            raise
        except Exception as exc:
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_PROVIDER_UNAVAILABLE,
                "The local embedding provider is unavailable.",
                retryable=True,
            ) from exc
        if len(rows) != len(texts) or not rows or not rows[0]:
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_RESPONSE_INVALID,
                "The local embedding provider returned an invalid response.",
            )
        dimension = len(rows[0])
        if any(len(row) != dimension for row in rows):
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                "The local embedding provider returned inconsistent vector dimensions.",
            )
        if self.expected_dimension is not None and dimension != self.expected_dimension:
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                "The local embedding provider returned an unexpected vector dimension.",
            )
        return EmbeddingBatch(tuple(rows), self.model_name, dimension)

    def close(self) -> None:
        self._model = None
