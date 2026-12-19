"""Role repository for RBAC role lookups and idempotent initial role seeding."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.identity import Role
from app.repositories.base import BaseRepository


class RoleRepository(BaseRepository[Role]):
    """Async data-access repository for system roles."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Role)

    async def list_all_ordered(self) -> list[Role]:
        """Return all roles ordered alphabetically by name."""
        stmt = select(Role).order_by(Role.name.asc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_names(self, names: Iterable[str]) -> list[Role]:
        """Fetch roles matching the supplied role names."""
        unique_names = list(dict.fromkeys(names))
        if not unique_names:
            return []
        stmt = select(Role).where(Role.name.in_(unique_names))
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def ensure_roles(self, role_specs: Iterable[tuple[str, str]]) -> list[Role]:
        """Idempotently insert any missing initial system roles and flush."""
        specs = list(role_specs)
        existing = {r.name: r for r in await self.get_by_names(name for name, _ in specs)}
        for name, description in specs:
            if name not in existing:
                role = Role(id=uuid7(), name=name, description=description)
                self._session.add(role)
                existing[name] = role
        await self._session.flush()
        return [existing[name] for name, _ in specs]
