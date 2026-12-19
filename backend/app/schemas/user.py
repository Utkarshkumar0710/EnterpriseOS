"""Strict Pydantic v2 schemas for Identity & User Management."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from app.schemas.common import (
    DepartmentMembershipSummary,
    RoleSummary,
    StrictRequestModel,
    StrictResponseModel,
)

RoleLiteral = Literal["employee", "manager", "admin"]

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def _validate_email(value: str) -> str:
    normalized = value.strip().lower()
    if len(normalized) > 254 or not _EMAIL_RE.match(normalized):
        raise ValueError("Invalid email address format.")
    return normalized


ValidatedEmail = Annotated[str, AfterValidator(_validate_email)]


class UserCreateRequest(StrictRequestModel):
    """Admin-only payload for provisioning a new employee account."""

    email: ValidatedEmail
    full_name: str = Field(min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=150)
    manager_id: uuid.UUID | None = None
    role_names: list[RoleLiteral] = Field(min_length=1)
    primary_role: RoleLiteral
    department_id: uuid.UUID
    team_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _validate_roles(self) -> "UserCreateRequest":
        deduped = list(dict.fromkeys(self.role_names))
        if self.primary_role not in deduped:
            raise ValueError("primary_role must be included in role_names.")
        self.role_names = deduped
        return self


class UserUpdateRequest(StrictRequestModel):
    """Admin-only payload for updating basic employee profile and manager."""

    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=150)
    manager_id: uuid.UUID | None = None


class UserRolesUpdateRequest(StrictRequestModel):
    """Admin-only payload for replacing a user's roles and primary role."""

    role_names: list[RoleLiteral] = Field(min_length=1)
    primary_role: RoleLiteral

    @model_validator(mode="after")
    def _validate_roles(self) -> "UserRolesUpdateRequest":
        deduped = list(dict.fromkeys(self.role_names))
        if self.primary_role not in deduped:
            raise ValueError("primary_role must be included in role_names.")
        self.role_names = deduped
        return self


class DepartmentAssignmentItem(StrictRequestModel):
    """Single department/team membership assignment."""

    department_id: uuid.UUID
    team_id: uuid.UUID | None = None
    is_primary: bool = False


class UserDepartmentsUpdateRequest(StrictRequestModel):
    """Admin-only payload for replacing a user's department memberships."""

    memberships: list[DepartmentAssignmentItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_memberships(self) -> "UserDepartmentsUpdateRequest":
        dept_ids = [item.department_id for item in self.memberships]
        if len(dept_ids) != len(set(dept_ids)):
            raise ValueError("Duplicate department_id entries are not permitted.")
        primary_count = sum(1 for item in self.memberships if item.is_primary)
        if primary_count != 1:
            raise ValueError("Exactly one department membership must have is_primary=True.")
        return self


class UserListItemResponse(StrictResponseModel):
    """Sanitized employee summary returned in paginated directory responses."""

    id: uuid.UUID
    employee_code: str
    email: str
    full_name: str
    job_title: str | None
    manager_id: uuid.UUID | None
    is_active: bool
    must_change_password: bool
    roles: list[RoleSummary]
    departments: list[DepartmentMembershipSummary]


class UserResponse(UserListItemResponse):
    """Sanitized employee profile response (never exposes credential hashes)."""

    deactivated_at: datetime | None
    deactivated_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
