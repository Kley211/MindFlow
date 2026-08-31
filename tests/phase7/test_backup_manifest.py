import json
from pathlib import Path

import pytest

from apps.api.app.ops.backup_manifest import (
    REQUIRED_ARTIFACTS,
    BackupManifestError,
    BackupSource,
    create_manifest,
    validate_manifest,
)


def seed_artifacts(root: Path) -> None:
    for index, name in enumerate(REQUIRED_ARTIFACTS):
        (root / name).write_bytes(f"artifact-{index}".encode())


def source() -> BackupSource:
    return BackupSource(
        "2.0.0-beta.2",
        "sha256:api-image",
        "0013",
        "phase4-index-v1",
        "mindflow_chunks",
        "abc123",
        "mindflow",
    )


def test_manifest_create_and_verify(tmp_path: Path) -> None:
    seed_artifacts(tmp_path)

    manifest = create_manifest(tmp_path, "backup-1", source())
    payload = validate_manifest(manifest)

    assert payload["backup_id"] == "backup-1"
    assert {item["name"] for item in payload["artifacts"]} == set(REQUIRED_ARTIFACTS)


def test_manifest_rejects_tampered_artifact(tmp_path: Path) -> None:
    seed_artifacts(tmp_path)
    manifest = create_manifest(tmp_path, "backup-1", source())
    (tmp_path / "postgres.dump").write_bytes(b"tampered")

    with pytest.raises(BackupManifestError, match="size changed|checksum changed"):
        validate_manifest(manifest)


def test_manifest_rejects_unsafe_or_missing_artifacts(tmp_path: Path) -> None:
    seed_artifacts(tmp_path)
    manifest = create_manifest(tmp_path, "backup-1", source())
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["artifacts"][0]["name"] = "../postgres.dump"
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(BackupManifestError, match="unsafe"):
        validate_manifest(manifest)

    (tmp_path / "manifest.json").unlink()
    (tmp_path / "chroma.tar.gz").unlink()
    with pytest.raises(BackupManifestError, match="required backup artifact"):
        create_manifest(tmp_path, "backup-2", source())
