"""Department and team governance service."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import Department
from app.repositories.department_repository import DepartmentRepository
from app.repositories.user_repository import UserRepository
from app.schemas.department import DepartmentResponse, TeamResponse
from app.schemas.user import UserDepartmentsUpdateRequest, UserResponse
from app.security.context import ActorContext
from app.services._user_mapper import to_user_response
from app.services.audit_service import AuditService
from app.services.exceptions import AuthorizationError, NotFoundError, ValidationError


def _to_department_response(dept: Department) -> DepartmentResponse:
    return DepartmentResponse(
        id=dept.id,
        name=dept.name,
        code=dept.code,
        head_user_id=dept.head_user_id,
        is_active=dept.is_active,
        teams=[
            TeamResponse(
                id=team.id,
                department_id=team.department_id,
                name=team.name,
                is_active=team.is_active,
            )
            for team in sorted(dept.teams, key=lambda t: t.name)
        ],
    )


class DepartmentService:
    """Manages department queries and validated user department assignments."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._departments = DepartmentRepository(session)
        self._users = UserRepository(session)
        self._audit = AuditService(session)

    async def list_departments(
        self, actor: ActorContext, *, is_active: bool | None = None
    ) -> list[DepartmentResponse]:
        """List departments and their teams for an authenticated actor."""
        _ = actor
        departments = await self._departments.list_departments(
            is_active=is_active, include_teams=True
        )
        return [_to_department_response(dept) for dept in departments]

    async def get_department(
        self, actor: ActorContext, department_id: uuid.UUID
    ) -> DepartmentResponse:
        """Retrieve a single department with its teams."""
        _ = actor
        dept = await self._departments.get_by_id_with_teams(department_id)
        if dept is None:
            raise NotFoundError("Department was not found.")
        return _to_department_response(dept)

    async def validate_department_memberships(
        self, items: list[tuple[uuid.UUID, uuid.UUID | None]]
    ) -> None:
        """Validate that all departments and teams exist, are active, and match."""
        dept_ids = list({dept_id for dept_id, _ in items})
        depts = await self._departments.get_by_ids(dept_ids)
        dept_map = {d.id: d for d in depts}

        team_ids = list({team_id for _, team_id in items if team_id is not None})
        teams = await self._departments.get_teams_by_ids(team_ids)
        team_map = {t.id: t for t in teams}

        for dept_id, team_id in items:
            dept = dept_map.get(dept_id)
            if dept is None:
                raise NotFoundError(f"Department {dept_id} was not found.")
            if not dept.is_active:
                raise ValidationError(f"Department {dept.code} is inactive.")
            if team_id is not None:
                team = team_map.get(team_id)
                if team is None:
                    raise NotFoundError(f"Team {team_id} was not found.")
                if not team.is_active:
                    raise ValidationError(f"Team {team.name} is inactive.")
                if team.department_id != dept.id:
                    raise ValidationError(
                        "Selected team does not belong to the specified department."
                    )

    async def update_user_departments(
        self,
        actor: ActorContext,
        user_id: uuid.UUID,
        payload: UserDepartmentsUpdateRequest,
    ) -> UserResponse:
        """Replace a user's department/team memberships (admin-only)."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to assign departments."
            )

        user = await self._users.get_by_id_with_relations(user_id)
        if user is None:
            raise NotFoundError("Target user was not found.")

        await self.validate_department_memberships(
            [(item.department_id, item.team_id) for item in payload.memberships]
        )

        assignments = [
            (item.department_id, item.team_id, item.is_primary)
            for item in payload.memberships
        ]
        await self._users.replace_user_departments(user.id, assignments)

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="user.departments_updated",
            category="admin",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={
                "department_ids": [str(item.department_id) for item in payload.memberships],
                "primary_department_id": str(
                    next(item.department_id for item in payload.memberships if item.is_primary)
                ),
            },
        )
        await self._session.commit()
        self._session.expire(user)
        refreshed = await self._users.get_by_id_with_relations(user_id)
        if refreshed is None:
            raise NotFoundError("Target user was not found after update.")
        return to_user_response(refreshed)
