from collections.abc import Sequence
from typing import Any, Protocol

import httpx

from ..auth.context import current_user_id
from .errors import IndexingError, IndexingErrorCode
from .models import VectorMetadataRecord, VectorRecord


class VectorStore(Protocol):
    def ensure_collection(self, dimension: int) -> None: ...

    def upsert(self, records: Sequence[VectorRecord]) -> None: ...

    def contains(self, ids: Sequence[str]) -> bool: ...

    def get_metadata(
        self, ids: Sequence[str]
    ) -> dict[str, dict[str, str | int | float | bool]]: ...

    def update_metadata(self, records: Sequence[VectorMetadataRecord]) -> None: ...

    def delete_by_ids(self, ids: Sequence[str]) -> None: ...

    def delete_document_version(self, document_id: str, index_version: str) -> None: ...

    def delete_project(self, project_id: str) -> None: ...

    def query_project(
        self,
        project_id: str,
        index_version: str,
        embedding: Sequence[float],
        limit: int,
        document_ids: Sequence[str] | None = None,
    ) -> dict[str, Any]: ...


class ChromaVectorStore:
    def __init__(self, url: str, collection_name: str) -> None:
        self.client = httpx.Client(
            base_url=(
                url.rstrip("/")
                + "/api/v2/tenants/default_tenant/databases/default_database/"
            ),
            timeout=10,
            trust_env=False,
        )
        self.collection_name = collection_name
        self.collection_id: str | None = None

    def ensure_collection(self, dimension: int) -> None:
        try:
            response = self.client.post(
                "collections",
                json={
                    "name": self.collection_name,
                    "metadata": {"embedding_dimension": dimension},
                    "get_or_create": True,
                },
            )
            response.raise_for_status()
            collection = response.json()
            stored_dimension = (collection.get("metadata") or {}).get(
                "embedding_dimension"
            )
            if stored_dimension != dimension:
                raise IndexingError(
                    IndexingErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                    "The vector collection uses a different embedding dimension.",
                )
            collection_id = collection.get("id")
            if not isinstance(collection_id, str) or not collection_id:
                raise ValueError("collection response is missing its id")
            self.collection_id = collection_id
        except IndexingError:
            raise
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.VECTOR_STORE_UNAVAILABLE,
                "The vector store is temporarily unavailable.",
                retryable=True,
            ) from exc

    def upsert(self, records: Sequence[VectorRecord]) -> None:
        if not records:
            return
        try:
            response = self.client.post(
                f"collections/{self._collection_id()}/upsert",
                json={
                    "ids": [record.id for record in records],
                    "embeddings": [list(record.embedding) for record in records],
                    "documents": [record.document for record in records],
                    "metadatas": [record.metadata for record in records],
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise IndexingError(
                IndexingErrorCode.VECTOR_WRITE_FAILED,
                "The document vectors could not be stored.",
                retryable=True,
            ) from exc

    def contains(self, ids: Sequence[str]) -> bool:
        if not ids:
            return True
        try:
            response = self.client.post(
                f"collections/{self._collection_id()}/get",
                json={"ids": list(ids), "include": []},
            )
            response.raise_for_status()
            result = response.json()
            return set(result.get("ids", [])) == set(ids)
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.VECTOR_STORE_UNAVAILABLE,
                "The vector store could not verify the indexed document.",
                retryable=True,
            ) from exc

    def get_metadata(
        self, ids: Sequence[str]
    ) -> dict[str, dict[str, str | int | float | bool]]:
        if not ids:
            return {}
        try:
            collection_id = self._resolve_collection_id()
            if collection_id is None:
                return {}
            response = self.client.post(
                f"collections/{collection_id}/get",
                json={"ids": list(ids), "include": ["metadatas"]},
            )
            response.raise_for_status()
            result = response.json()
            result_ids = result.get("ids")
            metadatas = result.get("metadatas")
            if not isinstance(result_ids, list) or not isinstance(metadatas, list):
                raise TypeError("metadata response is invalid")
            parsed: dict[str, dict[str, str | int | float | bool]] = {}
            for vector_id, metadata in zip(result_ids, metadatas, strict=True):
                if not isinstance(vector_id, str) or not isinstance(metadata, dict):
                    raise TypeError("metadata response contains an invalid record")
                if not all(
                    isinstance(key, str) and isinstance(value, (str, int, float, bool))
                    for key, value in metadata.items()
                ):
                    raise TypeError("vector metadata contains an unsupported value")
                parsed[vector_id] = metadata
            return parsed
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.VECTOR_STORE_UNAVAILABLE,
                "The vector store could not read vector metadata.",
                retryable=True,
            ) from exc

    def update_metadata(self, records: Sequence[VectorMetadataRecord]) -> None:
        if not records:
            return
        try:
            collection_id = self._resolve_collection_id()
            if collection_id is None:
                raise ValueError("vector collection has not been initialized")
            response = self.client.post(
                f"collections/{collection_id}/update",
                json={
                    "ids": [record.id for record in records],
                    "metadatas": [record.metadata for record in records],
                },
            )
            response.raise_for_status()
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.VECTOR_WRITE_FAILED,
                "The vector store could not update vector metadata.",
                retryable=True,
            ) from exc

    def delete_by_ids(self, ids: Sequence[str]) -> None:
        if not ids:
            return
        try:
            response = self.client.post(
                f"collections/{self._collection_id()}/delete",
                json={"ids": list(ids)},
            )
            response.raise_for_status()
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.INDEX_CLEANUP_FAILED,
                "Partial document vectors could not be cleaned up.",
                retryable=True,
            ) from exc

    def delete_document_version(self, document_id: str, index_version: str) -> None:
        try:
            response = self.client.post(
                f"collections/{self._collection_id()}/delete",
                json={
                    "where": {
                        "$and": [
                            {"document_id": document_id},
                            {"index_version": index_version},
                        ]
                    }
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise IndexingError(
                IndexingErrorCode.INDEX_CLEANUP_FAILED,
                "The previous document index could not be cleaned up.",
                retryable=True,
            ) from exc

    def delete_project(self, project_id: str) -> None:
        try:
            collection_id = self._resolve_collection_id()
            if collection_id is None:
                return
            response = self.client.post(
                f"collections/{collection_id}/delete",
                json={"where": {"project_id": project_id}},
            )
            response.raise_for_status()
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.INDEX_CLEANUP_FAILED,
                "The project vectors could not be cleaned up.",
                retryable=True,
            ) from exc

    def _resolve_collection_id(self) -> str | None:
        if self.collection_id is not None:
            return self.collection_id
        response = self.client.get(f"collections/{self.collection_name}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        payload = response.json()
        collection_id = payload.get("id") if isinstance(payload, dict) else None
        if not isinstance(collection_id, str) or not collection_id:
            raise ValueError("collection response is missing its id")
        self.collection_id = collection_id
        return collection_id

    def query_project(
        self,
        project_id: str,
        index_version: str,
        embedding: Sequence[float],
        limit: int,
        document_ids: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        try:
            filters: list[dict[str, object]] = [
                {"project_id": project_id},
                {"index_version": index_version},
            ]
            owner_id = current_user_id.get()
            if owner_id is not None:
                filters.append({"user_id": str(owner_id)})
            if document_ids:
                filters.append({"document_id": {"$in": list(document_ids)}})
            response = self.client.post(
                f"collections/{self._collection_id()}/query",
                json={
                    "query_embeddings": [list(embedding)],
                    "n_results": limit,
                    "where": {"$and": filters},
                },
            )
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise TypeError("query response must be an object")
            return result
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            raise IndexingError(
                IndexingErrorCode.VECTOR_STORE_UNAVAILABLE,
                "The project vectors could not be queried.",
                retryable=True,
            ) from exc

    def _collection_id(self) -> str:
        if self.collection_id is None:
            raise RuntimeError("vector collection has not been initialized")
        return self.collection_id

    def close(self) -> None:
        self.client.close()
