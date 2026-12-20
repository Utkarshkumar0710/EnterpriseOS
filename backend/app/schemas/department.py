"""Department, team, and role request/response schemas."""

import uuid

from pydantic import Field, field_validator

from app.schemas.common import StrictRequestModel, StrictResponseModel


class RoleResponse(StrictResponseModel):
    """System role catalog item."""

    id: uuid.UUID
    name: str
    description: str | None


class TeamResponse(StrictResponseModel):
    """Team within a department."""

    id: uuid.UUID
    department_id: uuid.UUID
    name: str
    is_active: bool


class DepartmentResponse(StrictResponseModel):
    """Organizational department with its teams and member count."""

    id: uuid.UUID
    name: str
    code: str
    head_user_id: uuid.UUID | None
    is_active: bool
    employee_count: int = 0
    teams: list[TeamResponse]


class DepartmentCreateRequest(StrictRequestModel):
    """Admin-only payload for creating an organizational department."""

    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    head_user_id: uuid.UUID | None = None
    is_active: bool = True

    @field_validator("name", "code")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("code")
    @classmethod
    def _upper_code(cls, value: str) -> str:
        return value.strip().upper()


class DepartmentUpdateRequest(StrictRequestModel):
    """Admin-only payload for updating an organizational department."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    head_user_id: uuid.UUID | None = None
    clear_head_user: bool = False
    is_active: bool | None = None

    @field_validator("name", "code")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("code")
    @classmethod
    def _upper_optional_code(cls, value: str | None) -> str | None:
        return value.strip().upper() if value is not None else None
