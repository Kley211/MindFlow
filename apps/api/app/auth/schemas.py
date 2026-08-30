import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class RegisterRequest(LoginRequest):
    invitation_token: str = Field(min_length=32, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=10, max_length=1024)


class InvitationCreateRequest(BaseModel):
    email: EmailStr
    expires_in_hours: int | None = Field(default=None, ge=1, le=24 * 30)


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    is_admin: bool
    is_active: bool

    @classmethod
    def from_entity(cls, user) -> "UserResponse":
        return cls(
            id=user.id,
            email=user.email,
            is_admin=user.is_admin,
            is_active=user.is_active,
        )


class SessionResponse(BaseModel):
    user: UserResponse
    expires_at: datetime


class InvitationResponse(BaseModel):
    id: uuid.UUID
    email: str
    token: str
    expires_at: datetime


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int


class UserStatusRequest(BaseModel):
    is_active: bool
