import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.enums import (
    DocumentProcessingStatus,
    DocumentType,
    EmbeddingStatus,
)
from apps.api.app.db.models import Chunk, Document, Project
from apps.api.app.db.repositories import VectorOwnership
from apps.api.app.indexing.errors import IndexingError
from apps.api.app.indexing.models import VectorMetadataRecord
from apps.api.app.indexing.ownership_rebuild import (
    VectorOwnershipRebuilder,
    postgres_ownership_reader,
)


class FakeVectorStore:
    def __init__(
        self, metadata: dict[str, dict[str, str | int | float | bool]]
    ) -> None:
        self.metadata = metadata
        self.updated_batches: list[list[str]] = []

    def get_metadata(
        self, ids: Sequence[str]
    ) -> dict[str, dict[str, str | int | float | bool]]:
        return {
            vector_id: dict(self.metadata[vector_id])
            for vector_id in ids
            if vector_id in self.metadata
        }

    def update_metadata(self, records: Sequence[VectorMetadataRecord]) -> None:
        self.updated_batches.append([record.id for record in records])
        for record in records:
            self.metadata[record.id] = dict(record.metadata)


def reader_for(records: list[VectorOwnership]):
    def read(after_vector_id: str | None, limit: int) -> Sequence[VectorOwnership]:
        selected = [
            record
            for record in records
            if after_vector_id is None or record.vector_id > after_vector_id
        ]
        return selected[:limit]

    return read


def test_rebuild_repairs_only_stale_ownership_in_batches() -> None:
    owner_a = uuid.uuid4()
    owner_b = uuid.uuid4()
    records = [
        VectorOwnership("vector-a", owner_a),
        VectorOwnership("vector-b", owner_b),
        VectorOwnership("vector-c", owner_b),
    ]
    store = FakeVectorStore(
        {
            "vector-a": {"project_id": "a"},
            "vector-b": {"project_id": "b", "user_id": str(owner_b)},
            "vector-c": {"project_id": "c", "user_id": "legacy"},
        }
    )

    result = VectorOwnershipRebuilder(reader_for(records), store, 2).rebuild()

    assert result.scanned == 3
    assert result.repaired == 2
    assert store.updated_batches == [["vector-a"], ["vector-c"]]
    assert store.metadata["vector-a"] == {
        "project_id": "a",
        "user_id": str(owner_a),
    }


def test_dry_run_reports_without_writing() -> None:
    owner_id = uuid.uuid4()
    store = FakeVectorStore({"vector-a": {"project_id": "a"}})

    result = VectorOwnershipRebuilder(
        reader_for([VectorOwnership("vector-a", owner_id)]), store
    ).rebuild(dry_run=True)

    assert result.repaired == 1
    assert result.dry_run
    assert store.updated_batches == []
    assert "user_id" not in store.metadata["vector-a"]


def test_missing_active_vector_stops_rebuild() -> None:
    owner_id = uuid.uuid4()
    rebuilder = VectorOwnershipRebuilder(
        reader_for([VectorOwnership("missing", owner_id)]), FakeVectorStore({})
    )

    with pytest.raises(IndexingError, match="missing 1 active vectors"):
        rebuilder.rebuild()


def test_postgres_reader_selects_only_active_index_version(
    session_factory: sessionmaker[Session], uow_factory
) -> None:
    owner_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    with session_factory.begin() as session:
        project = Project(owner_id=owner_id, name="Ownership repair")
        document = Document(
            owner_id=owner_id,
            project=project,
            original_filename="source.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
            file_size_bytes=10,
            checksum="a" * 64,
            file_key="b" * 32,
            index_version="active-v2",
            chunking_version="chunk-v1",
            embedding_model="embed-v1",
            indexed_at=datetime.now(UTC),
            processing_status=DocumentProcessingStatus.COMPLETED,
        )
        document.chunks.extend(
            [
                Chunk(
                    page_number=None,
                    chunk_index=0,
                    text="active",
                    char_start=0,
                    char_end=6,
                    token_count=1,
                    chunking_version="chunk-v1",
                    source_checksum="a" * 64,
                    embedding_status=EmbeddingStatus.INDEXED,
                    vector_id="active-vector",
                    embedding_model="embed-v1",
                    index_version="active-v2",
                ),
                Chunk(
                    page_number=None,
                    chunk_index=0,
                    text="old",
                    char_start=0,
                    char_end=3,
                    token_count=1,
                    chunking_version="chunk-v1",
                    source_checksum="a" * 64,
                    embedding_status=EmbeddingStatus.INDEXED,
                    vector_id="old-vector",
                    embedding_model="embed-v1",
                    index_version="old-v1",
                ),
            ]
        )
        session.add(document)

    records = postgres_ownership_reader(uow_factory)(None, 100)

    assert records == [VectorOwnership("active-vector", owner_id)]
