"""Data-access repository for user-scoped in-app notifications."""

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notifications import Notification
from app.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    """Async SQLAlchemy repository for user-scoped Notification records."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Notification)

    async def create_notification(
        self, notification: Notification
    ) -> Notification:
        """Stage and flush a new notification record."""
        return await self.add(notification)

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Notification], int]:
        """Return paginated notifications strictly scoped to user_id."""
        count_stmt = select(func.count(Notification.id)).where(
            Notification.user_id == user_id
        )
        list_stmt = (
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        if unread_only:
            count_stmt = count_stmt.where(Notification.is_read.is_(False))
            list_stmt = list_stmt.where(Notification.is_read.is_(False))

        total = int((await self._session.execute(count_stmt)).scalar_one())
        items = list((await self._session.execute(list_stmt)).scalars().all())
        return items, total

    async def count_unread(self, user_id: uuid.UUID) -> int:
        """Return the number of unread notifications for user_id."""
        stmt = select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def mark_as_read(
        self,
        *,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
        read_at: datetime,
    ) -> Notification | None:
        """Mark a single notification as read if owned by user_id."""
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
        notification = (await self._session.execute(stmt)).scalar_one_or_none()
        if notification is None:
            return None
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = read_at
            await self._session.flush()
        return notification

    async def mark_all_as_read(
        self,
        *,
        user_id: uuid.UUID,
        read_at: datetime,
    ) -> int:
        """Mark all unread notifications for user_id as read and return count."""
        stmt = (
            update(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=read_at)
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)
