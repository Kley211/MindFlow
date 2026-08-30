import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class ProjectUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, entity) -> "ProjectResponse":
        status = getattr(entity.status, "value", entity.status)
        return cls(
            id=entity.id,
            name=entity.name,
            description=entity.description,
            status=status,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
