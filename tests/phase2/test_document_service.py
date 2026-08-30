import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pypdf import PdfWriter
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from apps.api.app.db.models import Document, DocumentJob
from apps.api.app.db.repositories import DocumentJobRepository
from apps.api.app.documents.errors import DocumentApiError
from apps.api.app.documents.inspection import UploadInspectionService
from apps.api.app.documents.multipart import IncomingUpload
from apps.api.app.documents.service import (
    DocumentUploadService,
    ProjectLimits,
    UploadDisposition,
)
from apps.api.app.storage import SecureFileStorage


def make_upload(
    storage: SecureFileStorage,
    content: bytes,
    filename: str = "source.txt",
    mime_type: str = "text/plain",
) -> IncomingUpload:
    writer = storage.create_staging_writer(1024 * 1024)
    writer.write(content)
    return IncomingUpload(filename, mime_type, writer.finish())


def make_service(storage: SecureFileStorage, uow_factory, limits: ProjectLimits):
    return DocumentUploadService(
        storage,
        UploadInspectionService(max_filename_bytes=255, chunk_bytes=4096),
        uow_factory,
        limits,
    )


def pdf_bytes(pages: int) -> bytes:
    output = io.BytesIO()
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    writer.write(output)
    return output.getvalue()


def test_exact_byte_and_page_limits_are_accepted_and_overage_is_rejected(
    tmp_path: Path, uow_factory, project_factory
) -> None:
    storage = SecureFileStorage(tmp_path)
    project_id = project_factory()
    service = make_service(storage, uow_factory, ProjectLimits(10, 8, 10))
    result = service.upload(project_id, make_upload(storage, b"12345678"))
    assert result.disposition == UploadDisposition.CREATED
    with pytest.raises(DocumentApiError) as byte_error:
        service.upload(project_id, make_upload(storage, b"x", "other.txt"))
    assert byte_error.value.code == "PROJECT_BYTE_LIMIT_EXCEEDED"

    pdf_project = project_factory()
    page_service = make_service(storage, uow_factory, ProjectLimits(10, 1024 * 1024, 2))
    page_service.upload(
        pdf_project,
        make_upload(storage, pdf_bytes(2), "two.pdf", "application/pdf"),
    )
    with pytest.raises(DocumentApiError) as page_error:
        page_service.upload(
            pdf_project,
            make_upload(storage, pdf_bytes(1), "one.pdf", "application/pdf"),
        )
    assert page_error.value.code == "PROJECT_PAGE_LIMIT_EXCEEDED"


@pytest.mark.parametrize(
    ("usage", "incoming", "code"),
    [
        ((20, 0, 0), (1, 0), "PROJECT_FILE_LIMIT_EXCEEDED"),
        (
            (19, 1024 * 1024 * 1024, 0),
            (1, 0),
            "PROJECT_BYTE_LIMIT_EXCEEDED",
        ),
        ((19, 0, 2000), (1, 1), "PROJECT_PAGE_LIMIT_EXCEEDED"),
    ],
)
def test_default_project_quota_overage_boundaries(
    tmp_path: Path, uow_factory, usage, incoming, code: str
) -> None:
    service = make_service(
        SecureFileStorage(tmp_path),
        uow_factory,
        ProjectLimits(20, 1024 * 1024 * 1024, 2000),
    )
    with pytest.raises(DocumentApiError) as raised:
        service._validate_quota(*usage, *incoming)
    assert raised.value.code == code


def test_default_project_quota_exact_boundaries_are_allowed(
    tmp_path: Path, uow_factory
) -> None:
    service = make_service(
        SecureFileStorage(tmp_path),
        uow_factory,
        ProjectLimits(20, 1024 * 1024 * 1024, 2000),
    )
    service._validate_quota(
        19,
        1024 * 1024 * 1024 - 1,
        1999,
        1,
        1,
    )


def test_project_advisory_lock_serializes_concurrent_quota_checks(
    tmp_path: Path, uow_factory, project_factory
) -> None:
    storage = SecureFileStorage(tmp_path)
    service = make_service(storage, uow_factory, ProjectLimits(1, 1024, 10))
    project_id = project_factory()
    uploads = [
        make_upload(storage, b"first", "first.txt"),
        make_upload(storage, b"second", "second.txt"),
    ]

    def execute(incoming: IncomingUpload):
        try:
            return service.upload(project_id, incoming).disposition
        except DocumentApiError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(execute, uploads))
    assert outcomes.count(UploadDisposition.CREATED) == 1
    assert outcomes.count("PROJECT_FILE_LIMIT_EXCEEDED") == 1
    with uow_factory() as uow:
        assert uow.documents.project_usage(project_id).file_count == 1


def test_document_and_job_failure_rolls_back_and_removes_published_file(
    tmp_path: Path, uow_factory, project_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = SecureFileStorage(tmp_path)
    service = make_service(storage, uow_factory, ProjectLimits(10, 1024, 10))

    def fail_add(_repository, _entity):
        raise RuntimeError("job insert failed")

    monkeypatch.setattr(DocumentJobRepository, "add", fail_add)
    with pytest.raises(RuntimeError, match="job insert failed"):
        service.upload(project_factory(), make_upload(storage, b"content"))
    assert list(storage.list_file_keys()) == []
    with uow_factory() as uow:
        assert uow.session.scalar(select(func.count(Document.id))) == 0
        assert uow.session.scalar(select(func.count(DocumentJob.id))) == 0


def test_unknown_commit_outcome_preserves_published_file(
    tmp_path: Path, uow_factory, project_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = SecureFileStorage(tmp_path)
    calls = 0

    def uncertain_factory():
        nonlocal calls
        calls += 1
        if calls > 1:
            raise SQLAlchemyError("database outcome unknown")
        return uow_factory()

    service = make_service(storage, uncertain_factory, ProjectLimits(10, 1024, 10))

    def fail_add(_repository, _entity):
        raise RuntimeError("connection lost")

    monkeypatch.setattr(DocumentJobRepository, "add", fail_add)
    with pytest.raises(RuntimeError, match="connection lost"):
        service.upload(project_factory(), make_upload(storage, b"content"))
    assert len(list(storage.list_file_keys())) == 1
