import math
from collections.abc import Sequence
from typing import Any, Protocol

import httpx

from .errors import IndexingError, IndexingErrorCode
from .models import EmbeddingBatch


class EmbeddingProvider(Protocol):
    def embed(self, texts: Sequence[str]) -> EmbeddingBatch: ...


class OpenAICompatibleEmbeddingProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float,
        api_key: str | None = None,
        expected_dimension: int | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
        self.client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            timeout=timeout_seconds,
            headers=headers,
            trust_env=False,
        )
        self.model = model
        self.expected_dimension = expected_dimension

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        if not texts:
            raise ValueError("embedding input must not be empty")
        try:
            response = self.client.post(
                "embeddings", json={"model": self.model, "input": list(texts)}
            )
            response.raise_for_status()
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_PROVIDER_UNAVAILABLE,
                "The embedding provider is temporarily unavailable.",
                retryable=True,
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            retryable = status == 429 or status >= 500
            code = (
                IndexingErrorCode.EMBEDDING_PROVIDER_UNAVAILABLE
                if retryable
                else IndexingErrorCode.EMBEDDING_RESPONSE_INVALID
            )
            raise IndexingError(
                code,
                "The embedding provider rejected the request."
                if not retryable
                else "The embedding provider is temporarily unavailable.",
                retryable=retryable,
            ) from exc
        try:
            payload: Any = response.json()
            returned_model = payload.get("model", self.model)
            data = payload["data"]
            indexed = {item["index"]: item["embedding"] for item in data}
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise self._invalid_response() from exc
        if (
            returned_model != self.model
            or len(data) != len(texts)
            or len(indexed) != len(texts)
        ):
            raise self._invalid_response()
        vectors: list[tuple[float, ...]] = []
        dimension: int | None = None
        for index in range(len(texts)):
            raw = indexed.get(index)
            if not isinstance(raw, list) or not raw:
                raise self._invalid_response()
            try:
                vector = tuple(float(value) for value in raw)
            except (TypeError, ValueError) as exc:
                raise self._invalid_response() from exc
            if not all(math.isfinite(value) for value in vector):
                raise self._invalid_response()
            dimension = len(vector) if dimension is None else dimension
            if len(vector) != dimension:
                raise IndexingError(
                    IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                    "The embedding provider returned inconsistent vector dimensions.",
                )
            vectors.append(vector)
        if self.expected_dimension is not None and dimension != self.expected_dimension:
            raise IndexingError(
                IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                "The embedding provider returned an unexpected vector dimension.",
            )
        assert dimension is not None
        return EmbeddingBatch(tuple(vectors), self.model, dimension)

    @staticmethod
    def _invalid_response() -> IndexingError:
        return IndexingError(
            IndexingErrorCode.EMBEDDING_RESPONSE_INVALID,
            "The embedding provider returned an invalid response.",
        )

    def close(self) -> None:
        self.client.close()
