"""Department and team repository."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.identity import Department, Team, UserDepartment
from app.repositories.base import BaseRepository


class DepartmentRepository(BaseRepository[Department]):
    """Async data-access repository for departments and teams."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Department)

    async def list_departments(
        self,
        *,
        is_active: bool | None = None,
        include_teams: bool = True,
    ) -> list[Department]:
        """Return departments ordered by name, optionally filtered by active status."""
        stmt = select(Department).order_by(Department.name.asc())
        if include_teams:
            stmt = stmt.options(selectinload(Department.teams))
        if is_active is not None:
            stmt = stmt.where(Department.is_active.is_(is_active))
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_employee_counts(
        self, department_ids: list[uuid.UUID] | None = None
    ) -> dict[uuid.UUID, int]:
        """Return distinct user membership counts keyed by department_id."""
        stmt = select(
            UserDepartment.department_id,
            func.count(func.distinct(UserDepartment.user_id)),
        ).group_by(UserDepartment.department_id)
        if department_ids is not None:
            if not department_ids:
                return {}
            stmt = stmt.where(UserDepartment.department_id.in_(department_ids))
        rows = (await self._session.execute(stmt)).all()
        return {dept_id: int(count) for dept_id, count in rows}

    async def get_by_id_with_teams(self, department_id: uuid.UUID) -> Department | None:
        """Fetch a single department with its teams."""
        stmt = (
            select(Department)
            .where(Department.id == department_id)
            .options(selectinload(Department.teams))
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_name_or_code(self, name: str, code: str) -> Department | None:
        """Check whether a department with the same name or code exists."""
        stmt = select(Department).where(
            (func.lower(Department.name) == name.strip().lower())
            | (func.upper(Department.code) == code.strip().upper())
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_ids(self, department_ids: list[uuid.UUID]) -> list[Department]:
        """Fetch departments matching a list of UUIDs."""
        if not department_ids:
            return []
        stmt = select(Department).where(Department.id.in_(department_ids))
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_teams_by_ids(self, team_ids: list[uuid.UUID]) -> list[Team]:
        """Fetch teams matching a list of UUIDs."""
        if not team_ids:
            return []
        stmt = select(Team).where(Team.id.in_(team_ids))
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def delete_department(self, dept: Department) -> None:
        """Delete an empty department without employees or teams."""
        await self._session.delete(dept)
        await self._session.flush()
