import io
from pathlib import Path

import pytest
from pypdf import PdfWriter

from apps.api.app.db.enums import DocumentType
from apps.api.app.documents.errors import DocumentApiError
from apps.api.app.documents.inspection import UploadInspectionService
from apps.api.app.storage import SecureFileStorage, StagedFile


def stage(tmp_path: Path, content: bytes) -> StagedFile:
    writer = SecureFileStorage(tmp_path).create_staging_writer(1024 * 1024)
    writer.write(content)
    return writer.finish()


def pdf_bytes(*, encrypted: bool = False) -> bytes:
    output = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    if encrypted:
        writer.encrypt("secret")
    writer.write(output)
    return output.getvalue()


def empty_pdf_bytes() -> bytes:
    output = io.BytesIO()
    PdfWriter().write(output)
    return output.getvalue()


@pytest.fixture
def inspector() -> UploadInspectionService:
    return UploadInspectionService(max_filename_bytes=255, chunk_bytes=7)


@pytest.mark.parametrize("filename", ["../a.txt", "a/b.txt", "a\\b.txt", "\x00.txt"])
def test_rejects_unsafe_filenames(
    tmp_path: Path, inspector: UploadInspectionService, filename: str
) -> None:
    staged = stage(tmp_path, b"content")
    with pytest.raises(DocumentApiError, match="filename") as raised:
        inspector.inspect(staged, filename, "text/plain")
    assert raised.value.code == "INVALID_FILENAME"


@pytest.mark.parametrize(
    ("filename", "mime_type", "content", "expected_type"),
    [
        ("source.txt", "text/plain", b"MindFlow", DocumentType.TEXT),
        ("source.md", "application/octet-stream", b"# MindFlow", DocumentType.MARKDOWN),
        ("source.markdown", "text/markdown", b"# MindFlow", DocumentType.MARKDOWN),
    ],
)
def test_accepts_utf8_text_types(
    tmp_path: Path,
    inspector: UploadInspectionService,
    filename: str,
    mime_type: str,
    content: bytes,
    expected_type: DocumentType,
) -> None:
    result = inspector.inspect(stage(tmp_path, content), filename, mime_type)
    assert result.document_type == expected_type


def test_accepts_utf8_bom_across_chunks(
    tmp_path: Path, inspector: UploadInspectionService
) -> None:
    result = inspector.inspect(
        stage(tmp_path, b"\xef\xbb\xbfMindFlow"), "source.txt", "text/plain"
    )
    assert result.document_type == DocumentType.TEXT


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"\xff\xfe", "INVALID_TEXT_ENCODING"),
        (b"text\x00binary", "BINARY_TEXT_FILE"),
        (b" \r\n\t", "UPLOAD_EMPTY"),
    ],
)
def test_rejects_invalid_text(
    tmp_path: Path,
    inspector: UploadInspectionService,
    content: bytes,
    code: str,
) -> None:
    with pytest.raises(DocumentApiError) as raised:
        inspector.inspect(stage(tmp_path, content), "source.txt", "text/plain")
    assert raised.value.code == code


def test_validates_pdf_structure_and_page_count(
    tmp_path: Path, inspector: UploadInspectionService
) -> None:
    result = inspector.inspect(
        stage(tmp_path, pdf_bytes()), "source.pdf", "application/pdf"
    )
    assert result.document_type == DocumentType.PDF
    assert result.page_count == 1


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"not a pdf", "INVALID_PDF"),
        (pdf_bytes(encrypted=True), "PDF_ENCRYPTED"),
        (empty_pdf_bytes(), "INVALID_PDF"),
    ],
)
def test_rejects_invalid_or_encrypted_pdf(
    tmp_path: Path,
    inspector: UploadInspectionService,
    content: bytes,
    code: str,
) -> None:
    with pytest.raises(DocumentApiError) as raised:
        inspector.inspect(stage(tmp_path, content), "source.pdf", "application/pdf")
    assert raised.value.code == code


def test_rejects_extension_and_mime_mismatch(
    tmp_path: Path, inspector: UploadInspectionService
) -> None:
    with pytest.raises(DocumentApiError) as raised:
        inspector.inspect(stage(tmp_path, b"text"), "source.txt", "application/pdf")
    assert raised.value.code == "MIME_TYPE_MISMATCH"
