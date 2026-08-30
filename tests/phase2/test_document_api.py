import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.enums import DocumentJobStatus, DocumentProcessingStatus
from apps.api.app.db.models import Document, DocumentJob
from apps.api.app.storage import SecureFileStorage


def documents_url(project_id: uuid.UUID) -> str:
    return f"/api/v1/projects/{project_id}/documents"


def create_test_project(client: TestClient) -> uuid.UUID:
    response = client.post("/api/v1/projects", json={"name": "Test project"})
    assert response.status_code == 201
    return uuid.UUID(response.json()["id"])


def upload(
    client: TestClient,
    project_id: uuid.UUID,
    content: bytes = b"MindFlow",
    filename: str = "source.txt",
    mime_type: str = "text/plain",
):
    return client.post(
        documents_url(project_id), files={"file": (filename, content, mime_type)}
    )


def test_upload_creates_document_and_pending_job_atomically(
    client: TestClient,
) -> None:
    project_id = create_test_project(client)
    response = upload(client, project_id)
    assert response.status_code == 202
    payload = response.json()
    assert payload["disposition"] == "created"
    assert payload["document"]["project_id"] == str(project_id)
    assert payload["document"]["processing_status"] == "uploaded"
    assert payload["job"]["status"] == "Pending"
    serialized = response.text
    assert "file_key" not in serialized
    assert "checksum" not in serialized
    assert "/data/" not in serialized


def test_upload_rejects_missing_multiple_and_unsupported_files(
    client: TestClient,
) -> None:
    project_id = create_test_project(client)
    missing = client.post(documents_url(project_id), files={})
    assert missing.status_code == 415

    multiple = client.post(
        documents_url(project_id),
        files=[
            ("file", ("a.txt", b"a", "text/plain")),
            ("file", ("b.txt", b"b", "text/plain")),
        ],
    )
    assert multiple.status_code == 400
    assert multiple.json()["error"]["code"] == "MULTIPLE_FILES_NOT_ALLOWED"

    unsupported = upload(client, project_id, b"data", "source.docx", "application/zip")
    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_duplicate_active_completed_requeued_and_conflict_states(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id).json()
    document_id = uuid.UUID(created["document"]["id"])
    job_id = uuid.UUID(created["job"]["id"])

    active = upload(client, project_id)
    assert active.status_code == 202
    assert active.json()["disposition"] == "active_reused"
    assert active.json()["job"]["id"] == str(job_id)

    with session_factory.begin() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, job_id)
        document.processing_status = DocumentProcessingStatus.COMPLETED
        job.status = DocumentJobStatus.COMPLETED
        job.finished_at = datetime.now(UTC)
    completed = upload(client, project_id)
    assert completed.status_code == 200
    assert completed.json()["disposition"] == "completed_reused"
    assert completed.json()["job"] is None

    with session_factory.begin() as session:
        document = session.get_one(Document, document_id)
        document.processing_status = DocumentProcessingStatus.FAILED
    requeued = upload(client, project_id)
    assert requeued.status_code == 202
    assert requeued.json()["disposition"] == "requeued"
    assert requeued.json()["job"]["id"] != str(job_id)

    new_job_id = uuid.UUID(requeued.json()["job"]["id"])
    with session_factory.begin() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, new_job_id)
        document.processing_status = DocumentProcessingStatus.PROCESSING
        job.status = DocumentJobStatus.FAILED
        job.finished_at = datetime.now(UTC)
        job.error_message = "failed"
    conflict = upload(client, project_id)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "DOCUMENT_STATE_CONFLICT"


def test_deleted_document_does_not_block_fresh_upload(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    project_id = create_test_project(client)
    first = upload(client, project_id).json()
    with session_factory.begin() as session:
        document = session.get_one(Document, uuid.UUID(first["document"]["id"]))
        document.processing_status = DocumentProcessingStatus.DELETED
    second = upload(client, project_id)
    assert second.status_code == 202
    assert second.json()["disposition"] == "created"
    assert second.json()["document"]["id"] != first["document"]["id"]


def test_delete_hides_document_stops_job_and_allows_reupload(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id, b"delete me", "source.txt").json()
    document_id = uuid.UUID(created["document"]["id"])
    job_id = uuid.UUID(created["job"]["id"])

    response = client.delete(f"{documents_url(project_id)}/{document_id}")
    assert response.status_code == 204
    assert client.get(documents_url(project_id)).json()["total"] == 0
    assert client.get(f"{documents_url(project_id)}/{document_id}").status_code == 404
    assert (
        client.get(f"{documents_url(project_id)}/{document_id}/content").status_code
        == 404
    )

    with session_factory() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, job_id)
        assert document.processing_status == DocumentProcessingStatus.DELETED
        assert job.status == DocumentJobStatus.FAILED
        assert job.error_code == "DOCUMENT_DELETED"

    replacement = upload(client, project_id, b"delete me", "source.txt")
    assert replacement.status_code == 202
    assert replacement.json()["document"]["id"] != str(document_id)


def test_list_detail_and_content_are_project_scoped(client: TestClient) -> None:
    owner = create_test_project(client)
    stranger = create_test_project(client)
    created = upload(client, owner, b"0123456789", "资料.txt").json()
    document_id = created["document"]["id"]

    listing = client.get(documents_url(owner))
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["active_job"]["status"] == "Pending"

    detail = client.get(f"{documents_url(owner)}/{document_id}")
    assert detail.status_code == 200
    assert detail.json()["active_job"]["id"] == created["job"]["id"]
    assert detail.json()["latest_job"]["id"] == created["job"]["id"]

    full = client.get(f"{documents_url(owner)}/{document_id}/content")
    assert full.status_code == 200
    assert full.content == b"0123456789"
    assert full.headers["accept-ranges"] == "bytes"
    assert "filename*=UTF-8''" in full.headers["content-disposition"]

    partial = client.get(
        f"{documents_url(owner)}/{document_id}/content", headers={"Range": "bytes=2-5"}
    )
    assert partial.status_code == 206
    assert partial.content == b"2345"
    assert partial.headers["content-range"] == "bytes 2-5/10"

    invalid_range = client.get(
        f"{documents_url(owner)}/{document_id}/content",
        headers={"Range": "bytes=20-"},
    )
    assert invalid_range.status_code == 416
    assert invalid_range.headers["content-range"] == "bytes */10"

    for suffix in ("", "/content"):
        hidden = client.get(f"{documents_url(stranger)}/{document_id}{suffix}")
        assert hidden.status_code == 404


def test_missing_physical_file_returns_service_unavailable(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage_root: Path,
) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id).json()
    document_id = uuid.UUID(created["document"]["id"])
    with session_factory() as session:
        document = session.get_one(Document, document_id)
        SecureFileStorage(storage_root).delete(document.file_key)
    response = client.get(f"{documents_url(project_id)}/{document_id}/content")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DOCUMENT_FILE_UNAVAILABLE"


@pytest.mark.skipif(os.name == "nt", reason="Linux symlink security contract")
def test_symlinked_physical_file_returns_service_unavailable(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage_root: Path,
    tmp_path: Path,
) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id).json()
    document_id = uuid.UUID(created["document"]["id"])
    storage = SecureFileStorage(storage_root)
    with session_factory() as session:
        document = session.get_one(Document, document_id)
        stored_path = storage.path_for(document.file_key)
    stored_path.unlink()
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"outside")
    stored_path.symlink_to(outside)

    response = client.get(f"{documents_url(project_id)}/{document_id}/content")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DOCUMENT_FILE_UNAVAILABLE"


def test_invalid_project_identifier_uses_stable_error_contract(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/projects/not-a-uuid/documents")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
