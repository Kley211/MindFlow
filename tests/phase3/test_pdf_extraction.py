from pathlib import Path

import pytest

from apps.api.app.documents import pdf_extraction
from apps.api.app.documents.pdf_extraction import PdfExtractor, native_text_is_usable
from apps.api.app.documents.processing_errors import (
    ProcessingError,
    ProcessingErrorCode,
)


def test_native_text_quality_thresholds() -> None:
    assert native_text_is_usable(
        "MindFlow native text is clearly usable.",
        min_visible_chars=20,
        max_replacement_ratio=0.1,
        max_control_ratio=0.01,
    )
    assert not native_text_is_usable(
        "scan",
        min_visible_chars=20,
        max_replacement_ratio=0.1,
        max_control_ratio=0.01,
    )


def test_renderer_cleans_temporary_files_after_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pdf_extraction.pdfium,
        "PdfDocument",
        lambda _path: (_ for _ in ()).throw(RuntimeError("render failed")),
    )
    real_temporary_directory = pdf_extraction.tempfile.TemporaryDirectory
    monkeypatch.setattr(
        pdf_extraction.tempfile,
        "TemporaryDirectory",
        lambda **kwargs: real_temporary_directory(dir=tmp_path, **kwargs),
    )
    extractor = PdfExtractor(
        min_visible_chars=20,
        max_replacement_ratio=0.1,
        max_control_ratio=0.01,
        render_scale=2,
    )
    with (
        pytest.raises(ProcessingError) as caught,
        extractor.render_page(tmp_path / "source.pdf", 1),
    ):
        pass
    assert getattr(caught.value, "code", None) == ProcessingErrorCode.PDF_RENDER_FAILED
    assert list(tmp_path.iterdir()) == []
    assert not native_text_is_usable(
        "MindFlow replacement \ufffd \ufffd text",
        min_visible_chars=10,
        max_replacement_ratio=0.01,
        max_control_ratio=0.01,
    )
