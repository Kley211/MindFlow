from dataclasses import dataclass
from typing import Protocol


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

    def recognize(
        self, document: str, pages: list[int] | None = None
    ) -> OCRDocumentResult: ...


class StubOCRProvider:
    def __init__(self, name: str) -> None:
        self.name = name

    def recognize(
        self, document: str, pages: list[int] | None = None
    ) -> OCRDocumentResult:
        selected = pages or [1]
        results = [OCRPageResult(number, "", self.name, True) for number in selected]
        return OCRDocumentResult(results, self.name, True)


def build_ocr_provider(provider: str, fallback_enabled: bool) -> OCRProvider:
    # Concrete adapters are intentionally deferred until the provider protocol is validated.
    return StubOCRProvider(provider)
