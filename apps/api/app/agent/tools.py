import re
import uuid
from collections.abc import Mapping
from typing import Any

from ..chat.errors import ChatError
from ..rag.errors import RagError
from ..rag.models import QueryRequest, QueryResult, RetrievedChunk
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


def _serialize_query(result: QueryResult) -> dict[str, Any]:
    telemetry = result.telemetry
    return {
        "content": result.content,
        "answer_mode": result.answer_mode,
        "retrieval_status": result.retrieval_status,
        "refusal_reason": result.refusal_reason,
        "session_id": str(result.session_id) if result.session_id else None,
        "message_id": str(result.message_id) if result.message_id else None,
        "citations": [
            {
                "source_token": citation.source_token,
                "document_id": str(citation.document_id),
                "chunk_id": str(citation.chunk_id),
                "document_filename": citation.document_filename,
                "page_number": citation.page_number,
                "char_start": citation.char_start,
                "char_end": citation.char_end,
            }
            for citation in result.citations
        ],
        "telemetry": {
            "retrieval_count": telemetry.retrieval_count,
            "valid_evidence_count": telemetry.valid_evidence_count,
            "retrieved_documents": list(telemetry.retrieved_documents),
            "refusal_reason": telemetry.refusal_reason,
            "embedding_model": telemetry.embedding_model,
            "llm_model": telemetry.llm_model,
            "prompt_version": telemetry.prompt_version,
            "prompt_tokens": telemetry.prompt_tokens,
            "completion_tokens": telemetry.completion_tokens,
            "estimated_cost": str(telemetry.estimated_cost)
            if telemetry.estimated_cost is not None
            else None,
            "stage_latency_ms": telemetry.stage_latency_ms,
        },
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


class AnswerQuestionTool:
    """Delegate grounded answer generation to the existing RAG service."""

    name = "answer_question"

    def __init__(self, rag_service: Any) -> None:
        self.rag_service = rag_service

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        goal = " ".join(str(payload.get("goal", "")).split())
        if not goal:
            raise AgentToolError("goal must not be empty")
        project_id = _as_uuid(payload.get("project_id"), "project_id")
        session_value = payload.get("session_id")
        session_id = (
            _as_uuid(session_value, "session_id") if session_value is not None else None
        )
        top_k = payload.get("top_k", 8)
        try:
            top_k = int(top_k)
        except (TypeError, ValueError) as error:
            raise AgentToolError("top_k must be an integer") from error
        if not 1 <= top_k <= 100:
            raise AgentToolError("top_k must be between 1 and 100")
        document_ids = _document_ids(payload)
        try:
            result = self.rag_service.process(
                QueryRequest(
                    project_id=project_id,
                    question=goal,
                    answer_mode="knowledge_base",
                    session_id=session_id,
                    top_k=top_k,
                    context_token_budget=int(payload.get("context_token_budget", 3000)),
                    document_ids=document_ids,
                )
            )
        except RagError as error:
            raise AgentToolError(
                f"RAG {error.code.value}: {error.safe_message}"
            ) from error
        except Exception as error:
            raise AgentToolError("question answering failed") from error
        return _serialize_query(result)


class SummarizeKnowledgeTool(AnswerQuestionTool):
    """Summarize only after a previous retrieval step found evidence."""

    name = "summarize_knowledge"

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        retrieval = payload.get("retrieve")
        try:
            evidence_count = (
                int(retrieval.get("count", 0)) if isinstance(retrieval, dict) else 0
            )
        except (TypeError, ValueError) as error:
            raise AgentToolError(
                "summarize_knowledge requires non-empty retrieved evidence"
            ) from error
        if evidence_count < 1:
            raise AgentToolError(
                "summarize_knowledge requires non-empty retrieved evidence"
            )
        summary_payload = dict(payload)
        summary_payload["goal"] = f"总结以下项目资料相关问题：{payload.get('goal', '')}"
        return super().__call__(summary_payload)


class DraftPracticeTool(SummarizeKnowledgeTool):
    """Draft evidence-backed exercises without creating persistent records."""

    name = "draft_practice"

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        output = super().__call__(
            {
                **payload,
                "goal": f"基于项目资料生成三道练习题，并为每道题标注证据来源：{payload.get('goal', '')}",
            }
        )
        if output["retrieval_status"] != "sufficient":
            raise AgentToolError("draft_practice requires sufficient evidence")
        if not output["citations"]:
            raise AgentToolError("draft_practice requires cited evidence")
        return {
            "instruction": "Generate three evidence-backed exercises",
            "content": output["content"],
            "citations": output["citations"],
            "message_id": output["message_id"],
            "session_id": output["session_id"],
            "telemetry": output["telemetry"],
        }


class GroundingCheckTool:
    """Verify output citations against the immediately preceding retrieval."""

    name = "check_grounding"

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        retrieval = payload.get("retrieve")
        candidate = payload.get("draft") or payload.get("answer")
        if not isinstance(retrieval, dict) or not isinstance(candidate, dict):
            raise AgentToolError("check_grounding requires retrieval and answer output")
        evidence = retrieval.get("evidence")
        citations = candidate.get("citations")
        if not isinstance(evidence, list) or not isinstance(citations, list):
            raise AgentToolError(
                "check_grounding requires evidence and citations lists"
            )
        by_token = {f"S{index}": item for index, item in enumerate(evidence, 1)}
        issues: list[str] = []
        checked = 0
        for citation in citations:
            if not isinstance(citation, dict):
                issues.append("citation is not an object")
                continue
            token = citation.get("source_token")
            if not isinstance(token, str) or not re.fullmatch(r"S[1-9][0-9]*", token):
                issues.append("citation source token is invalid")
                continue
            source = by_token.get(token)
            if not isinstance(source, dict):
                issues.append(f"citation source is unavailable: {token}")
                continue
            mismatches = [
                field
                for field in (
                    "document_id",
                    "chunk_id",
                    "page_number",
                    "char_start",
                    "char_end",
                )
                if citation.get(field) != source.get(field)
            ]
            if mismatches:
                issues.append(f"citation {token} mismatch: {', '.join(mismatches)}")
                continue
            checked += 1
        return {
            "grounded": bool(citations) and not issues and checked == len(citations),
            "checked_citations": checked,
            "citation_count": len(citations),
            "issues": issues,
        }


class SaveNoteTool:
    """Persist a verified answer only after explicit user confirmation."""

    name = "save_note"

    def __init__(self, chat_service: Any) -> None:
        self.chat_service = chat_service

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("confirm") is not True:
            raise AgentToolError("save_note requires explicit confirmation")
        candidate = payload.get("answer") or payload.get("draft")
        if not isinstance(candidate, dict):
            raise AgentToolError("save_note requires answer output")
        if candidate.get("retrieval_status") != "sufficient":
            raise AgentToolError("save_note requires sufficient evidence")
        message_id = _as_uuid(candidate.get("message_id"), "message_id")
        project_id = _as_uuid(payload.get("project_id"), "project_id")
        try:
            result = self.chat_service.save_note(project_id, message_id)
        except ChatError as error:
            raise AgentToolError(
                f"chat {error.code.value}: {error.safe_message}"
            ) from error
        except Exception as error:
            raise AgentToolError("note could not be saved") from error
        note = result.note
        return {
            "note_id": str(note.id),
            "project_id": str(note.project_id),
            "source_message_id": str(note.source_message_id)
            if note.source_message_id
            else None,
            "created": result.created,
            "question": note.question,
            "answer": note.answer,
            "citations": list(note.citations_json),
        }


class BuildLearningPlanTool:
    """Build a small evidence-linked learning plan without side effects."""

    name = "build_learning_plan"

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        retrieval = payload.get("retrieve")
        if not isinstance(retrieval, dict) or not isinstance(
            retrieval.get("evidence"), list
        ):
            raise AgentToolError("build_learning_plan requires retrieved evidence")
        evidence = [item for item in retrieval["evidence"] if isinstance(item, dict)]
        if not evidence:
            raise AgentToolError("build_learning_plan requires non-empty evidence")
        goal = " ".join(str(payload.get("goal", "")).split()) or "掌握项目资料"
        tokens = [f"S{index}" for index in range(1, len(evidence) + 1)]
        sources = [
            {
                "source_token": token,
                "document_filename": item.get("document_filename"),
                "page_number": item.get("page_number"),
            }
            for token, item in zip(tokens, evidence, strict=True)
        ]
        practice = payload.get("draft")
        checkpoint = (
            "完成练习题并通过 Citation 校验"
            if isinstance(practice, dict) and practice.get("citations")
            else "用自己的话复述核心概念，并回看对应来源"
        )
        return {
            "goal": goal,
            "status": "draft",
            "units": [
                {
                    "title": "阅读并标注核心证据",
                    "action": "阅读检索到的资料片段，记录关键定义和约束",
                    "source_tokens": tokens,
                },
                {
                    "title": "复述与检查理解",
                    "action": checkpoint,
                    "source_tokens": tokens,
                },
            ],
            "checkpoints": [
                "能解释资料中的核心概念",
                "能指出结论对应的来源片段",
            ],
            "sources": sources,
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


def build_rag_tools(retriever: Retriever, rag_service: Any) -> dict[str, Any]:
    return {
        KnowledgeRetrievalTool.name: KnowledgeRetrievalTool(retriever),
        AnswerQuestionTool.name: AnswerQuestionTool(rag_service),
        SummarizeKnowledgeTool.name: SummarizeKnowledgeTool(rag_service),
        DraftPracticeTool.name: DraftPracticeTool(rag_service),
        GroundingCheckTool.name: GroundingCheckTool(),
        BuildLearningPlanTool.name: BuildLearningPlanTool(),
    }


def build_agent_tools(
    retriever: Retriever, rag_service: Any, chat_service: Any
) -> dict[str, Any]:
    tools = build_rag_tools(retriever, rag_service)
    tools[SaveNoteTool.name] = SaveNoteTool(chat_service)
    return tools
