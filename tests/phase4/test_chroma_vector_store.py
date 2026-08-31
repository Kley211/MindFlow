import uuid

from apps.api.app.indexing.models import VectorMetadataRecord, VectorRecord
from apps.api.app.indexing.vector_store import ChromaVectorStore


def test_chroma_upsert_project_filter_and_delete(chroma_url: str) -> None:
    store = ChromaVectorStore(chroma_url, f"phase4_{uuid.uuid4().hex}")
    store.ensure_collection(3)
    records = [
        VectorRecord(
            "vector-a",
            (1.0, 0.0, 0.0),
            "project a",
            {
                "project_id": "project-a",
                "document_id": "document-a",
                "chunk_id": "chunk-a",
                "chunk_index": 0,
                "index_version": "v1",
                "chunking_version": "c1",
                "embedding_model": "e1",
                "source_checksum": "a" * 64,
            },
        ),
        VectorRecord(
            "vector-b",
            (1.0, 0.0, 0.0),
            "project b",
            {
                "project_id": "project-b",
                "document_id": "document-b",
                "chunk_id": "chunk-b",
                "chunk_index": 0,
                "index_version": "v1",
                "chunking_version": "c1",
                "embedding_model": "e1",
                "source_checksum": "b" * 64,
            },
        ),
    ]
    store.upsert(records)
    store.upsert(records)
    assert store.contains(["vector-a", "vector-b"])
    metadata = store.get_metadata(["vector-a", "vector-b"])
    assert metadata["vector-a"]["project_id"] == "project-a"
    store.update_metadata(
        [
            VectorMetadataRecord(
                "vector-a", {**metadata["vector-a"], "user_id": "user-a"}
            )
        ]
    )
    assert store.get_metadata(["vector-a"])["vector-a"]["user_id"] == "user-a"
    result = store.query_project("project-a", "v1", (1.0, 0.0, 0.0), 10)
    assert result["ids"] == [["vector-a"]]
    selected = store.query_project(
        "project-a", "v1", (1.0, 0.0, 0.0), 10, ["document-a"]
    )
    assert selected["ids"] == [["vector-a"]]
    store.delete_document_version("document-a", "v1")
    assert not store.contains(["vector-a"])
    assert store.contains(["vector-b"])
