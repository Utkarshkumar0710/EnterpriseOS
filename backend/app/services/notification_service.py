"""User-scoped in-app notification service."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.notifications import Notification
from app.repositories.notification_repository import NotificationRepository
from app.schemas.notification import (
    MarkNotificationsReadResponse,
    NotificationListResponse,
    NotificationResponse,
    UnreadNotificationCountResponse,
)
from app.security.context import ActorContext
from app.services.exceptions import NotFoundError


def _to_notification_response(notification: Notification) -> NotificationResponse:
    return NotificationResponse(
        id=notification.id,
        title=notification.title,
        body=notification.body,
        category=notification.category,
        resource_type=notification.resource_type,
        resource_id=notification.resource_id,
        is_read=notification.is_read,
        read_at=notification.read_at,
        created_at=notification.created_at,
    )


class NotificationService:
    """Manages user-scoped notifications and transactional notification staging."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = NotificationRepository(session)

    async def notify_user(
        self,
        *,
        user_id: uuid.UUID,
        title: str,
        body: str,
        category: str = "ticket",
        resource_type: str | None = "ticket",
        resource_id: str | None = None,
    ) -> Notification:
        """Stage a notification in the caller's active transaction without committing."""
        notification = Notification(
            id=uuid7(),
            user_id=user_id,
            title=title,
            body=body,
            category=category,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        return await self._repo.create_notification(notification)

    async def list_notifications(
        self,
        actor: ActorContext,
        *,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> NotificationListResponse:
        """List notifications belonging to the authenticated actor."""
        items, total = await self._repo.list_for_user(
            actor.user_id, unread_only=unread_only, limit=limit, offset=offset
        )
        unread_count = await self._repo.count_unread(actor.user_id)
        return NotificationListResponse(
            items=[_to_notification_response(item) for item in items],
            total=total,
            limit=limit,
            offset=offset,
            unread_count=unread_count,
        )

    async def get_unread_count(
        self, actor: ActorContext
    ) -> UnreadNotificationCountResponse:
        """Return the unread notification count for the authenticated actor."""
        count = await self._repo.count_unread(actor.user_id)
        return UnreadNotificationCountResponse(unread_count=count)

    async def mark_as_read(
        self, actor: ActorContext, notification_id: uuid.UUID
    ) -> NotificationResponse:
        """Mark one notification owned by the actor as read."""
        notification = await self._repo.mark_as_read(
            notification_id=notification_id,
            user_id=actor.user_id,
            read_at=datetime.now(UTC),
        )
        if notification is None:
            raise NotFoundError("Notification was not found.")
        await self._session.commit()
        return _to_notification_response(notification)

    async def mark_all_as_read(
        self, actor: ActorContext
    ) -> MarkNotificationsReadResponse:
        """Mark all unread notifications owned by the actor as read."""
        marked = await self._repo.mark_all_as_read(
            user_id=actor.user_id,
            read_at=datetime.now(UTC),
        )
        await self._session.commit()
        return MarkNotificationsReadResponse(marked_count=marked)
