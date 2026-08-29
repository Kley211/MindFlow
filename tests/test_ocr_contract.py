from pathlib import Path

import httpx
import pytest

from apps.api.app.ocr import (
    FallbackOCRProvider,
    OCRProviderError,
    PaddleOCRProvider,
    UmiOCRProvider,
)


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        return self.payload


def test_umi_provider_maps_success_response(monkeypatch, tmp_path: Path):
    image = tmp_path / "page.png"
    image.write_bytes(b"image-data")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: FakeResponse({"code": 100, "data": "MindFlow"}),
    )

    result = UmiOCRProvider("http://umi").recognize(image, [3])

    assert result.provider == "umi"
    assert result.pages[0].page_number == 3
    assert result.pages[0].text == "MindFlow"
    assert result.failed_pages == []


def test_umi_provider_maps_provider_failure(monkeypatch, tmp_path: Path):
    image = tmp_path / "page.png"
    image.write_bytes(b"image-data")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: FakeResponse({"code": 902, "data": "internal"}),
    )

    result = UmiOCRProvider("http://umi").recognize(image)

    assert not result.success
    assert result.pages[0].error == "recognition_failed"
    assert "internal" not in result.pages[0].error


def test_umi_provider_normalizes_transport_error(monkeypatch, tmp_path: Path):
    image = tmp_path / "page.png"
    image.write_bytes(b"image-data")

    def fail(*args, **kwargs):
        raise httpx.ConnectError("local path or provider details")

    monkeypatch.setattr(httpx, "post", fail)
    with pytest.raises(OCRProviderError, match="unavailable"):
        UmiOCRProvider("http://umi").recognize(image)


def test_paddle_provider_uses_same_contract():
    result = PaddleOCRProvider(engine=lambda _path: "MindFlow").recognize("page.png")
    assert result.provider == "paddle"
    assert result.pages[0].text == "MindFlow"
    assert result.failed_pages == []


def test_fallback_provider_switches_after_primary_failure():
    def primary_failure(_path: str):
        raise RuntimeError("failed")

    provider = FallbackOCRProvider(
        PaddleOCRProvider(engine=primary_failure),
        PaddleOCRProvider(engine=lambda _path: "fallback text"),
    )
    result = provider.recognize("page.png")
    assert result.pages[0].text == "fallback text"
