import uuid
from datetime import UTC, datetime

from ..auth.context import current_user_id
from ..db.enums import ProjectStatus
from ..db.models import Project
from ..indexing.errors import IndexingError
from ..indexing.vector_store import VectorStore
from ..services import UnitOfWorkFactory
from ..storage import SecureFileStorage, StorageError
from .errors import ProjectError


def require_project(
    uow, project_id: uuid.UUID, *, allow_deleting: bool = False
) -> Project:
    project = uow.projects.get(project_id)
    if project is None:
        raise ProjectError(404, "PROJECT_NOT_FOUND", "The project was not found.")
    status = getattr(project.status, "value", project.status)
    if status == ProjectStatus.DELETING.value and not allow_deleting:
        raise ProjectError(
            409, "PROJECT_DELETING", "The project is currently being deleted."
        )
    return project


class ProjectService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        storage: SecureFileStorage,
        vector_store: VectorStore,
        max_projects_per_user: int = 20,
    ) -> None:
        self.uow_factory = uow_factory
        self.storage = storage
        self.vector_store = vector_store
        self.max_projects_per_user = max_projects_per_user

    def create(self, name: str, description: str | None = None) -> Project:
        clean_name = name.strip()
        if not clean_name:
            raise ProjectError(422, "INVALID_PROJECT_NAME", "Project name is required.")
        with self.uow_factory() as uow:
            owner_id = current_user_id.get()
            if owner_id is None:
                raise ProjectError(401, "AUTH_REQUIRED", "Please sign in to continue.")
            if uow.projects.count_for_owner(owner_id) >= self.max_projects_per_user:
                raise ProjectError(
                    409,
                    "USER_PROJECT_LIMIT_EXCEEDED",
                    "The user project limit has been reached.",
                )
            project = uow.projects.add(
                Project(
                    owner_id=owner_id,
                    name=clean_name,
                    description=(description or "").strip() or None,
                    status=ProjectStatus.ACTIVE,
                )
            )
            uow.commit()
            return project

    def list(self) -> list[Project]:
        with self.uow_factory() as uow:
            return list(uow.projects.list_recent())

    def get(self, project_id: uuid.UUID) -> Project:
        with self.uow_factory() as uow:
            return require_project(uow, project_id, allow_deleting=True)

    def update(
        self, project_id: uuid.UUID, name: str, description: str | None = None
    ) -> Project:
        clean_name = name.strip()
        if not clean_name:
            raise ProjectError(422, "INVALID_PROJECT_NAME", "Project name is required.")
        with self.uow_factory() as uow:
            project = require_project(uow, project_id)
            project.name = clean_name
            project.description = (description or "").strip() or None
            project.updated_at = datetime.now(UTC)
            uow.commit()
            return project

    def delete(self, project_id: uuid.UUID) -> None:
        with self.uow_factory() as uow:
            project = uow.projects.lock(project_id)
            if project is None:
                return
            project.status = ProjectStatus.DELETING
            project.updated_at = datetime.now(UTC)
            documents = list(uow.documents.list_for_project(project_id))
            file_keys = {
                key
                for document in documents
                for key in (document.file_key, document.extraction_file_key)
                if key is not None
            }
            uow.commit()

        try:
            self.vector_store.delete_project(str(project_id))
            for file_key in file_keys:
                self.storage.delete(file_key)
        except (IndexingError, StorageError) as exc:
            raise ProjectError(
                503,
                "PROJECT_DELETE_INCOMPLETE",
                "Project cleanup is incomplete and can be retried.",
            ) from exc

        with self.uow_factory() as uow:
            project = uow.projects.lock(project_id)
            if project is None:
                return
            uow.projects.delete(project)
            uow.commit()
