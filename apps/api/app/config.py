from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: str = "http://localhost:5173"
    database_url: str = "postgresql://mindflow:mindflow@postgres:5432/mindflow"
    chroma_url: str = "http://chroma:8000"
    storage_root: str = "/data/files"
    ocr_provider: Literal["umi", "paddle"] = "umi"
    ocr_fallback_enabled: bool = True
    umi_ocr_url: str = "http://umi-ocr:1224"
    ocr_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    ocr_required: bool = True

    @field_validator("database_url", "chroma_url", "umi_ocr_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if (
            parsed.scheme not in {"http", "https", "postgresql", "postgres"}
            or not parsed.netloc
        ):
            raise ValueError("must be an absolute URL")
        return value

    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
