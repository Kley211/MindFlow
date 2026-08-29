import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium  # type: ignore[import-untyped]

from .processing_errors import ProcessingError, ProcessingErrorCode


@dataclass(frozen=True)
class PdfClassification:
    page_number: int
    native_text: str
    use_native_text: bool


def native_text_is_usable(
    text: str,
    *,
    min_visible_chars: int,
    max_replacement_ratio: float,
    max_control_ratio: float,
) -> bool:
    visible = [char for char in text if not char.isspace()]
    if len(visible) < min_visible_chars:
        return False
    replacement_ratio = text.count("\ufffd") / max(len(text), 1)
    suspicious_controls = sum(
        1 for char in text if ord(char) < 32 and char not in "\n\r\t"
    )
    control_ratio = suspicious_controls / max(len(text), 1)
    return (
        replacement_ratio <= max_replacement_ratio
        and control_ratio <= max_control_ratio
    )


class PdfExtractor:
    def __init__(
        self,
        *,
        min_visible_chars: int,
        max_replacement_ratio: float,
        max_control_ratio: float,
        render_scale: float,
    ) -> None:
        self.min_visible_chars = min_visible_chars
        self.max_replacement_ratio = max_replacement_ratio
        self.max_control_ratio = max_control_ratio
        self.render_scale = render_scale

    def classify(self, path: Path) -> list[PdfClassification]:
        document = None
        try:
            document = pdfium.PdfDocument(path)
            classifications: list[PdfClassification] = []
            for index in range(len(document)):
                page = None
                text_page = None
                try:
                    page = document[index]
                    text_page = page.get_textpage()
                    text = text_page.get_text_bounded()
                    classifications.append(
                        PdfClassification(
                            page_number=index + 1,
                            native_text=text,
                            use_native_text=native_text_is_usable(
                                text,
                                min_visible_chars=self.min_visible_chars,
                                max_replacement_ratio=self.max_replacement_ratio,
                                max_control_ratio=self.max_control_ratio,
                            ),
                        )
                    )
                finally:
                    if text_page is not None:
                        text_page.close()
                    if page is not None:
                        page.close()
            return classifications
        except Exception as exc:
            raise ProcessingError(
                ProcessingErrorCode.PDF_EXTRACTION_FAILED,
                "The PDF could not be read.",
            ) from exc
        finally:
            if document is not None:
                document.close()

    @contextmanager
    def render_page(self, path: Path, page_number: int) -> Iterator[Path]:
        with tempfile.TemporaryDirectory(prefix="mindflow-page-") as directory:
            output = Path(directory) / "page.png"
            document = None
            page = None
            bitmap = None
            image = None
            try:
                document = pdfium.PdfDocument(path)
                page = document[page_number - 1]
                bitmap = page.render(scale=self.render_scale)
                image = bitmap.to_pil()
                image.save(output, format="PNG")
            except Exception as exc:
                raise ProcessingError(
                    ProcessingErrorCode.PDF_RENDER_FAILED,
                    "A PDF page could not be rendered.",
                ) from exc
            finally:
                if image is not None:
                    image.close()
                if bitmap is not None:
                    bitmap.close()
                if page is not None:
                    page.close()
                if document is not None:
                    document.close()
            yield output
