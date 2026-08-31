from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import Engine

from ..config import Settings
from ..db import SqlAlchemyUnitOfWork, create_database_engine, create_session_factory
from ..indexing.embedding import EmbeddingProvider, OpenAICompatibleEmbeddingProvider
from ..indexing.local_embedding import LocalBGEEmbeddingProvider
from ..indexing.tokenization import TiktokenTokenCounter
from ..indexing.vector_store import ChromaVectorStore
from .citation import CitationBuilder
from .context import ContextBuilder
from .evidence import EvidencePolicy
from .llm import OpenAICompatibleLLMProvider
from .quota import ModelQuotaService
from .retriever import Retriever
from .service import RagService


@dataclass
class RagServices:
    rag: RagService
    top_k: int
    context_token_budget: int
    llm: object | None = None
    vector_store: object | None = None
    engine: Engine | None = None

    def close(self) -> None:
        for dependency in (self.llm, self.vector_store):
            close = getattr(dependency, "close", None)
            if close is not None:
                close()
        if self.engine is not None:
            self.engine.dispose()


def get_rag_services(request: Request) -> RagServices:
    services = getattr(request.app.state, "rag_services", None)
    if services is None:
        raise RuntimeError("RAG services are not configured")
    return services


def build_rag_services(settings: Settings) -> RagServices:
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    uow_factory: Callable[[], SqlAlchemyUnitOfWork] = lambda: SqlAlchemyUnitOfWork(
        session_factory
    )
    embedder: EmbeddingProvider
    if settings.embedding_provider == "local_bge":
        embedder = LocalBGEEmbeddingProvider(
            settings.local_embed_model_name,
            settings.local_embed_model_path,
            settings.local_embed_device,
            settings.local_embed_normalize,
            settings.embedding_dimension,
        )
    else:
        embedder = OpenAICompatibleEmbeddingProvider(
            settings.embedding_base_url,
            settings.embedding_model,
            settings.embedding_timeout_seconds,
            settings.embedding_api_key,
            settings.embedding_dimension,
        )
    vector_store = ChromaVectorStore(settings.chroma_url, settings.chroma_collection)
    retriever = Retriever(
        uow_factory,
        embedder,
        vector_store,
        settings.index_version,
        settings.embedding_model,
    )
    context_builder = ContextBuilder(
        TiktokenTokenCounter(settings.token_encoding), settings.rag_max_chunks_per_page
    )
    llm = OpenAICompatibleLLMProvider(
        settings.llm_base_url,
        settings.llm_model,
        settings.llm_timeout_seconds,
        settings.llm_api_key,
    )
    rag = RagService(
        uow_factory,
        retriever,
        EvidencePolicy(
            settings.rag_min_evidence_chunks,
            settings.rag_min_score,
            settings.rag_max_chunks_per_page,
        ),
        context_builder,
        llm,
        CitationBuilder(),
        top_k=settings.rag_top_k,
        context_token_budget=settings.rag_context_token_budget,
        prompt_version=settings.llm_prompt_version,
        prompt_price_per_1k=settings.llm_prompt_price_per_1k,
        completion_price_per_1k=settings.llm_completion_price_per_1k,
        model_quota=ModelQuotaService(uow_factory, settings.model_daily_call_limit),
    )
    return RagServices(
        rag,
        settings.rag_top_k,
        settings.rag_context_token_budget,
        llm,
        vector_store,
        engine,
    )
