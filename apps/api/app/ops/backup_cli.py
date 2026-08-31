import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine, text

from ..config import Settings
from .backup_manifest import BackupSource, create_manifest, validate_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage MindFlow backup manifests.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create")
    create.add_argument("backup_dir", type=Path)
    create.add_argument("--backup-id", required=True)
    create.add_argument("--app-version", required=True)
    create.add_argument("--api-image", required=True)
    create.add_argument("--migration-version", required=True)
    create.add_argument("--index-version", required=True)
    create.add_argument("--chroma-collection", required=True)
    create.add_argument("--git-commit", required=True)
    create.add_argument("--compose-project", required=True)
    verify = subparsers.add_parser("verify")
    verify.add_argument("manifest", type=Path)
    subparsers.add_parser("runtime")
    args = parser.parse_args()

    if args.command == "create":
        manifest = create_manifest(
            args.backup_dir,
            args.backup_id,
            BackupSource(
                args.app_version,
                args.api_image,
                args.migration_version,
                args.index_version,
                args.chroma_collection,
                args.git_commit,
                args.compose_project,
            ),
        )
        print(manifest)
        return
    if args.command == "verify":
        payload = validate_manifest(args.manifest)
        print(
            json.dumps(
                {
                    "backup_id": payload["backup_id"],
                    "artifacts": len(payload["artifacts"]),
                    "status": "verified",
                },
                sort_keys=True,
            )
        )
        return
    settings = Settings()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            migration_version = connection.scalar(
                text("SELECT version_num FROM alembic_version")
            )
    finally:
        engine.dispose()
    if not isinstance(migration_version, str) or not migration_version:
        raise RuntimeError("database migration version is unavailable")
    print(
        json.dumps(
            {
                "app_version": settings.app_version,
                "index_version": settings.index_version,
                "chroma_collection": settings.chroma_collection,
                "migration_version": migration_version,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
