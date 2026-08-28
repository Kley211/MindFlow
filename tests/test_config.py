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
