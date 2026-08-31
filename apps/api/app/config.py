from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    app_version: str = "1.1.0-dev"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    database_url: str = "postgresql+psycopg://mindflow:mindflow@postgres:5432/mindflow"
    chroma_url: str = "http://chroma:8000"
    chroma_collection: str = "mindflow_chunks"
    embedding_base_url: str = "http://host.docker.internal:11434/v1"
    embedding_provider: Literal["openai_compatible", "local_bge"] = "openai_compatible"
    embedding_api_key: str | None = None
    embedding_model: str = "nomic-embed-text"
    local_embed_model_name: str = "BAAI/bge-small-zh-v1.5"
    local_embed_model_path: str | None = None
    local_embed_device: str | None = None
    local_embed_normalize: bool = True
    embedding_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    embedding_batch_size: int = Field(default=32, ge=1, le=2048)
    embedding_dimension: int | None = Field(default=None, ge=1)
    llm_base_url: str = "http://host.docker.internal:11434/v1"
    llm_api_key: str | None = None
    llm_model: str = "llama3.2"
    llm_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    llm_prompt_version: str = "phase5-prompt-v1"
    llm_prompt_price_per_1k: float = Field(default=0.0, ge=0.0)
    llm_completion_price_per_1k: float = Field(default=0.0, ge=0.0)
    rag_top_k: int = Field(default=8, ge=1, le=100)
    rag_context_token_budget: int = Field(default=3000, ge=128, le=32000)
    rag_min_evidence_chunks: int = Field(default=1, ge=1, le=20)
    rag_min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    rag_max_chunks_per_page: int = Field(default=3, ge=1, le=20)
    token_encoding: str = "cl100k_base"
    chunk_min_tokens: int = Field(default=400, ge=1)
    chunk_target_tokens: int = Field(default=550, ge=1)
    chunk_max_tokens: int = Field(default=700, ge=1)
    chunk_overlap_ratio: float = Field(default=0.12, ge=0, le=0.5)
    chunking_version: str = "phase4-chunking-v1"
    index_version: str = "phase4-index-v1"
    storage_root: str = "/data/files"
    ocr_provider: Literal["umi", "paddle"] = "umi"
    ocr_fallback_enabled: bool = True
    umi_ocr_url: str = "http://umi-ocr:1224"
    ocr_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    ocr_required: bool = True
    worker_poll_interval_seconds: float = Field(default=5.0, gt=0, le=300)
    worker_max_attempts: int = Field(default=3, ge=1, le=20)
    worker_retry_base_seconds: float = Field(default=1.0, ge=0, le=300)
    worker_health_file: str = "/tmp/mindflow-worker-ready"
    pdf_native_min_visible_chars: int = Field(default=20, ge=0, le=10000)
    pdf_native_max_replacement_ratio: float = Field(default=0.10, ge=0, le=1)
    pdf_native_max_control_ratio: float = Field(default=0.01, ge=0, le=1)
    pdf_render_scale: float = Field(default=2.0, gt=0, le=8)
    orphan_min_age_seconds: int = Field(default=3600, ge=0, le=604800)
    upload_max_file_bytes: int = Field(default=100 * 1024 * 1024, ge=1)
    upload_chunk_bytes: int = Field(default=1024 * 1024, ge=4096, le=8 * 1024 * 1024)
    upload_max_filename_bytes: int = Field(default=255, ge=1, le=1024)
    project_max_files: int = Field(default=20, ge=1, le=10000)
    project_max_bytes: int = Field(default=1024 * 1024 * 1024, ge=1)
    project_max_pages: int = Field(default=2000, ge=1)
    user_max_projects: int = Field(default=20, ge=1, le=10000)
    user_max_files: int = Field(default=200, ge=1, le=100000)
    user_max_bytes: int = Field(default=10 * 1024 * 1024 * 1024, ge=1)
    user_max_pages: int = Field(default=20000, ge=1)
    auth_enabled: bool = False
    session_cookie_name: str = "mindflow_session"
    csrf_cookie_name: str = "mindflow_csrf"
    session_ttl_hours: int = Field(default=168, ge=1, le=24 * 365)
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict"] = "lax"
    initial_admin_email: str = "admin@example.com"
    initial_admin_password: str = "mindflow-local-2026"
    invitation_ttl_hours: int = Field(default=72, ge=1, le=24 * 30)
    login_rate_limit_requests: int = Field(default=10, ge=0, le=10000)
    login_rate_limit_window_seconds: int = Field(default=60, ge=1, le=86400)
    upload_rate_limit_requests: int = Field(default=10, ge=0, le=10000)
    upload_rate_limit_window_seconds: int = Field(default=60, ge=1, le=86400)
    query_rate_limit_requests: int = Field(default=30, ge=0, le=10000)
    query_rate_limit_window_seconds: int = Field(default=60, ge=1, le=86400)
    file_rate_limit_requests: int = Field(default=120, ge=0, le=100000)
    file_rate_limit_window_seconds: int = Field(default=60, ge=1, le=86400)
    model_daily_call_limit: int = Field(default=200, ge=0, le=1000000)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if (
            parsed.scheme not in {"postgresql", "postgresql+psycopg", "postgres"}
            or not parsed.netloc
        ):
            raise ValueError("must be an absolute URL")
        return value

    @field_validator("chroma_url", "umi_ocr_url", "embedding_base_url", "llm_base_url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("must be an absolute HTTP(S) URL")
        return value

    @field_validator(
        "chroma_collection",
        "embedding_model",
        "token_encoding",
        "chunking_version",
        "index_version",
        "llm_model",
        "llm_prompt_version",
    )
    @classmethod
    def validate_nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value

    @model_validator(mode="after")
    def validate_chunk_limits(self) -> "Settings":
        if (
            not self.chunk_min_tokens
            <= self.chunk_target_tokens
            <= self.chunk_max_tokens
        ):
            raise ValueError("chunk token limits must satisfy min <= target <= max")
        return self

    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
