from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import Engine

from ..config import Settings
from ..db import SqlAlchemyUnitOfWork, create_database_engine, create_session_factory
from ..storage import SecureFileStorage
from .inspection import UploadInspectionService
from .multipart import MultipartUploadReader
from .rebuild_service import DocumentRebuildService
from .service import (
    DocumentContentService,
    DocumentDeleteService,
    DocumentQueryService,
    DocumentUploadService,
    ProjectLimits,
)


@dataclass
class DocumentServices:
    engine: Engine
    multipart: MultipartUploadReader
    upload: DocumentUploadService
    query: DocumentQueryService
    content: DocumentContentService
    delete: DocumentDeleteService
    rebuild: DocumentRebuildService
    chunk_bytes: int

    def close(self) -> None:
        self.engine.dispose()


def build_document_services(settings: Settings) -> DocumentServices:
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    uow_factory: Callable[[], SqlAlchemyUnitOfWork] = lambda: SqlAlchemyUnitOfWork(
        session_factory
    )
    storage = SecureFileStorage(settings.storage_root)
    inspector = UploadInspectionService(
        settings.upload_max_filename_bytes, settings.upload_chunk_bytes
    )
    return DocumentServices(
        engine=engine,
        multipart=MultipartUploadReader(storage, settings.upload_max_file_bytes),
        upload=DocumentUploadService(
            storage,
            inspector,
            uow_factory,
            ProjectLimits(
                settings.project_max_files,
                settings.project_max_bytes,
                settings.project_max_pages,
                settings.user_max_files,
                settings.user_max_bytes,
                settings.user_max_pages,
            ),
            settings.worker_max_attempts,
        ),
        query=DocumentQueryService(uow_factory),
        content=DocumentContentService(storage, uow_factory),
        delete=DocumentDeleteService(storage, uow_factory),
        rebuild=DocumentRebuildService(uow_factory, settings.worker_max_attempts),
        chunk_bytes=settings.upload_chunk_bytes,
    )


def get_document_services(request: Request) -> DocumentServices:
    services = getattr(request.app.state, "document_services", None)
    if services is not None:
        return services
    lock = request.app.state.document_services_lock
    with lock:
        services = getattr(request.app.state, "document_services", None)
        if services is None:
            services = build_document_services(request.app.state.settings)
            request.app.state.document_services = services
    return services
