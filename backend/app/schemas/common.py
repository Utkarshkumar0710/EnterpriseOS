"""Shared Pydantic v2 response and summary schemas."""

import uuid

from pydantic import BaseModel, ConfigDict


class StrictResponseModel(BaseModel):
    """Base response schema that never implicitly reads ORM attributes."""

    model_config = ConfigDict(from_attributes=False)


class StrictRequestModel(BaseModel):
    """Base request schema rejecting unknown or privileged extra fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RoleSummary(StrictResponseModel):
    """Public role summary attached to user responses."""

    id: uuid.UUID
    name: str
    description: str | None
    is_primary: bool


class DepartmentMembershipSummary(StrictResponseModel):
    """Department and optional team membership summary for a user."""

    department_id: uuid.UUID
    department_name: str
    department_code: str
    team_id: uuid.UUID | None
    team_name: str | None
    is_primary: bool


class PaginatedResponse[T](StrictResponseModel):
    """Standard paginated list envelope."""

    items: list[T]
    total: int
    limit: int
    offset: int
