"""Department and team repository."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.identity import Department, Team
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

    async def get_by_id_with_teams(self, department_id: uuid.UUID) -> Department | None:
        """Fetch a single department with its teams."""
        stmt = (
            select(Department)
            .where(Department.id == department_id)
            .options(selectinload(Department.teams))
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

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
