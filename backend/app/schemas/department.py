"""Department, team, and role response schemas."""

import uuid

from app.schemas.common import StrictResponseModel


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
    """Organizational department with its teams."""

    id: uuid.UUID
    name: str
    code: str
    head_user_id: uuid.UUID | None
    is_active: bool
    teams: list[TeamResponse]
