"""Department and team governance service."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.identity import Department
from app.repositories.department_repository import DepartmentRepository
from app.repositories.user_repository import UserRepository
from app.schemas.department import (
    DepartmentCreateRequest,
    DepartmentResponse,
    DepartmentUpdateRequest,
    TeamResponse,
)
from app.schemas.user import UserDepartmentsUpdateRequest, UserResponse
from app.security.context import ActorContext
from app.services._user_mapper import to_user_response
from app.services.audit_service import AuditService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)


def _to_department_response(dept: Department, *, employee_count: int = 0) -> DepartmentResponse:
    return DepartmentResponse(
        id=dept.id,
        name=dept.name,
        code=dept.code,
        head_user_id=dept.head_user_id,
        is_active=dept.is_active,
        employee_count=employee_count,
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
        counts = await self._departments.get_employee_counts([d.id for d in departments])
        return [
            _to_department_response(dept, employee_count=counts.get(dept.id, 0))
            for dept in departments
        ]

    async def get_department(
        self, actor: ActorContext, department_id: uuid.UUID
    ) -> DepartmentResponse:
        """Retrieve a single department with its teams."""
        _ = actor
        dept = await self._departments.get_by_id_with_teams(department_id)
        if dept is None:
            raise NotFoundError("Department was not found.")
        counts = await self._departments.get_employee_counts([dept.id])
        return _to_department_response(dept, employee_count=counts.get(dept.id, 0))

    async def create_department(
        self, actor: ActorContext, payload: DepartmentCreateRequest
    ) -> DepartmentResponse:
        """Create a new organizational department (admin-only)."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to create departments."
            )
        if payload.head_user_id is not None:
            head_user = await self._users.get_by_id(payload.head_user_id)
            if head_user is None or not head_user.is_active:
                raise ValidationError("Department head must be an active user.")
        existing = await self._departments.get_by_name_or_code(payload.name, payload.code)
        if existing is not None:
            raise ConflictError("A department with that name or code already exists.")

        dept = Department(
            id=uuid7(),
            name=payload.name,
            code=payload.code,
            head_user_id=payload.head_user_id,
            is_active=payload.is_active,
        )
        await self._departments.add(dept)
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="department.created",
            category="admin",
            outcome="success",
            resource_type="department",
            resource_id=str(dept.id),
            details={"name": dept.name, "code": dept.code, "is_active": dept.is_active},
        )
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A department with that name or code already exists.") from exc

        reloaded = await self._departments.get_by_id_with_teams(dept.id)
        if reloaded is None:
            raise NotFoundError("Department was not found after creation.")
        return _to_department_response(reloaded, employee_count=0)

    async def update_department(
        self,
        actor: ActorContext,
        department_id: uuid.UUID,
        payload: DepartmentUpdateRequest,
    ) -> DepartmentResponse:
        """Update department metadata, head user, or active state (admin-only)."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to update departments."
            )
        dept = await self._departments.get_by_id_with_teams(department_id)
        if dept is None:
            raise NotFoundError("Department was not found.")

        if payload.name is not None and payload.name.lower() != dept.name.lower():
            dup = await self._departments.get_by_name_or_code(payload.name, "__NONE__")
            if dup is not None and dup.id != dept.id:
                raise ConflictError("A department with that name already exists.")
            dept.name = payload.name

        if payload.code is not None and payload.code.upper() != dept.code.upper():
            dup = await self._departments.get_by_name_or_code("__NONE__", payload.code)
            if dup is not None and dup.id != dept.id:
                raise ConflictError("A department with that code already exists.")
            dept.code = payload.code

        if payload.clear_head_user:
            dept.head_user_id = None
        elif payload.head_user_id is not None:
            head_user = await self._users.get_by_id(payload.head_user_id)
            if head_user is None or not head_user.is_active:
                raise ValidationError("Department head must be an active user.")
            dept.head_user_id = payload.head_user_id

        if payload.is_active is not None:
            dept.is_active = payload.is_active

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="department.updated",
            category="admin",
            outcome="success",
            resource_type="department",
            resource_id=str(dept.id),
            details={"name": dept.name, "code": dept.code, "is_active": dept.is_active},
        )
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("Department update conflicts with an existing record.") from exc

        reloaded = await self._departments.get_by_id_with_teams(dept.id)
        if reloaded is None:
            raise NotFoundError("Department was not found after update.")
        counts = await self._departments.get_employee_counts([reloaded.id])
        return _to_department_response(reloaded, employee_count=counts.get(reloaded.id, 0))

    async def delete_department(
        self, actor: ActorContext, department_id: uuid.UUID
    ) -> None:
        """Delete an empty department with zero assigned employees or teams (admin-only)."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to delete departments."
            )
        dept = await self._departments.get_by_id_with_teams(department_id)
        if dept is None:
            raise NotFoundError("Department was not found.")
        counts = await self._departments.get_employee_counts([dept.id])
        emp_count = counts.get(dept.id, 0)
        if emp_count > 0:
            raise ConflictError(
                f"Cannot delete department '{dept.name}' while "
                f"{emp_count} employee(s) are assigned."
            )
        if dept.teams:
            raise ConflictError(
                f"Cannot delete department '{dept.name}' while {len(dept.teams)} team(s) exist."
            )
        await self._departments.delete_department(dept)
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="department.deleted",
            category="admin",
            outcome="success",
            resource_type="department",
            resource_id=str(department_id),
            details={"name": dept.name, "code": dept.code},
        )
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError(
                "Department cannot be deleted because dependent records reference it."
            ) from exc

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
