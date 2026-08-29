import json
import re
import tempfile
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from apps.api.app.config import Settings
from apps.api.app.db.enums import DocumentJobStatus, DocumentProcessingStatus
from apps.api.app.db.models import Document, DocumentJob
from apps.api.app.main import create_app
from apps.api.app.storage import SecureFileStorage
from apps.worker.app.processor import WorkerProcessor
from apps.worker.app.runtime import build_worker_runtime


def create_scanned_pdf(path: Path) -> None:
    image = Image.new("RGB", (1200, 320), "white")
    draw = ImageDraw.Draw(image)
    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
    font = (
        ImageFont.truetype(str(font_path), 80)
        if font_path.exists()
        else ImageFont.load_default()
    )
    draw.text((60, 100), "MindFlow", fill="black", font=font)
    draw.text((600, 100), "OCR", fill="black", font=font)
    draw.text((900, 100), "408", fill="black", font=font)
    image.save(path, "PDF", resolution=150)


def main() -> int:
    settings = Settings()
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE notes, chat_messages, chat_sessions, document_jobs, chunks, documents CASCADE"
            )
        )
    project_id = uuid.uuid4()
    with tempfile.TemporaryDirectory(prefix="mindflow-phase3-smoke-") as directory:
        pdf_path = Path(directory) / "scan.pdf"
        create_scanned_pdf(pdf_path)
        with TestClient(create_app(settings, {})) as client:
            response = client.post(
                f"/api/v1/projects/{project_id}/documents",
                files={"file": ("scan.pdf", pdf_path.read_bytes(), "application/pdf")},
            )
            response.raise_for_status()
            document_id = uuid.UUID(response.json()["document"]["id"])
            runtime = build_worker_runtime(settings)
            try:
                processor = WorkerProcessor(runtime)
                processor.recover()
                if not processor.process_one():
                    raise RuntimeError("worker did not claim the uploaded document")
                factory = sessionmaker(bind=engine, expire_on_commit=False)
                with factory() as session:
                    document = session.get_one(Document, document_id)
                    job = (
                        session.query(DocumentJob)
                        .filter_by(document_id=document_id)
                        .one()
                    )
                    if document.processing_status != DocumentProcessingStatus.COMPLETED:
                        raise RuntimeError("scanned document did not complete")
                    if job.status != DocumentJobStatus.COMPLETED:
                        raise RuntimeError("scanned document job did not complete")
                    old_key = document.extraction_file_key
                    if old_key is None:
                        raise RuntimeError(
                            "completed document has no extraction artifact"
                        )
                    with SecureFileStorage(settings.storage_root).open(
                        old_key
                    ) as artifact:
                        payload = json.load(artifact)
                    extracted = "\n".join(unit["text"] for unit in payload["units"])
                    normalized = re.sub(r"\s+", " ", extracted).strip()
                    if "MindFlow OCR 408" not in normalized:
                        raise RuntimeError(f"unexpected OCR text: {extracted!r}")
                rebuild = client.post(
                    f"/api/v1/projects/{project_id}/documents/{document_id}/rebuild"
                )
                rebuild.raise_for_status()
                with factory() as session:
                    before = session.get_one(Document, document_id)
                    if before.extraction_file_key != old_key:
                        raise RuntimeError(
                            "rebuild replaced the artifact before success"
                        )
                if not processor.process_one():
                    raise RuntimeError("worker did not claim the rebuild")
                with factory() as session:
                    after = session.get_one(Document, document_id)
                    if after.extraction_file_key == old_key:
                        raise RuntimeError(
                            "successful rebuild did not switch artifacts"
                        )
            finally:
                runtime.close()
    engine.dispose()
    print("Phase3 real OCR smoke passed: MindFlow OCR 408")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
