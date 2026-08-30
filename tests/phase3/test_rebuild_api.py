import threading
import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.enums import DocumentJobStatus, DocumentProcessingStatus
from apps.api.app.db.models import Document, DocumentJob
from apps.api.app.documents.rebuild_service import (
    DocumentRebuildService,
    RebuildDisposition,
)


def documents_url(project_id: uuid.UUID) -> str:
    return f"/api/v1/projects/{project_id}/documents"


def upload(client: TestClient, project_id: uuid.UUID):
    return client.post(
        documents_url(project_id),
        files={"file": ("source.txt", b"MindFlow Phase3", "text/plain")},
    )


def create_test_project(client: TestClient) -> uuid.UUID:
    response = client.post("/api/v1/projects", json={"name": "Test project"})
    assert response.status_code == 201
    return uuid.UUID(response.json()["id"])


def test_rebuild_queues_and_reuses_active_job(client: TestClient) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id).json()
    document_id = created["document"]["id"]
    response = client.post(f"{documents_url(project_id)}/{document_id}/rebuild")
    assert response.status_code == 202
    assert response.json()["disposition"] == "active_reused"
    assert response.json()["job"]["current_stage"] == "queued"
    assert response.json()["job"]["progress"]["processed_units"] == 0
    assert "file_key" not in response.text


def test_rebuild_completed_document_creates_new_job(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id).json()
    document_id = uuid.UUID(created["document"]["id"])
    job_id = uuid.UUID(created["job"]["id"])
    with session_factory.begin() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, job_id)
        document.processing_status = DocumentProcessingStatus.COMPLETED
        job.status = DocumentJobStatus.COMPLETED
        job.finished_at = datetime.now(UTC)
    response = client.post(f"{documents_url(project_id)}/{document_id}/rebuild")
    assert response.status_code == 202
    assert response.json()["disposition"] == "queued"
    assert response.json()["job"]["id"] != str(job_id)


def test_rebuild_is_project_scoped(client: TestClient) -> None:
    owner = create_test_project(client)
    stranger = uuid.uuid4()
    document_id = upload(client, owner).json()["document"]["id"]
    response = client.post(f"{documents_url(stranger)}/{document_id}/rebuild")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_concurrent_rebuild_reuses_the_winning_job(
    client: TestClient, session_factory: sessionmaker[Session], uow_factory
) -> None:
    project_id = create_test_project(client)
    created = upload(client, project_id).json()
    document_id = uuid.UUID(created["document"]["id"])
    job_id = uuid.UUID(created["job"]["id"])
    with session_factory.begin() as session:
        document = session.get_one(Document, document_id)
        job = session.get_one(DocumentJob, job_id)
        document.processing_status = DocumentProcessingStatus.COMPLETED
        job.status = DocumentJobStatus.COMPLETED
        job.finished_at = datetime.now(UTC)

    service = DocumentRebuildService(uow_factory, 3)
    barrier = threading.Barrier(2)
    dispositions: list[RebuildDisposition] = []
    errors: list[BaseException] = []

    def rebuild() -> None:
        try:
            barrier.wait()
            dispositions.append(service.rebuild(project_id, document_id).disposition)
        except Exception as exc:  # noqa: BLE001 - propagate thread failures.
            errors.append(exc)

    threads = [threading.Thread(target=rebuild) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert sorted(disposition.value for disposition in dispositions) == [
        "active_reused",
        "queued",
    ]
