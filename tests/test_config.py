import pytest
from pydantic import ValidationError

from apps.api.app.config import Settings


def test_default_settings_are_valid():
    assert Settings().api_port == 8000


def test_invalid_port_is_rejected():
    with pytest.raises(ValidationError):
        Settings(api_port=70000)


def test_invalid_url_is_rejected():
    with pytest.raises(ValidationError):
        Settings(chroma_url="not-a-url")
    with pytest.raises(ValidationError):
        Settings(embedding_base_url="postgresql://db/mindflow")


def test_invalid_chunk_token_order_is_rejected():
    with pytest.raises(ValidationError):
        Settings(chunk_min_tokens=700, chunk_target_tokens=550, chunk_max_tokens=400)


def test_rate_limit_and_model_quota_settings_are_validated():
    assert Settings().model_daily_call_limit == 200
    with pytest.raises(ValidationError):
        Settings(query_rate_limit_window_seconds=0)
