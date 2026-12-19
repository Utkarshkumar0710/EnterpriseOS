"""Employee provisioning, directory query, and account lifecycle service."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.identity import User, UserDepartment, UserRole
from app.repositories.role_repository import RoleRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.user import (
    UserCreateRequest,
    UserListItemResponse,
    UserResponse,
    UserUpdateRequest,
)
from app.security.context import ActorContext
from app.security.passwords import hash_initial_password
from app.services._user_mapper import to_user_list_item, to_user_response
from app.services.audit_service import AuditService
from app.services.department_service import DepartmentService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)


class UserService:
    """Manages admin-provisioned employee accounts, profiles, and lifecycle states."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._users = UserRepository(session)
        self._roles = RoleRepository(session)
        self._sessions = SessionRepository(session)
        self._departments = DepartmentService(session)
        self._audit = AuditService(session)

    async def _generate_employee_code(self) -> str:
        seq = await self._users.get_max_emp_sequence() + 1
        for offset in range(100):
            candidate = f"EMP-{seq + offset:04d}"
            if not await self._users.employee_code_exists(candidate):
                return candidate
        raise ConflictError("Unable to allocate a unique employee code.")

    async def _validate_manager(
        self, manager_id: uuid.UUID, *, target_user_id: uuid.UUID | None = None
    ) -> None:
        if target_user_id is not None and manager_id == target_user_id:
            raise ValidationError("A user cannot be assigned as their own manager.")
        manager = await self._users.get_by_id(manager_id)
        if manager is None:
            raise NotFoundError("Assigned manager was not found.")
        if not manager.is_active:
            raise ValidationError("Deactivated users cannot be assigned as managers.")
        if target_user_id is not None:
            ancestors = await self._users.get_manager_ancestor_ids(manager_id)
            if target_user_id in ancestors:
                raise ValidationError("Manager assignment would create a reporting cycle.")

    async def create_user(
        self, actor: ActorContext, payload: UserCreateRequest
    ) -> UserResponse:
        """Provision a new employee account (admin-only, no self-registration)."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to provision employee accounts."
            )

        existing = await self._users.get_by_email(payload.email)
        if existing is not None:
            raise ConflictError("An account with this email address already exists.")

        await self._departments.validate_department_memberships(
            [(payload.department_id, payload.team_id)]
        )
        if payload.manager_id is not None:
            await self._validate_manager(payload.manager_id)

        roles = await self._roles.get_by_names(payload.role_names)
        role_map = {r.name: r for r in roles}
        missing = [name for name in payload.role_names if name not in role_map]
        if missing:
            raise ValidationError(f"Unknown role(s): {', '.join(missing)}.")

        employee_code = await self._generate_employee_code()
        user = User(
            id=uuid7(),
            employee_code=employee_code,
            email=payload.email,
            password_hash=hash_initial_password(),
            full_name=payload.full_name,
            job_title=payload.job_title,
            manager_id=payload.manager_id,
            is_active=True,
            is_service_account=False,
            must_change_password=True,
        )
        await self._users.add(user)

        for role_name in payload.role_names:
            self._session.add(
                UserRole(
                    user_id=user.id,
                    role_id=role_map[role_name].id,
                    is_primary=(role_name == payload.primary_role),
                    assigned_by=actor.user_id,
                )
            )
        self._session.add(
            UserDepartment(
                id=uuid7(),
                user_id=user.id,
                department_id=payload.department_id,
                team_id=payload.team_id,
                is_primary=True,
            )
        )
        await self._session.flush()

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="user.created",
            category="admin",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={
                "employee_code": employee_code,
                "roles": list(payload.role_names),
                "primary_role": payload.primary_role,
                "department_id": str(payload.department_id),
            },
        )
        await self._session.commit()
        refreshed = await self._users.get_by_id_with_relations(user.id)
        if refreshed is None:
            raise NotFoundError("Provisioned user could not be reloaded.")
        return to_user_response(refreshed)

    async def get_user(
        self, actor: ActorContext, user_id: uuid.UUID
    ) -> UserResponse:
        """Retrieve an employee profile (admin, self, or manager of employee)."""
        user = await self._users.get_by_id_with_relations(user_id)
        if user is None:
            raise NotFoundError("User was not found.")

        is_self = actor.user_id == user_id
        user_dept_ids = {m.department_id for m in user.department_memberships}
        is_manager_in_scope = actor.is_manager and (
            user.manager_id == actor.user_id
            or bool(actor.department_ids & user_dept_ids)
        )
        if not (actor.is_admin or is_self or is_manager_in_scope):
            raise AuthorizationError("Insufficient permissions to view this user profile.")

        return to_user_response(user)

    async def list_users(
        self,
        actor: ActorContext,
        *,
        limit: int = 20,
        offset: int = 0,
        is_active: bool | None = None,
        department_id: uuid.UUID | None = None,
        role_name: str | None = None,
        q: str | None = None,
    ) -> PaginatedResponse[UserListItemResponse]:
        """List and search employees with pagination (admin or scoped manager)."""
        manager_filter: uuid.UUID | None = None
        if not actor.is_admin:
            if not actor.is_manager:
                raise AuthorizationError(
                    "Administrator or manager privileges are required to list employees."
                )
            if department_id is not None and department_id not in actor.department_ids:
                raise AuthorizationError(
                    "Managers may only filter departments they belong to."
                )
            if department_id is None:
                manager_filter = actor.user_id

        items, total = await self._users.list_users(
            limit=limit,
            offset=offset,
            is_active=is_active,
            department_id=department_id,
            role_name=role_name,
            manager_id=manager_filter,
            q=q,
        )
        return PaginatedResponse[UserListItemResponse](
            items=[to_user_list_item(u) for u in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def update_user(
        self,
        actor: ActorContext,
        user_id: uuid.UUID,
        payload: UserUpdateRequest,
    ) -> UserResponse:
        """Update basic employee profile details and manager (admin-only)."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to update employee accounts."
            )

        user = await self._users.get_by_id_with_relations(user_id)
        if user is None:
            raise NotFoundError("User was not found.")

        changed_fields: list[str] = []
        fields_set = payload.model_fields_set

        if "full_name" in fields_set:
            if payload.full_name is None:
                raise ValidationError("full_name cannot be null.")
            if payload.full_name != user.full_name:
                user.full_name = payload.full_name
                changed_fields.append("full_name")

        if "job_title" in fields_set and payload.job_title != user.job_title:
            user.job_title = payload.job_title
            changed_fields.append("job_title")

        if "manager_id" in fields_set and payload.manager_id != user.manager_id:
            if payload.manager_id is not None:
                await self._validate_manager(payload.manager_id, target_user_id=user.id)
            user.manager_id = payload.manager_id
            changed_fields.append("manager_id")

        await self._session.flush()
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="user.updated",
            category="admin",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={"changed_fields": changed_fields},
        )
        await self._session.commit()
        self._session.expire(user)
        refreshed = await self._users.get_by_id_with_relations(user_id)
        if refreshed is None:
            raise NotFoundError("User could not be reloaded after update.")
        return to_user_response(refreshed)

    async def deactivate_user(
        self, actor: ActorContext, user_id: uuid.UUID
    ) -> UserResponse:
        """Deactivate an employee account and record actor and timestamp."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to deactivate accounts."
            )
        if actor.user_id == user_id:
            raise ValidationError("Administrators cannot deactivate their own account.")

        user = await self._users.get_by_id_with_relations(user_id)
        if user is None:
            raise NotFoundError("User was not found.")
        if not user.is_active:
            raise ConflictError("User account is already deactivated.")

        user.is_active = False
        user.deactivated_at = datetime.now(UTC)
        user.deactivated_by = actor.user_id
        revoked_sessions = await self._sessions.revoke_all_for_user(
            user.id, revoked_at=user.deactivated_at
        )
        await self._session.flush()

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="user.deactivated",
            category="admin",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={
                "deactivated_by": str(actor.user_id),
                "revoked_sessions": revoked_sessions,
            },
        )
        await self._session.commit()
        self._session.expire(user)
        refreshed = await self._users.get_by_id_with_relations(user_id)
        if refreshed is None:
            raise NotFoundError("User could not be reloaded after deactivation.")
        return to_user_response(refreshed)

    async def activate_user(
        self, actor: ActorContext, user_id: uuid.UUID
    ) -> UserResponse:
        """Reactivate a deactivated employee account."""
        if not actor.is_admin:
            raise AuthorizationError(
                "Administrator privileges are required to activate accounts."
            )

        user = await self._users.get_by_id_with_relations(user_id)
        if user is None:
            raise NotFoundError("User was not found.")
        if user.is_active:
            raise ConflictError("User account is already active.")

        user.is_active = True
        user.deactivated_at = None
        user.deactivated_by = None
        await self._session.flush()

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="user.activated",
            category="admin",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={"activated_by": str(actor.user_id)},
        )
        await self._session.commit()
        self._session.expire(user)
        refreshed = await self._users.get_by_id_with_relations(user_id)
        if refreshed is None:
            raise NotFoundError("User could not be reloaded after activation.")
        return to_user_response(refreshed)
