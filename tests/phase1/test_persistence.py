import io
import threading
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from apps.api.app.db.enums import DocumentJobStatus, DocumentType
from apps.api.app.db.models import DocumentJob
from apps.api.app.services import (
    DocumentFileService,
    DocumentRegistration,
    DocumentRegistrationService,
    FileOwnershipError,
    StoredDocumentRegistrationService,
)
from apps.api.app.storage import SecureFileStorage, StoredFile


def registration(service: DocumentRegistrationService, project_id: uuid.UUID, key: str):
    return service.register(
        project_id=project_id,
        original_filename="sample.txt",
        mime_type="text/plain",
        document_type=DocumentType.TEXT,
        stored_file=StoredFile(key, "a" * 64, 7),
    )


def test_registration_is_idempotent_per_project(uow_factory, project_factory) -> None:
    service = DocumentRegistrationService(uow_factory)
    project_id = project_factory()
    first = registration(service, project_id, "1" * 32)
    second = registration(service, project_id, "2" * 32)
    assert first.created is True
    assert second.created is False
    assert second.document.id == first.document.id


def test_concurrent_registration_returns_one_document(
    uow_factory, project_factory
) -> None:
    project_id = project_factory()
    barrier = threading.Barrier(2)
    results = []

    def register(index: int) -> None:
        barrier.wait()
        results.append(
            registration(
                DocumentRegistrationService(uow_factory), project_id, str(index) * 32
            )
        )

    threads = [threading.Thread(target=register, args=(index,)) for index in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({result.document.id for result in results}) == 1
    assert sum(result.created for result in results) == 1


def test_uow_rolls_back_uncommitted_data(uow_factory, project_factory) -> None:
    project_id = project_factory()
    with uow_factory() as uow:
        uow.session.execute(
            text(
                "INSERT INTO documents (id, project_id, original_filename, mime_type, document_type, "
                "file_size_bytes, checksum, file_key) VALUES (:id, :project, 'x', 'text/plain', "
                "'text', 1, :checksum, :file_key)"
            ),
            {
                "id": uuid.uuid4(),
                "project": project_id,
                "checksum": "b" * 64,
                "file_key": "b" * 32,
            },
        )
    with uow_factory() as uow:
        assert uow.documents.list_for_project(project_id) == []


def test_job_expected_state_transition(uow_factory, project_factory) -> None:
    document = registration(
        DocumentRegistrationService(uow_factory), project_factory(), "3" * 32
    ).document
    with uow_factory() as uow:
        job = uow.document_jobs.add(DocumentJob(document_id=document.id))
        uow.commit()
        assert uow.document_jobs.transition(
            job.id,
            DocumentJobStatus.PENDING,
            DocumentJobStatus.PROCESSING,
            started_at=datetime.now(UTC),
            attempt_count=1,
        )
        assert not uow.document_jobs.transition(
            job.id, DocumentJobStatus.PENDING, DocumentJobStatus.PROCESSING
        )
        uow.commit()


def test_database_constraints_reject_bad_checksum(uow_factory, project_factory) -> None:
    project_id = project_factory()
    with pytest.raises(IntegrityError), uow_factory() as uow:
        uow.session.execute(
            text(
                "INSERT INTO documents (id, project_id, original_filename, mime_type, document_type, "
                "file_size_bytes, checksum, file_key) VALUES (:id, :project, 'x', 'text/plain', "
                "'text', 1, 'bad', :file_key)"
            ),
            {"id": uuid.uuid4(), "project": project_id, "file_key": "4" * 32},
        )
        uow.commit()


def test_stored_registration_compensates_duplicate(
    tmp_path, uow_factory, project_factory
) -> None:
    storage = SecureFileStorage(tmp_path)
    service = StoredDocumentRegistrationService(
        storage, DocumentRegistrationService(uow_factory)
    )
    project_id = project_factory()
    first = service.register(
        io.BytesIO(b"same"),
        project_id=project_id,
        original_filename="one.txt",
        mime_type="text/plain",
        document_type=DocumentType.TEXT,
    )
    second = service.register(
        io.BytesIO(b"same"),
        project_id=project_id,
        original_filename="two.txt",
        mime_type="text/plain",
        document_type=DocumentType.TEXT,
    )
    assert second.document.id == first.document.id
    assert list(storage.list_file_keys()) == [first.document.file_key]


def test_cross_project_file_access_is_denied(
    tmp_path, uow_factory, project_factory
) -> None:
    storage = SecureFileStorage(tmp_path)
    service = StoredDocumentRegistrationService(
        storage, DocumentRegistrationService(uow_factory)
    )
    owner = project_factory()
    document = service.register(
        io.BytesIO(b"private"),
        project_id=owner,
        original_filename="private.txt",
        mime_type="text/plain",
        document_type=DocumentType.TEXT,
    ).document
    files = DocumentFileService(storage, uow_factory)
    with pytest.raises(FileOwnershipError):
        files.open_owned_file(uuid.uuid4(), document.file_key)


def test_database_failure_removes_published_file(tmp_path) -> None:
    storage = SecureFileStorage(tmp_path)

    class FailedRegistrations:
        def register(self, **_metadata) -> DocumentRegistration:
            raise RuntimeError("database unavailable")

        def owns_file_key(self, _file_key: str) -> bool:
            return False

    service = StoredDocumentRegistrationService(storage, FailedRegistrations())  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="database unavailable"):
        service.register(
            io.BytesIO(b"temporary"),
            project_id=uuid.uuid4(),
            original_filename="temporary.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
        )
    assert list(storage.list_file_keys()) == []


def test_unknown_commit_outcome_preserves_file_for_orphan_scan(tmp_path) -> None:
    storage = SecureFileStorage(tmp_path)

    class UnknownRegistrations:
        def register(self, **_metadata) -> DocumentRegistration:
            raise RuntimeError("commit result unknown")

        def owns_file_key(self, _file_key: str) -> bool:
            raise SQLAlchemyError("database unavailable")

    service = StoredDocumentRegistrationService(
        storage,
        UnknownRegistrations(),  # type: ignore[arg-type]
    )
    with pytest.raises(RuntimeError, match="commit result unknown"):
        service.register(
            io.BytesIO(b"preserve"),
            project_id=uuid.uuid4(),
            original_filename="preserve.txt",
            mime_type="text/plain",
            document_type=DocumentType.TEXT,
        )
    assert len(list(storage.list_file_keys())) == 1
