from pathlib import Path

import httpx
import pytest

from apps.api.app.ocr import OCRProviderError, UmiOCRProvider


def test_umi_timeout_has_stable_retryable_classification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    image = tmp_path / "page.png"
    image.write_bytes(b"image")

    def timeout(*_args, **_kwargs):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(httpx, "post", timeout)
    with pytest.raises(OCRProviderError) as caught:
        UmiOCRProvider("http://ocr", 1).recognize(image, [1])
    assert caught.value.code == "OCR_TIMEOUT"
    assert caught.value.retryable is True


def test_umi_invalid_json_is_permanent(monkeypatch, tmp_path: Path) -> None:
    image = tmp_path / "page.png"
    image.write_bytes(b"image")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            raise ValueError("invalid")

    monkeypatch.setattr(httpx, "post", lambda *_args, **_kwargs: Response())
    with pytest.raises(OCRProviderError) as caught:
        UmiOCRProvider("http://ocr", 1).recognize(image, [1])
    assert caught.value.code == "OCR_INVALID_RESPONSE"
    assert caught.value.retryable is False
