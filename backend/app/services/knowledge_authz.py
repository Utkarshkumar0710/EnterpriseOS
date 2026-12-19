"""Live database authorization service for Knowledge Base documents and RAG."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import (
    Department,
    Permission,
    Role,
    RolePermission,
    User,
    UserDepartment,
    UserRole,
)
from app.repositories.knowledge_repository import KnowledgePrincipalScope
from app.security.context import ROLE_ADMIN, ActorContext
from app.services.exceptions import AuthorizationError

PERMISSION_DOCUMENTS_READ_ALL = "documents:read_all"


class KnowledgeAuthorizationService:
    """Enforces live DB-verified user status, roles, departments, and KB permissions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def require_active_user(self, user_id: uuid.UUID) -> User:
        """Verify the user exists and is currently active in PostgreSQL."""
        stmt = select(User).where(User.id == user_id, User.is_active.is_(True)).limit(1)
        user = (await self._session.execute(stmt)).scalar_one_or_none()
        if user is None:
            raise AuthorizationError("Active user account is required.")
        return user

    async def is_active_admin(self, user_id: uuid.UUID) -> bool:
        """Return True iff user is currently active and holds the admin role in DB."""
        stmt = (
            select(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                User.id == user_id,
                User.is_active.is_(True),
                Role.name == ROLE_ADMIN,
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def require_active_admin(self, actor: ActorContext) -> None:
        """Fail closed unless actor is currently an active Administrator in DB."""
        if not await self.is_active_admin(actor.user_id):
            raise AuthorizationError(
                "Active Administrator privileges are required for this operation."
            )

    async def get_live_principal_scope(self, user_id: uuid.UUID) -> KnowledgePrincipalScope:
        """Resolve live DB roles, active departments, and explicit KB permissions."""
        await self.require_active_user(user_id)

        role_rows = (
            await self._session.execute(
                select(Role.id).join(UserRole, UserRole.role_id == Role.id).where(
                    UserRole.user_id == user_id
                )
            )
        ).scalars().all()
        role_ids = frozenset(role_rows)

        dept_rows = (
            await self._session.execute(
                select(Department.id)
                .join(UserDepartment, UserDepartment.department_id == Department.id)
                .where(
                    UserDepartment.user_id == user_id,
                    Department.is_active.is_(True),
                )
            )
        ).scalars().all()
        department_ids = frozenset(dept_rows)

        can_read_all_dept = False
        if role_ids:
            perm_match = (
                await self._session.execute(
                    select(Permission.id)
                    .join(RolePermission, RolePermission.permission_id == Permission.id)
                    .where(
                        RolePermission.role_id.in_(role_ids),
                        Permission.code == PERMISSION_DOCUMENTS_READ_ALL,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            can_read_all_dept = perm_match is not None

        return KnowledgePrincipalScope(
            user_id=user_id,
            role_ids=role_ids,
            department_ids=department_ids,
            can_read_all_department_docs=can_read_all_dept,
        )
