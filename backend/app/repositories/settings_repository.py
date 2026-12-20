"""Repository for non-secret system_settings records."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import SystemSetting
from app.repositories.base import BaseRepository


class SettingsRepository(BaseRepository[SystemSetting]):
    """Async repository for system_settings table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, SystemSetting)

    async def list_settings(self) -> list[SystemSetting]:
        """Return all persisted system settings ordered by key."""
        stmt = select(SystemSetting).order_by(SystemSetting.key.asc())
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_key(self, key: str) -> SystemSetting | None:
        """Fetch a single setting by primary key."""
        stmt = select(SystemSetting).where(SystemSetting.key == key)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert(
        self,
        *,
        key: str,
        value: dict[str, Any],
        updated_by: uuid.UUID,
    ) -> SystemSetting:
        """Create or update a non-secret setting row."""
        existing = await self.get_by_key(key)
        if existing is None:
            row = SystemSetting(
                key=key,
                value=value,
                updated_by=updated_by,
                updated_at=datetime.now(UTC),
            )
            return await self.add(row)
        existing.value = value
        existing.updated_by = updated_by
        existing.updated_at = datetime.now(UTC)
        await self._session.flush()
        return existing
