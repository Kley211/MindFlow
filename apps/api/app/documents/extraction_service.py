import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from ..db.enums import DocumentJobStage, DocumentType
from ..db.models import Document
from ..ocr import OCRProvider, OCRProviderError
from ..storage import SecureFileStorage, StorageError
from .extraction_models import ExtractionMethod, ExtractionResult
from .pdf_extraction import PdfExtractor
from .processing_errors import ProcessingError, ProcessingErrorCode
from .text_cleaning import build_ordered_units, split_text_units

ProgressCallback = Callable[[DocumentJobStage, int, int, int, list[int]], None]


class DocumentExtractionService:
    def __init__(
        self,
        storage: SecureFileStorage,
        pdf_extractor: PdfExtractor,
        ocr: OCRProvider,
    ) -> None:
        self.storage = storage
        self.pdf_extractor = pdf_extractor
        self.ocr = ocr

    def extract(
        self, document: Document, progress: ProgressCallback | None = None
    ) -> ExtractionResult:
        with tempfile.TemporaryDirectory(prefix="mindflow-source-") as directory:
            source_path = Path(directory) / f"source.{document.document_type.value}"
            try:
                with (
                    self.storage.open(document.file_key) as source,
                    source_path.open("wb") as destination,
                ):
                    shutil.copyfileobj(source, destination)
            except (OSError, StorageError) as exc:
                raise ProcessingError(
                    ProcessingErrorCode.SOURCE_FILE_UNAVAILABLE,
                    "The source document is unavailable.",
                    retryable=True,
                ) from exc
            if document.document_type == DocumentType.PDF:
                return self._extract_pdf(source_path, progress)
            return self._extract_text(source_path, progress)

    def _extract_text(
        self, source_path: Path, progress: ProgressCallback | None
    ) -> ExtractionResult:
        try:
            value = source_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise ProcessingError(
                ProcessingErrorCode.SOURCE_FILE_UNAVAILABLE,
                "The text document could not be read.",
            ) from exc
        parts = split_text_units(value)
        units = build_ordered_units([(None, part, "text") for part in parts])
        if progress is not None:
            progress(DocumentJobStage.EXTRACTING, len(parts), len(units), 0, [])
        if not units:
            raise ProcessingError(
                ProcessingErrorCode.NO_EXTRACTABLE_TEXT,
                "The document contains no extractable text.",
            )
        return ExtractionResult(units, [])

    def _extract_pdf(
        self, source_path: Path, progress: ProgressCallback | None
    ) -> ExtractionResult:
        pages = self.pdf_extractor.classify(source_path)
        total = len(pages)
        values: list[tuple[int | None, str, ExtractionMethod]] = []
        failed_pages: list[int] = []
        succeeded = 0
        for page in pages:
            method: ExtractionMethod
            if page.use_native_text:
                text = page.native_text
                method = "native"
            else:
                if progress is not None:
                    progress(
                        DocumentJobStage.OCR,
                        total,
                        succeeded,
                        len(failed_pages),
                        failed_pages,
                    )
                try:
                    with self.pdf_extractor.render_page(
                        source_path, page.page_number
                    ) as image_path:
                        ocr_result = self.ocr.recognize(
                            image_path, pages=[page.page_number]
                        )
                except OCRProviderError as exc:
                    if exc.retryable:
                        try:
                            code = ProcessingErrorCode(exc.code)
                        except ValueError:
                            code = ProcessingErrorCode.OCR_PROVIDER_UNAVAILABLE
                        raise ProcessingError(
                            code,
                            "The OCR service is temporarily unavailable.",
                            retryable=True,
                        ) from exc
                    failed_pages.append(page.page_number)
                    self._report(progress, total, succeeded, failed_pages)
                    continue
                matching = [
                    item
                    for item in ocr_result.pages
                    if item.page_number == page.page_number
                ]
                if len(matching) != 1 or not matching[0].success:
                    failed_pages.append(page.page_number)
                    self._report(progress, total, succeeded, failed_pages)
                    continue
                text = matching[0].text
                method = "ocr"
            values.append((page.page_number, text, method))
            succeeded += 1
            self._report(progress, total, succeeded, failed_pages)
        units = build_ordered_units(values, keep_empty=True)
        if not any(unit.text for unit in units):
            raise ProcessingError(
                ProcessingErrorCode.NO_EXTRACTABLE_TEXT,
                "The document contains no extractable text.",
            )
        return ExtractionResult(units, failed_pages)

    @staticmethod
    def _report(
        progress: ProgressCallback | None,
        total: int,
        succeeded: int,
        failed_pages: list[int],
    ) -> None:
        if progress is not None:
            progress(
                DocumentJobStage.EXTRACTING,
                total,
                succeeded,
                len(failed_pages),
                list(failed_pages),
            )
