import uuid
from types import SimpleNamespace

from apps.api.app.indexing.models import EmbeddingBatch
from apps.api.app.rag.retriever import Retriever


class Embedder:
    def embed(self, _texts):
        return EmbeddingBatch(((1.0, 0.0),), "embed", 2)


class VectorStore:
    def __init__(self, chunk_id: uuid.UUID) -> None:
        self.chunk_id = chunk_id

    def ensure_collection(self, _dimension):
        return None

    def query_project(self, *_args):
        return {
            "ids": [[str(uuid.uuid4())]],
            "distances": [[0.1]],
            "metadatas": [[{"chunk_id": str(self.chunk_id)}]],
            "documents": [["verified text"]],
        }


class Result:
    def __init__(self, rows) -> None:
        self.rows = rows

    def all(self):
        return self.rows


class UnitOfWork:
    def __init__(self, chunk, document) -> None:
        self.session = SimpleNamespace(
            execute=lambda _statement: Result([(chunk, document)])
        )

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


def test_retriever_uses_metadata_chunk_id_instead_of_vector_id() -> None:
    project_id = uuid.uuid4()
    document_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    chunk = SimpleNamespace(
        id=chunk_id,
        document_id=document_id,
        page_number=2,
        char_start=0,
        char_end=13,
        text="verified text",
        source_checksum="a" * 64,
        index_version="v1",
    )
    document = SimpleNamespace(
        id=document_id,
        original_filename="source.txt",
    )
    retriever = Retriever(
        lambda: UnitOfWork(chunk, document),
        Embedder(),
        VectorStore(chunk_id),
        "v1",
        "embed",
    )

    result = retriever.retrieve(project_id, "question", 5)

    assert len(result) == 1
    assert result[0].chunk_id == chunk_id
    assert result[0].text == "verified text"
