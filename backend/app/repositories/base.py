"""Base async repository helpers (data access only, no business logic)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base


class BaseRepository[ModelT: Base]:
    """Reusable async SQLAlchemy repository for single-entity CRUD primitives."""

    def __init__(self, session: AsyncSession, model: type[ModelT]) -> None:
        self._session = session
        self._model = model

    async def get_by_id(self, entity_id: object) -> ModelT | None:
        """Fetch an entity by primary key."""
        return await self._session.get(self._model, entity_id)

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        """Return a bounded page of entities."""
        stmt = select(self._model).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def add(self, instance: ModelT) -> ModelT:
        """Stage a new ORM instance in the current session."""
        self._session.add(instance)
        await self._session.flush()
        return instance
