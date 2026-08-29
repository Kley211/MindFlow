import uuid
from dataclasses import dataclass
from typing import BinaryIO, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .db.enums import DocumentProcessingStatus, DocumentType
from .db.models import Document
from .db.uow import SqlAlchemyUnitOfWork
from .storage import SecureFileStorage, StoredFile


class DocumentNotFoundError(LookupError):
    pass


class FileOwnershipError(PermissionError):
    pass


@dataclass(frozen=True)
class DocumentRegistration:
    document: Document
    created: bool


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> SqlAlchemyUnitOfWork: ...


class DocumentRegistrationService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self.uow_factory = uow_factory

    def register(
        self,
        *,
        project_id: uuid.UUID,
        original_filename: str,
        mime_type: str,
        document_type: DocumentType,
        stored_file: StoredFile,
        page_count: int | None = None,
    ) -> DocumentRegistration:
        uow = self.uow_factory()
        with uow:
            existing = uow.documents.find_active_by_checksum(
                project_id, stored_file.checksum
            )
            if existing is not None:
                return DocumentRegistration(existing, False)
            document = Document(
                project_id=project_id,
                original_filename=original_filename,
                mime_type=mime_type,
                document_type=document_type,
                file_size_bytes=stored_file.size_bytes,
                page_count=page_count,
                checksum=stored_file.checksum,
                file_key=stored_file.file_key,
                processing_status=DocumentProcessingStatus.UPLOADED,
            )
            uow.documents.add(document)
            try:
                uow.commit()
                return DocumentRegistration(document, True)
            except IntegrityError:
                uow.rollback()
                concurrent = uow.session.scalar(
                    select(Document).where(
                        Document.project_id == project_id,
                        Document.checksum == stored_file.checksum,
                        Document.processing_status != DocumentProcessingStatus.DELETED,
                    )
                )
                if concurrent is None:
                    raise
                return DocumentRegistration(concurrent, False)

    def owns_file_key(self, file_key: str) -> bool:
        with self.uow_factory() as uow:
            return uow.documents.owns_storage_key(file_key)


class StoredDocumentRegistrationService:
    def __init__(
        self, storage: SecureFileStorage, registrations: DocumentRegistrationService
    ) -> None:
        self.storage = storage
        self.registrations = registrations

    def register(
        self,
        source: BinaryIO,
        *,
        project_id: uuid.UUID,
        original_filename: str,
        mime_type: str,
        document_type: DocumentType,
        page_count: int | None = None,
    ) -> DocumentRegistration:
        stored_file = self.storage.write(source)
        try:
            result = self.registrations.register(
                project_id=project_id,
                original_filename=original_filename,
                mime_type=mime_type,
                document_type=document_type,
                stored_file=stored_file,
                page_count=page_count,
            )
        except Exception:
            self._delete_if_unowned(stored_file.file_key)
            raise
        if not result.created:
            self.storage.delete(stored_file.file_key)
        return result

    def _delete_if_unowned(self, file_key: str) -> None:
        try:
            is_owned = self.registrations.owns_file_key(file_key)
        except SQLAlchemyError:
            # An unknown commit outcome must favor preserving referenced data.
            return
        if not is_owned:
            self.storage.delete(file_key)


class DocumentFileService:
    def __init__(
        self, storage: SecureFileStorage, uow_factory: UnitOfWorkFactory
    ) -> None:
        self.storage = storage
        self.uow_factory = uow_factory

    def open_for_project(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> BinaryIO:
        with self.uow_factory() as uow:
            document = uow.documents.get_for_project(project_id, document_id)
            if (
                document is None
                or document.processing_status == DocumentProcessingStatus.DELETED
            ):
                raise DocumentNotFoundError(str(document_id))
            return self.storage.open(document.file_key)

    def open_owned_file(self, project_id: uuid.UUID, file_key: str) -> BinaryIO:
        with self.uow_factory() as uow:
            document = uow.documents.find_by_file_key(file_key)
            if document is None:
                raise DocumentNotFoundError(file_key)
            if document.project_id != project_id:
                raise FileOwnershipError(file_key)
            if document.processing_status == DocumentProcessingStatus.DELETED:
                raise DocumentNotFoundError(file_key)
            return self.storage.open(file_key)


class OrphanCleanupService:
    def __init__(
        self,
        storage: SecureFileStorage,
        uow_factory: UnitOfWorkFactory,
        min_age_seconds: int,
    ) -> None:
        self.storage = storage
        self.uow_factory = uow_factory
        self.min_age_seconds = min_age_seconds

    def find(self) -> list[str]:
        with self.uow_factory() as uow:
            keys = uow.documents.all_owned_file_keys()
        return self.storage.find_orphans(keys, self.min_age_seconds)

    def cleanup(self) -> list[str]:
        with self.uow_factory() as uow:
            keys = uow.documents.all_owned_file_keys()
        return self.storage.cleanup_orphans(keys, self.min_age_seconds)
