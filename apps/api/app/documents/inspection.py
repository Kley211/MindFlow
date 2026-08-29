import codecs
import unicodedata
from dataclasses import dataclass
from pathlib import PurePath
from typing import ClassVar

from pypdf import PdfReader

from ..db.enums import DocumentType
from ..storage import StagedFile
from .errors import DocumentApiError


@dataclass(frozen=True)
class InspectedUpload:
    original_filename: str
    mime_type: str
    document_type: DocumentType
    page_count: int | None


class UploadInspectionService:
    PDF_MIMES: ClassVar[frozenset[str]] = frozenset(
        {"application/pdf", "application/octet-stream"}
    )
    MARKDOWN_MIMES: ClassVar[frozenset[str]] = frozenset(
        {
            "text/markdown",
            "text/plain",
            "application/octet-stream",
        }
    )
    TEXT_MIMES: ClassVar[frozenset[str]] = frozenset(
        {"text/plain", "application/octet-stream"}
    )

    def __init__(self, max_filename_bytes: int, chunk_bytes: int) -> None:
        self.max_filename_bytes = max_filename_bytes
        self.chunk_bytes = chunk_bytes

    def inspect(
        self, staged_file: StagedFile, filename: str, declared_mime_type: str
    ) -> InspectedUpload:
        safe_name = self._validate_filename(filename)
        if staged_file.size_bytes == 0:
            raise DocumentApiError(400, "UPLOAD_EMPTY", "The uploaded file is empty.")
        suffix = PurePath(safe_name).suffix.lower()
        declared_mime = declared_mime_type.split(";", 1)[0].strip().lower()
        declared_mime = declared_mime or "application/octet-stream"
        if suffix == ".pdf":
            self._validate_mime(declared_mime, self.PDF_MIMES)
            page_count = self._inspect_pdf(staged_file)
            return InspectedUpload(
                safe_name, "application/pdf", DocumentType.PDF, page_count
            )
        if suffix in {".md", ".markdown"}:
            self._validate_mime(declared_mime, self.MARKDOWN_MIMES)
            self._inspect_text(staged_file)
            return InspectedUpload(
                safe_name, "text/markdown", DocumentType.MARKDOWN, None
            )
        if suffix == ".txt":
            self._validate_mime(declared_mime, self.TEXT_MIMES)
            self._inspect_text(staged_file)
            return InspectedUpload(safe_name, "text/plain", DocumentType.TEXT, None)
        raise DocumentApiError(
            415,
            "UNSUPPORTED_FILE_TYPE",
            "Only PDF, Markdown, and TXT files are supported.",
        )

    def _validate_filename(self, filename: str) -> str:
        normalized = unicodedata.normalize("NFC", filename).strip()
        if (
            not normalized
            or normalized in {".", ".."}
            or "/" in normalized
            or "\\" in normalized
            or any(unicodedata.category(char).startswith("C") for char in normalized)
            or len(normalized.encode("utf-8")) > self.max_filename_bytes
        ):
            raise DocumentApiError(
                400, "INVALID_FILENAME", "The uploaded filename is invalid."
            )
        return normalized

    @staticmethod
    def _validate_mime(declared: str, allowed: frozenset[str]) -> None:
        if declared not in allowed:
            raise DocumentApiError(
                415,
                "MIME_TYPE_MISMATCH",
                "The declared content type does not match the file.",
            )

    @staticmethod
    def _inspect_pdf(staged_file: StagedFile) -> int:
        try:
            with staged_file.open() as source:
                if source.read(5) != b"%PDF-":
                    raise DocumentApiError(
                        422, "INVALID_PDF", "The uploaded PDF is invalid."
                    )
                source.seek(0)
                reader = PdfReader(source, strict=True)
                if reader.is_encrypted:
                    raise DocumentApiError(
                        422,
                        "PDF_ENCRYPTED",
                        "Encrypted PDF files are not supported.",
                    )
                page_count = len(reader.pages)
        except DocumentApiError:
            raise
        except Exception as exc:
            raise DocumentApiError(
                422, "INVALID_PDF", "The uploaded PDF is invalid."
            ) from exc
        if page_count < 1:
            raise DocumentApiError(422, "INVALID_PDF", "The PDF has no pages.")
        return page_count

    def _inspect_text(self, staged_file: StagedFile) -> None:
        decoder = codecs.getincrementaldecoder("utf-8-sig")("strict")
        total_characters = 0
        visible_characters = 0
        suspicious_controls = 0
        try:
            with staged_file.open() as source:
                while chunk := source.read(self.chunk_bytes):
                    if b"\x00" in chunk:
                        raise DocumentApiError(
                            422,
                            "BINARY_TEXT_FILE",
                            "The text file contains binary data.",
                        )
                    text = decoder.decode(chunk)
                    total_characters, visible_characters, suspicious_controls = (
                        self._count_text(
                            text,
                            total_characters,
                            visible_characters,
                            suspicious_controls,
                        )
                    )
                tail = decoder.decode(b"", final=True)
                total_characters, visible_characters, suspicious_controls = (
                    self._count_text(
                        tail,
                        total_characters,
                        visible_characters,
                        suspicious_controls,
                    )
                )
        except DocumentApiError:
            raise
        except UnicodeDecodeError as exc:
            raise DocumentApiError(
                422,
                "INVALID_TEXT_ENCODING",
                "Text files must use UTF-8 encoding.",
            ) from exc
        if visible_characters == 0:
            raise DocumentApiError(400, "UPLOAD_EMPTY", "The text file is empty.")
        if suspicious_controls > max(1, total_characters // 100):
            raise DocumentApiError(
                422,
                "BINARY_TEXT_FILE",
                "The text file contains binary data.",
            )

    @staticmethod
    def _count_text(
        text: str, total: int, visible: int, suspicious: int
    ) -> tuple[int, int, int]:
        for char in text:
            total += 1
            if not char.isspace():
                visible += 1
            if unicodedata.category(char) == "Cc" and char not in "\t\r\n":
                suspicious += 1
        return total, visible, suspicious
