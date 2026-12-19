"""Role catalog and user-role assignment service."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.schemas.department import RoleResponse
from app.schemas.user import UserResponse, UserRolesUpdateRequest
from app.security.context import INITIAL_ROLES, ROLE_ADMIN, ActorContext
from app.services._user_mapper import to_user_response
from app.services.audit_service import AuditService
from app.services.exceptions import AuthorizationError, NotFoundError, ValidationError


class RoleService:
    """Manages system roles and governed multi-role assignments."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._roles = RoleRepository(session)
        self._users = UserRepository(session)
        self._audit = AuditService(session)

    async def ensure_initial_roles(self) -> list[RoleResponse]:
        """Idempotently bootstrap the three initial roles (employee, manager, admin)."""
        roles = await self._roles.ensure_roles(INITIAL_ROLES)
        await self._session.commit()
        return [
            RoleResponse(id=r.id, name=r.name, description=r.description) for r in roles
        ]

    async def list_roles(self, actor: ActorContext) -> list[RoleResponse]:
        """Return all available system roles for an authenticated actor."""
        _ = actor  # Verified actor presence enforced by dependency boundary.
        roles = await self._roles.list_all_ordered()
        return [
            RoleResponse(id=r.id, name=r.name, description=r.description) for r in roles
        ]

    async def update_user_roles(
        self,
        actor: ActorContext,
        user_id: uuid.UUID,
        payload: UserRolesUpdateRequest,
    ) -> UserResponse:
        """Replace a user's roles and primary role (admin-only, no self-escalation)."""
        if not actor.is_admin:
            raise AuthorizationError("Administrator privileges are required to assign roles.")

        if actor.user_id == user_id and (
            (ROLE_ADMIN in payload.role_names and not actor.is_admin)
            or any(role not in actor.role_names for role in payload.role_names)
        ):
            raise AuthorizationError("Users cannot escalate their own role privileges.")

        user = await self._users.get_by_id_with_relations(user_id)
        if user is None:
            raise NotFoundError("Target user was not found.")

        roles = await self._roles.get_by_names(payload.role_names)
        role_map = {r.name: r for r in roles}
        missing = [name for name in payload.role_names if name not in role_map]
        if missing:
            raise ValidationError(f"Unknown role(s): {', '.join(missing)}.")

        previous_roles = sorted(ur.role.name for ur in user.user_roles)
        assignments = [
            (role_map[name].id, name == payload.primary_role, actor.user_id)
            for name in payload.role_names
        ]
        await self._users.replace_user_roles(user.id, assignments)

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="user.roles_updated",
            category="admin",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={
                "previous_roles": previous_roles,
                "new_roles": list(payload.role_names),
                "primary_role": payload.primary_role,
            },
        )
        await self._session.commit()
        self._session.expire(user)
        refreshed = await self._users.get_by_id_with_relations(user_id)
        if refreshed is None:
            raise NotFoundError("Target user was not found after update.")
        return to_user_response(refreshed)
