"""Append-only audit log repository."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.identity import User
from app.repositories.base import BaseRepository


class AuditRepository(BaseRepository[AuditLog]):
    """Data-access repository for append-only audit log records."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AuditLog)

    async def record(self, entry: AuditLog) -> AuditLog:
        """Insert and flush an audit log entry within the active transaction."""
        return await self.add(entry)

    async def list_audit_logs(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        actor_user_id: uuid.UUID | None = None,
        action: str | None = None,
        category: str | None = None,
        outcome: str | None = None,
        resource_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        q: str | None = None,
    ) -> tuple[list[tuple[AuditLog, str | None]], int]:
        """List audit logs with optional filters and actor email resolution."""
        filters = []
        if actor_user_id is not None:
            filters.append(AuditLog.actor_user_id == actor_user_id)
        if action:
            filters.append(AuditLog.action.ilike(f"%{action.strip()}%"))
        if category:
            filters.append(AuditLog.category == category.strip())
        if outcome:
            filters.append(AuditLog.outcome == outcome.strip())
        if resource_type:
            filters.append(AuditLog.resource_type.ilike(f"%{resource_type.strip()}%"))
        if date_from is not None:
            filters.append(AuditLog.occurred_at >= date_from)
        if date_to is not None:
            filters.append(AuditLog.occurred_at <= date_to)
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            filters.append(
                or_(
                    AuditLog.action.ilike(pattern),
                    AuditLog.resource_type.ilike(pattern),
                    AuditLog.resource_id.ilike(pattern),
                    AuditLog.actor_agent.ilike(pattern),
                    User.email.ilike(pattern),
                )
            )

        count_stmt = (
            select(func.count(AuditLog.id))
            .select_from(AuditLog)
            .outerjoin(User, User.id == AuditLog.actor_user_id)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(AuditLog, User.email)
            .outerjoin(User, User.id == AuditLog.actor_user_id)
            .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if filters:
            stmt = stmt.where(*filters)
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows], total
