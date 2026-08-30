import uuid

from fastapi.testclient import TestClient


def test_project_crud_uses_server_state(client: TestClient) -> None:
    created = client.post(
        "/api/v1/projects", json={"name": "  Research  ", "description": " Papers "}
    )
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "Research"
    assert project["description"] == "Papers"
    assert project["status"] == "active"

    project_id = project["id"]
    listed = client.get("/api/v1/projects")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [project_id]

    renamed = client.put(
        f"/api/v1/projects/{project_id}",
        json={"name": "Updated", "description": None},
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Updated"
    assert client.get(f"/api/v1/projects/{project_id}").json()["name"] == "Updated"


def test_unknown_project_is_rejected_across_scoped_apis(client: TestClient) -> None:
    project_id = uuid.uuid4()
    assert client.get(f"/api/v1/projects/{project_id}").status_code == 404
    assert client.get(f"/api/v1/projects/{project_id}/documents").status_code == 404
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/chat/sessions", json={"title": "Test"}
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/projects/{project_id}/chat/notes").status_code == 404


def test_project_delete_is_idempotent(client: TestClient) -> None:
    project_id = client.post("/api/v1/projects", json={"name": "Delete me"}).json()[
        "id"
    ]
    assert client.delete(f"/api/v1/projects/{project_id}").status_code == 204
    assert client.delete(f"/api/v1/projects/{project_id}").status_code == 204
    assert client.get(f"/api/v1/projects/{project_id}").status_code == 404
