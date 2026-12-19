"""Append-only audit log repository."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.repositories.base import BaseRepository


class AuditRepository(BaseRepository[AuditLog]):
    """Data-access repository for append-only audit log records."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AuditLog)

    async def record(self, entry: AuditLog) -> AuditLog:
        """Insert and flush an audit log entry within the active transaction."""
        return await self.add(entry)
