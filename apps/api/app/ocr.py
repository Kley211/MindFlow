import base64
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx


class OCRProviderError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "OCR_PROVIDER_UNAVAILABLE",
        retryable: bool = True,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class OCRPageResult:
    page_number: int
    text: str
    extraction_method: str
    success: bool
    error: str | None = None


@dataclass(frozen=True)
class OCRDocumentResult:
    pages: list[OCRPageResult]
    provider: str
    success: bool

    @property
    def failed_pages(self) -> list[int]:
        return [page.page_number for page in self.pages if not page.success]


class OCRProvider(Protocol):
    name: str

    def probe(self) -> bool: ...

    def recognize(
        self, document: str | Path, pages: list[int] | None = None
    ) -> OCRDocumentResult: ...


class UmiOCRProvider:
    name = "umi"

    def __init__(self, base_url: str, timeout_seconds: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def probe(self) -> bool:
        try:
            response = httpx.get(
                f"{self.base_url}/api/ocr/get_options",
                timeout=min(self.timeout_seconds, 2.0),
                trust_env=False,
            )
            response.raise_for_status()
            return isinstance(response.json(), dict)
        except (httpx.HTTPError, ValueError):
            return False

    def recognize(
        self, document: str | Path, pages: list[int] | None = None
    ) -> OCRDocumentResult:
        page_number = (pages or [1])[0]
        try:
            encoded = base64.b64encode(Path(document).read_bytes()).decode("ascii")
            response = httpx.post(
                f"{self.base_url}/api/ocr",
                json={"base64": encoded, "options": {"data.format": "text"}},
                timeout=self.timeout_seconds,
                trust_env=False,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException as exc:
            raise OCRProviderError(
                "Umi-OCR timed out", code="OCR_TIMEOUT", retryable=True
            ) from exc
        except (OSError, httpx.HTTPError) as exc:
            raise OCRProviderError(
                "Umi-OCR is unavailable or returned invalid data"
            ) from exc
        except ValueError as exc:
            raise OCRProviderError(
                "Umi-OCR returned invalid data",
                code="OCR_INVALID_RESPONSE",
                retryable=False,
            ) from exc

        if not isinstance(payload, dict):
            raise OCRProviderError(
                "Umi-OCR returned an unsupported response",
                code="OCR_INVALID_RESPONSE",
                retryable=False,
            )
        code = payload.get("code")
        data = payload.get("data")
        if code == 100 and isinstance(data, str):
            page = OCRPageResult(page_number, data, self.name, True)
        elif code == 101:
            page = OCRPageResult(page_number, "", self.name, True)
        else:
            page = OCRPageResult(
                page_number, "", self.name, False, "recognition_failed"
            )
        return OCRDocumentResult([page], self.name, page.success)


PaddleEngine = Callable[[str], Any]


class PaddleOCRProvider:
    name = "paddle"

    def __init__(self, engine: PaddleEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> PaddleEngine:
        if self._engine is not None:
            return self._engine
        try:
            from paddleocr import PaddleOCR  # type: ignore[import-not-found]
        except ImportError as exc:
            raise OCRProviderError("PaddleOCR is not installed") from exc
        instance = PaddleOCR(use_doc_orientation_classify=False, lang="ch")
        self._engine = instance.predict
        return self._engine

    def probe(self) -> bool:
        try:
            self._get_engine()
            return True
        except OCRProviderError:
            return False

    def recognize(
        self, document: str | Path, pages: list[int] | None = None
    ) -> OCRDocumentResult:
        page_number = (pages or [1])[0]
        try:
            raw_result = self._get_engine()(str(document))
            text = self._extract_text(raw_result)
            page = OCRPageResult(page_number, text, self.name, True)
            return OCRDocumentResult([page], self.name, True)
        except OCRProviderError:
            raise
        except Exception as exc:  # Provider libraries expose unstable exceptions.
            raise OCRProviderError("PaddleOCR recognition failed") from exc

    @staticmethod
    def _extract_text(raw_result: Any) -> str:
        if isinstance(raw_result, str):
            return raw_result
        if isinstance(raw_result, list):
            texts: list[str] = []
            for item in raw_result:
                if isinstance(item, dict):
                    value = item.get("rec_texts") or item.get("text")
                    if isinstance(value, list):
                        texts.extend(str(entry) for entry in value)
                    elif isinstance(value, str):
                        texts.append(value)
            return "\n".join(texts)
        raise OCRProviderError(
            "PaddleOCR returned an unsupported response",
            code="OCR_INVALID_RESPONSE",
            retryable=False,
        )


class FallbackOCRProvider:
    def __init__(self, primary: OCRProvider, fallback: OCRProvider) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name

    def probe(self) -> bool:
        if self.primary.probe():
            self.name = self.primary.name
            return True
        if self.fallback.probe():
            self.name = self.fallback.name
            return True
        return False

    def recognize(
        self, document: str | Path, pages: list[int] | None = None
    ) -> OCRDocumentResult:
        try:
            result = self.primary.recognize(document, pages)
            if result.success:
                self.name = self.primary.name
                return result
        except OCRProviderError:
            pass
        result = self.fallback.recognize(document, pages)
        self.name = self.fallback.name
        return result


def build_ocr_provider(
    provider: str,
    fallback_enabled: bool,
    umi_ocr_url: str,
    timeout_seconds: float,
) -> OCRProvider:
    primary: OCRProvider
    fallback: OCRProvider
    if provider == "umi":
        primary = UmiOCRProvider(umi_ocr_url, timeout_seconds)
        fallback = PaddleOCRProvider()
    elif provider == "paddle":
        primary = PaddleOCRProvider()
        fallback = UmiOCRProvider(umi_ocr_url, timeout_seconds)
    else:
        raise ValueError(f"Unsupported OCR provider: {provider}")
    return FallbackOCRProvider(primary, fallback) if fallback_enabled else primary
