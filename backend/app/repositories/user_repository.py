"""User, user-role, and user-department data-access repository."""

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.ids import uuid7
from app.models.identity import Role, User, UserDepartment, UserRole
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Async repository for User aggregates and role/department memberships."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, User)

    @staticmethod
    def _relation_options() -> tuple[object, ...]:
        return (
            selectinload(User.user_roles).selectinload(UserRole.role),
            selectinload(User.department_memberships).selectinload(
                UserDepartment.department
            ),
            selectinload(User.department_memberships).selectinload(UserDepartment.team),
        )

    async def get_by_id_with_relations(self, user_id: uuid.UUID) -> User | None:
        """Fetch a user along with roles and department/team memberships."""
        stmt = (
            select(User)
            .where(User.id == user_id)
            .options(*self._relation_options())  # type: ignore[arg-type]
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Fetch a user by email (PostgreSQL CITEXT provides case-insensitive matching)."""
        stmt = select(User).where(User.email == email)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def employee_code_exists(self, employee_code: str) -> bool:
        """Return True if an employee_code is already assigned."""
        stmt = select(User.id).where(User.employee_code == employee_code).limit(1)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def get_max_emp_sequence(self) -> int:
        """Return the highest numeric suffix for EMP-XXXX codes, or 0 if none exist."""
        stmt = select(User.employee_code).where(User.employee_code.op("~")("^EMP-[0-9]+$"))
        result = await self._session.execute(stmt)
        max_num = 0
        for code in result.scalars().all():
            try:
                num = int(code.split("-", 1)[1])
            except (IndexError, ValueError):
                continue
            if num > max_num:
                max_num = num
        return max_num

    async def list_users(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        is_active: bool | None = None,
        department_id: uuid.UUID | None = None,
        role_name: str | None = None,
        manager_id: uuid.UUID | None = None,
        q: str | None = None,
    ) -> tuple[list[User], int]:
        """Return a paginated, filtered list of users and the total matching count."""
        filters: list[ColumnElement[bool]] = []
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if manager_id is not None:
            filters.append(User.manager_id == manager_id)
        if department_id is not None:
            dept_subq = select(UserDepartment.user_id).where(
                UserDepartment.department_id == department_id
            )
            filters.append(User.id.in_(dept_subq))
        if role_name is not None:
            role_subq = (
                select(UserRole.user_id)
                .join(Role, Role.id == UserRole.role_id)
                .where(Role.name == role_name)
            )
            filters.append(User.id.in_(role_subq))
        if q:
            pattern = f"%{q.strip()}%"
            filters.append(
                or_(
                    User.full_name.ilike(pattern),
                    User.employee_code.ilike(pattern),
                    User.email.ilike(pattern),
                )
            )

        count_stmt = select(func.count(User.id)).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        items_stmt = (
            select(User)
            .where(*filters)
            .options(*self._relation_options())  # type: ignore[arg-type]
            .order_by(User.created_at.desc(), User.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(items_stmt)).scalars().all())
        return items, total

    async def get_manager_ancestor_ids(
        self, start_manager_id: uuid.UUID, *, max_depth: int = 50
    ) -> list[uuid.UUID]:
        """Walk up the manager_id chain from start_manager_id to detect cycles."""
        visited: list[uuid.UUID] = []
        seen: set[uuid.UUID] = set()
        current_id: uuid.UUID | None = start_manager_id
        for _ in range(max_depth):
            if current_id is None or current_id in seen:
                break
            seen.add(current_id)
            visited.append(current_id)
            stmt = select(User.manager_id).where(User.id == current_id)
            current_id = (await self._session.execute(stmt)).scalar_one_or_none()
        return visited

    async def replace_user_roles(
        self,
        user_id: uuid.UUID,
        assignments: Sequence[tuple[uuid.UUID, bool, uuid.UUID | None]],
    ) -> None:
        """Replace all UserRole rows for user_id and flush."""
        await self._session.execute(delete(UserRole).where(UserRole.user_id == user_id))
        await self._session.flush()
        for role_id, is_primary, assigned_by in assignments:
            self._session.add(
                UserRole(
                    user_id=user_id,
                    role_id=role_id,
                    is_primary=is_primary,
                    assigned_by=assigned_by,
                )
            )
        await self._session.flush()

    async def replace_user_departments(
        self,
        user_id: uuid.UUID,
        assignments: Sequence[tuple[uuid.UUID, uuid.UUID | None, bool]],
    ) -> None:
        """Replace all UserDepartment rows for user_id and flush."""
        await self._session.execute(
            delete(UserDepartment).where(UserDepartment.user_id == user_id)
        )
        await self._session.flush()
        for department_id, team_id, is_primary in assignments:
            self._session.add(
                UserDepartment(
                    id=uuid7(),
                    user_id=user_id,
                    department_id=department_id,
                    team_id=team_id,
                    is_primary=is_primary,
                )
            )
        await self._session.flush()
