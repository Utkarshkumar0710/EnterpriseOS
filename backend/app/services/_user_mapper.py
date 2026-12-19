"""User mapping helpers shared across identity services."""

from app.models.identity import User
from app.schemas.common import DepartmentMembershipSummary, RoleSummary
from app.schemas.user import UserListItemResponse, UserResponse


def build_role_summaries(user: User) -> list[RoleSummary]:
    """Map UserRole ORM links to sanitized RoleSummary schemas."""
    return [
        RoleSummary(
            id=ur.role.id,
            name=ur.role.name,
            description=ur.role.description,
            is_primary=ur.is_primary,
        )
        for ur in sorted(user.user_roles, key=lambda item: (not item.is_primary, item.role.name))
    ]


def build_department_summaries(user: User) -> list[DepartmentMembershipSummary]:
    """Map UserDepartment ORM links to sanitized DepartmentMembershipSummary schemas."""
    return [
        DepartmentMembershipSummary(
            department_id=ud.department_id,
            department_name=ud.department.name,
            department_code=ud.department.code,
            team_id=ud.team_id,
            team_name=ud.team.name if ud.team is not None else None,
            is_primary=ud.is_primary,
        )
        for ud in sorted(
            user.department_memberships,
            key=lambda item: (not item.is_primary, item.department.name),
        )
    ]


def to_user_list_item(user: User) -> UserListItemResponse:
    """Convert a User ORM instance to a sanitized UserListItemResponse."""
    return UserListItemResponse(
        id=user.id,
        employee_code=user.employee_code,
        email=user.email,
        full_name=user.full_name,
        job_title=user.job_title,
        manager_id=user.manager_id,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        roles=build_role_summaries(user),
        departments=build_department_summaries(user),
    )


def to_user_response(user: User) -> UserResponse:
    """Convert a User ORM instance to a sanitized UserResponse."""
    return UserResponse(
        id=user.id,
        employee_code=user.employee_code,
        email=user.email,
        full_name=user.full_name,
        job_title=user.job_title,
        manager_id=user.manager_id,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        deactivated_at=user.deactivated_at,
        deactivated_by=user.deactivated_by,
        created_at=user.created_at,
        updated_at=user.updated_at,
        roles=build_role_summaries(user),
        departments=build_department_summaries(user),
    )
