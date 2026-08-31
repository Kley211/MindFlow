import os
import sys
import uuid

from sqlalchemy import create_engine, text

from apps.api.app.storage import SecureFileStorage

MARKER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
FILE_KEY = "f" * 32
CHECKSUM = "f" * 64


def seed() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO projects (id, name, status) "
                "VALUES (:id, 'Phase1 persistence probe', 'active') "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": PROJECT_ID},
        )
        connection.execute(
            text("DELETE FROM documents WHERE id = :id"), {"id": MARKER_ID}
        )
        connection.execute(
            text(
                "INSERT INTO documents (id, project_id, original_filename, mime_type, document_type, "
                "file_size_bytes, checksum, file_key) VALUES (:id, :project, 'persistence.txt', "
                "'text/plain', 'text', 7, :checksum, :file_key)"
            ),
            {
                "id": MARKER_ID,
                "project": PROJECT_ID,
                "checksum": CHECKSUM,
                "file_key": FILE_KEY,
            },
        )
    storage = SecureFileStorage(os.environ["STORAGE_ROOT"])
    storage.delete(FILE_KEY)
    storage.write([b"persist"], FILE_KEY)
    engine.dispose()


def verify() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as connection:
        count = connection.scalar(
            text("SELECT count(*) FROM documents WHERE id = :id"), {"id": MARKER_ID}
        )
    storage = SecureFileStorage(os.environ["STORAGE_ROOT"])
    with storage.open(FILE_KEY) as stored:
        content = stored.read()
    engine.dispose()
    if count != 1 or content != b"persist":
        raise SystemExit("Phase1 persistence probe failed")


if __name__ == "__main__":
    {"seed": seed, "verify": verify}[sys.argv[1]]()
