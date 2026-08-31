import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKUP_SCHEMA_VERSION = 1
REQUIRED_ARTIFACTS = (
    "postgres.dump",
    "chroma.tar.gz",
    "file-storage.tar.gz",
)
SAFE_ARTIFACT_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]*$")


class BackupManifestError(ValueError):
    pass


@dataclass(frozen=True)
class BackupArtifact:
    name: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class BackupSource:
    app_version: str
    api_image: str
    migration_version: str
    index_version: str
    chroma_collection: str
    git_commit: str
    compose_project: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def create_manifest(backup_dir: Path, backup_id: str, source: BackupSource) -> Path:
    backup_dir = backup_dir.resolve()
    if not backup_id.strip():
        raise BackupManifestError("backup_id must not be empty")
    _validate_source(source)
    artifacts = []
    for name in REQUIRED_ARTIFACTS:
        path = backup_dir / name
        if not path.is_file():
            raise BackupManifestError(f"required backup artifact is missing: {name}")
        artifacts.append(BackupArtifact(name, path.stat().st_size, sha256_file(path)))
    payload = {
        "schema_version": BACKUP_SCHEMA_VERSION,
        "backup_id": backup_id,
        "created_at": datetime.now(UTC).isoformat(),
        "status": "completed",
        "source": asdict(source),
        "artifacts": [asdict(artifact) for artifact in artifacts],
    }
    manifest_path = backup_dir / "manifest.json"
    temporary_path = backup_dir / "manifest.json.tmp"
    temporary_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary_path.replace(manifest_path)
    return manifest_path


def validate_manifest(manifest_path: Path) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupManifestError("manifest cannot be read") from exc
    if not isinstance(payload, dict):
        raise BackupManifestError("manifest must be a JSON object")
    if payload.get("schema_version") != BACKUP_SCHEMA_VERSION:
        raise BackupManifestError("unsupported backup manifest schema")
    if payload.get("status") != "completed":
        raise BackupManifestError("backup is not marked completed")
    backup_id = payload.get("backup_id")
    if not isinstance(backup_id, str) or not backup_id.strip():
        raise BackupManifestError("manifest backup_id is invalid")
    source = payload.get("source")
    if not isinstance(source, dict):
        raise BackupManifestError("manifest source is invalid")
    _validate_source(
        BackupSource(
            app_version=_required_string(source, "app_version"),
            api_image=_required_string(source, "api_image"),
            migration_version=_required_string(source, "migration_version"),
            index_version=_required_string(source, "index_version"),
            chroma_collection=_required_string(source, "chroma_collection"),
            git_commit=_required_string(source, "git_commit"),
            compose_project=_required_string(source, "compose_project"),
        )
    )
    raw_artifacts = payload.get("artifacts")
    if not isinstance(raw_artifacts, list):
        raise BackupManifestError("manifest artifacts are invalid")
    parsed: dict[str, BackupArtifact] = {}
    for item in raw_artifacts:
        if not isinstance(item, dict):
            raise BackupManifestError("manifest artifact is invalid")
        name = _required_string(item, "name")
        if SAFE_ARTIFACT_NAME.fullmatch(name) is None or Path(name).name != name:
            raise BackupManifestError("manifest artifact name is unsafe")
        size_bytes = item.get("size_bytes")
        checksum = item.get("sha256")
        if not isinstance(size_bytes, int) or size_bytes < 0:
            raise BackupManifestError(f"artifact size is invalid: {name}")
        if (
            not isinstance(checksum, str)
            or re.fullmatch(r"[0-9a-f]{64}", checksum) is None
        ):
            raise BackupManifestError(f"artifact checksum is invalid: {name}")
        if name in parsed:
            raise BackupManifestError(f"duplicate backup artifact: {name}")
        parsed[name] = BackupArtifact(name, size_bytes, checksum)
    if set(parsed) != set(REQUIRED_ARTIFACTS):
        raise BackupManifestError("manifest does not contain the required artifacts")
    backup_dir = manifest_path.parent
    for artifact in parsed.values():
        path = backup_dir / artifact.name
        if not path.is_file():
            raise BackupManifestError(f"backup artifact is missing: {artifact.name}")
        if path.stat().st_size != artifact.size_bytes:
            raise BackupManifestError(f"backup artifact size changed: {artifact.name}")
        if sha256_file(path) != artifact.sha256:
            raise BackupManifestError(
                f"backup artifact checksum changed: {artifact.name}"
            )
    return payload


def _validate_source(source: BackupSource) -> None:
    for field, value in asdict(source).items():
        if not value.strip():
            raise BackupManifestError(f"source {field} must not be empty")


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise BackupManifestError(f"manifest {key} is invalid")
    return value
