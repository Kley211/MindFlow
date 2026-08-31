import uuid
from collections.abc import Mapping
from typing import Any

from ..rag.models import RetrievedChunk
from ..rag.retriever import Retriever
from .executor import AgentToolError


def _as_uuid(value: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as error:
        raise AgentToolError(f"{field} must be a valid UUID") from error


def _serialize_chunk(chunk: RetrievedChunk) -> dict[str, Any]:
    return {
        "chunk_id": str(chunk.chunk_id),
        "document_id": str(chunk.document_id),
        "document_filename": chunk.document_filename,
        "page_number": chunk.page_number,
        "char_start": chunk.char_start,
        "char_end": chunk.char_end,
        "text": chunk.text,
        "source_checksum": chunk.source_checksum,
        "index_version": chunk.index_version,
        "score": chunk.score,
    }


class KnowledgeRetrievalTool:
    """Expose project-scoped retrieval as a read-only Agent tool."""

    name = "retrieve_knowledge"

    def __init__(self, retriever: Retriever) -> None:
        self.retriever = retriever

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        goal = " ".join(str(payload.get("goal", "")).split())
        if not goal:
            raise AgentToolError("goal must not be empty")
        project_id = _as_uuid(payload.get("project_id"), "project_id")
        try:
            top_k = int(payload.get("top_k", 8))
        except (TypeError, ValueError) as error:
            raise AgentToolError("top_k must be an integer") from error
        if not 1 <= top_k <= 100:
            raise AgentToolError("top_k must be between 1 and 100")
        document_ids = _document_ids(payload)
        try:
            evidence = self.retriever.retrieve(project_id, goal, top_k, document_ids)
        except Exception as error:
            raise AgentToolError("knowledge retrieval failed") from error
        return {
            "query": goal,
            "project_id": str(project_id),
            "count": len(evidence),
            "evidence": [_serialize_chunk(chunk) for chunk in evidence],
        }


def _document_ids(payload: Mapping[str, Any]) -> tuple[uuid.UUID, ...]:
    raw_ids = payload.get("document_ids", ())
    if raw_ids is None:
        return ()
    if isinstance(raw_ids, (str, bytes)) or not isinstance(raw_ids, (list, tuple)):
        raise AgentToolError("document_ids must be a list")
    if len(raw_ids) > 100:
        raise AgentToolError("document_ids must contain at most 100 items")
    return tuple(_as_uuid(value, "document_id") for value in raw_ids)


def build_read_only_tools(retriever: Retriever) -> dict[str, KnowledgeRetrievalTool]:
    tool = KnowledgeRetrievalTool(retriever)
    return {tool.name: tool}
