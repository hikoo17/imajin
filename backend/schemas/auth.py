"""Authentication and user-management request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


UserRole = Literal["admin", "pegawai"]


def normalize_username(value: str) -> str:
    normalized = value.strip().lower()
    if not normalized:
        raise ValueError("username must not be blank")
    return normalized


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def username_is_normalized(cls, value: str) -> str:
        return normalize_username(value)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime


class LoginResponse(BaseModel):
    user: UserResponse


class AuthSessionResponse(BaseModel):
    id: int
    user_id: int
    username: str
    full_name: str
    role: UserRole
    ip_address: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    is_current: bool


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    role: UserRole

    @field_validator("username")
    @classmethod
    def username_is_normalized(cls, value: str) -> str:
        return normalize_username(value)

    @field_validator("full_name")
    @classmethod
    def full_name_is_trimmed(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("full_name must not be blank")
        return normalized


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: UserRole | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def full_name_is_trimmed(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("full_name must not be blank")
        return normalized

    @model_validator(mode="after")
    def includes_a_change(self):
        if self.full_name is None and self.role is None and self.is_active is None:
            raise ValueError("at least one user field must be provided")
        return self


class PasswordResetRequest(BaseModel):
    password: str = Field(min_length=10, max_length=128)
