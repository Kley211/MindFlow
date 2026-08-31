import logging
from datetime import UTC, datetime

from ..db.enums import AnswerMode, ChatRole, RetrievalStatus
from ..db.models import ChatMessage, ChatSession
from ..projects.errors import ProjectError
from ..projects.service import require_project
from ..services import UnitOfWorkFactory
from .citation import CitationBuilder
from .context import ContextBuilder
from .errors import RagError, RagErrorCode
from .evidence import EvidencePolicy
from .llm import LLMProvider
from .models import Context, LLMResponse, QueryRequest, QueryResult, QueryTelemetry
from .quota import ModelQuotaService
from .retriever import Retriever

logger = logging.getLogger("mindflow.rag")


class RagService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        retriever: Retriever,
        policy: EvidencePolicy,
        context_builder: ContextBuilder,
        llm: LLMProvider,
        citation_builder: CitationBuilder,
        *,
        top_k: int = 8,
        context_token_budget: int = 3000,
        prompt_version: str = "phase5-prompt-v1",
        prompt_price_per_1k: float = 0.0,
        completion_price_per_1k: float = 0.0,
        model_quota: ModelQuotaService | None = None,
    ) -> None:
        (
            self.uow_factory,
            self.retriever,
            self.policy,
            self.context_builder,
            self.llm,
            self.citation_builder,
        ) = uow_factory, retriever, policy, context_builder, llm, citation_builder
        self.top_k, self.context_token_budget, self.prompt_version = (
            top_k,
            context_token_budget,
            prompt_version,
        )
        self.prompt_price_per_1k = prompt_price_per_1k
        self.completion_price_per_1k = completion_price_per_1k
        self.model_quota = model_quota

    def process(self, request: QueryRequest) -> QueryResult:
        question = " ".join(request.question.split())
        if not question:
            raise RagError(
                RagErrorCode.INVALID_QUERY, "The question must not be empty."
            )
        with self.uow_factory() as uow:
            try:
                require_project(uow, request.project_id)
            except ProjectError as exc:
                raise RagError(
                    RagErrorCode.PROJECT_NOT_FOUND,
                    exc.safe_message,
                    retryable=False,
                ) from exc
        if request.answer_mode == "general_knowledge":
            response = self._generate(question, None, ())
            citations = self.citation_builder.build(response, {}, allow=False)
            return self._persist(
                request,
                question,
                response.content,
                "not_applicable",
                citations,
                QueryTelemetry(
                    llm_model=response.model,
                    prompt_version=self.prompt_version,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    estimated_cost=self._estimated_cost(
                        response.prompt_tokens, response.completion_tokens
                    ),
                ),
            )
        if request.answer_mode != "knowledge_base":
            raise RagError(RagErrorCode.INVALID_QUERY, "The answer mode is invalid.")
        evidence = self.retriever.retrieve(
            request.project_id,
            question,
            request.top_k or self.top_k,
            request.document_ids,
        )
        decision = self.policy.evaluate(evidence)
        if not decision.sufficient:
            telemetry = QueryTelemetry(
                retrieval_count=len(evidence),
                valid_evidence_count=len(decision.evidence),
                retrieved_documents=tuple(
                    dict.fromkeys(item.document_filename for item in evidence)
                ),
                refusal_reason=decision.reason,
                embedding_model=self.retriever.embedding_model,
            )
            return self._persist(
                request,
                question,
                "Insufficient evidence to answer from this project's documents.",
                "insufficient",
                (),
                telemetry,
                refusal_reason=decision.reason,
            )
        context = self.context_builder.build(
            decision.evidence, request.context_token_budget or self.context_token_budget
        )
        response = self._generate(question, context, tuple(context.source_map))
        citations = self.citation_builder.build(response, context.source_map)
        telemetry = QueryTelemetry(
            retrieval_count=len(evidence),
            valid_evidence_count=len(decision.evidence),
            retrieved_documents=tuple(
                dict.fromkeys(item.document_filename for item in evidence)
            ),
            embedding_model=self.retriever.embedding_model,
            llm_model=response.model,
            prompt_version=self.prompt_version,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            estimated_cost=self._estimated_cost(
                response.prompt_tokens, response.completion_tokens
            ),
        )
        return self._persist(
            request, question, response.content, "sufficient", citations, telemetry
        )

    def _generate(
        self,
        question: str,
        context: Context | None,
        source_tokens: tuple[str, ...],
    ) -> LLMResponse:
        reservation = (
            self.model_quota.reserve() if self.model_quota is not None else None
        )
        try:
            response = self.llm.generate(
                question, context, source_tokens, self.prompt_version
            )
        except Exception:
            if reservation is not None:
                try:
                    reservation.release()
                except Exception:
                    logger.exception("failed to release model quota reservation")
            raise
        if reservation is not None:
            reservation.complete(response.prompt_tokens, response.completion_tokens)
        return response

    def _persist(
        self,
        request: QueryRequest,
        question: str,
        answer: str,
        status: str,
        citations,
        telemetry: QueryTelemetry,
        refusal_reason: str | None = None,
    ) -> QueryResult:
        with self.uow_factory() as uow:
            session = (
                uow.chat_sessions.get_for_project(
                    request.project_id, request.session_id
                )
                if request.session_id
                else None
            )
            if request.session_id and session is None:
                raise RagError(
                    RagErrorCode.SESSION_NOT_FOUND, "The chat session was not found."
                )
            if session is None:
                session = uow.chat_sessions.add(
                    ChatSession(project_id=request.project_id, title=question[:120])
                )
                uow.flush()
            session.updated_at = datetime.now(UTC)
            uow.chat_messages.add(
                ChatMessage(
                    session_id=session.id,
                    role=ChatRole.USER,
                    content=question,
                    citations_json=[],
                )
            )
            citation_json = [
                {
                    "source_token": c.source_token,
                    "document_id": str(c.document_id),
                    "chunk_id": str(c.chunk_id),
                    "document_filename": c.document_filename,
                    "page_number": c.page_number,
                    "char_start": c.char_start,
                    "char_end": c.char_end,
                }
                for c in citations
            ]
            assistant = uow.chat_messages.add(
                ChatMessage(
                    session_id=session.id,
                    role=ChatRole.ASSISTANT,
                    content=answer,
                    answer_mode=AnswerMode(request.answer_mode),
                    retrieval_status=RetrievalStatus(status),
                    citations_json=citation_json,
                    embedding_model=telemetry.embedding_model,
                    llm_model=telemetry.llm_model,
                    prompt_version=telemetry.prompt_version,
                    prompt_tokens=telemetry.prompt_tokens,
                    completion_tokens=telemetry.completion_tokens,
                    estimated_cost=telemetry.estimated_cost,
                )
            )
            uow.commit()
            return QueryResult(
                answer,
                request.answer_mode,
                status,
                tuple(citations),
                telemetry,
                session.id,
                assistant.id,
                refusal_reason,
            )

    def _estimated_cost(self, prompt_tokens: int | None, completion_tokens: int | None):
        if prompt_tokens is None and completion_tokens is None:
            return None
        value = (prompt_tokens or 0) / 1000 * self.prompt_price_per_1k
        value += (completion_tokens or 0) / 1000 * self.completion_price_per_1k
        from decimal import Decimal

        return Decimal(str(value))
