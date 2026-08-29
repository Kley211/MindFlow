import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

from apps.api.app.db.enums import DocumentType
from apps.api.app.db.models import Document
from apps.api.app.documents.extraction_service import DocumentExtractionService
from apps.api.app.documents.pdf_extraction import PdfClassification
from apps.api.app.documents.processing_errors import (
    ProcessingError,
    ProcessingErrorCode,
)
from apps.api.app.ocr import OCRDocumentResult, OCRPageResult
from apps.api.app.storage import SecureFileStorage


class FakePdfExtractor:
    def __init__(self, pages: list[PdfClassification]) -> None:
        self.pages = pages
        self.rendered: list[int] = []

    def classify(self, _path: Path) -> list[PdfClassification]:
        return self.pages

    @contextmanager
    def render_page(self, _path: Path, page_number: int):
        self.rendered.append(page_number)
        yield _path


class FakeOCR:
    name = "fake"

    def __init__(self, results: dict[int, str | None]) -> None:
        self.results = results
        self.calls: list[int] = []

    def probe(self) -> bool:
        return True

    def recognize(self, _document, pages=None) -> OCRDocumentResult:
        page = pages[0]
        self.calls.append(page)
        text = self.results[page]
        result = OCRPageResult(page, text or "", "fake", text is not None)
        return OCRDocumentResult([result], "fake", result.success)


def document(
    storage: SecureFileStorage, document_type: DocumentType, data: bytes
) -> Document:
    stored = storage.write([data])
    return Document(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        original_filename="source",
        mime_type="application/pdf"
        if document_type == DocumentType.PDF
        else "text/plain",
        document_type=document_type,
        file_size_bytes=len(data),
        page_count=3 if document_type == DocumentType.PDF else None,
        checksum=stored.checksum,
        file_key=stored.file_key,
    )


def test_mixed_pdf_only_sends_scanned_pages_to_ocr(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    pdf = FakePdfExtractor(
        [
            PdfClassification(1, "native page text", True),
            PdfClassification(2, "", False),
            PdfClassification(3, "native final text", True),
        ]
    )
    ocr = FakeOCR({2: "MindFlow OCR 408"})
    result = DocumentExtractionService(storage, pdf, ocr).extract(
        document(storage, DocumentType.PDF, b"pdf")
    )
    assert ocr.calls == [2]
    assert pdf.rendered == [2]
    assert [unit.extraction_method for unit in result.units] == [
        "native",
        "ocr",
        "native",
    ]


def test_partial_ocr_failure_keeps_order_without_fabricated_text(
    tmp_path: Path,
) -> None:
    storage = SecureFileStorage(tmp_path)
    pdf = FakePdfExtractor(
        [PdfClassification(1, "", False), PdfClassification(2, "usable", True)]
    )
    result = DocumentExtractionService(storage, pdf, FakeOCR({1: None})).extract(
        document(storage, DocumentType.PDF, b"pdf")
    )
    assert result.failed_pages == [1]
    assert [unit.page_number for unit in result.units] == [2]


def test_all_empty_text_document_fails_without_ocr(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    ocr = FakeOCR({})
    service = DocumentExtractionService(storage, FakePdfExtractor([]), ocr)
    with pytest.raises(ProcessingError) as caught:
        service.extract(document(storage, DocumentType.TEXT, b" \n\n"))
    assert caught.value.code == ProcessingErrorCode.NO_EXTRACTABLE_TEXT
    assert ocr.calls == []


@pytest.mark.skipif(os.name == "nt", reason="Linux symlink security contract")
def test_source_symlink_is_rejected(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path / "storage")
    value = document(storage, DocumentType.TEXT, b"MindFlow")
    stored_path = storage.path_for(value.file_key)
    stored_path.unlink()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    stored_path.symlink_to(outside)
    service = DocumentExtractionService(storage, FakePdfExtractor([]), FakeOCR({}))
    with pytest.raises(ProcessingError) as caught:
        service.extract(value)
    assert caught.value.code == ProcessingErrorCode.SOURCE_FILE_UNAVAILABLE
