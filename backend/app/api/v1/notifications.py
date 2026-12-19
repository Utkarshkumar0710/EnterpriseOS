"""User-scoped in-app notification endpoints (/api/v1/notifications)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.notification import (
    MarkNotificationsReadResponse,
    NotificationListResponse,
    NotificationResponse,
    UnreadNotificationCountResponse,
)
from app.security.context import ActorContext
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    actor: ActorDep,
    session: SessionDep,
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationListResponse:
    """List notifications belonging to the authenticated user."""
    return await NotificationService(session).list_notifications(
        actor, unread_only=unread_only, limit=limit, offset=offset
    )


@router.get("/unread-count", response_model=UnreadNotificationCountResponse)
async def get_unread_notification_count(
    actor: ActorDep,
    session: SessionDep,
) -> UnreadNotificationCountResponse:
    """Return the authenticated user's unread notification count."""
    return await NotificationService(session).get_unread_count(actor)


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_as_read(
    notification_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> NotificationResponse:
    """Mark one notification owned by the authenticated user as read."""
    return await NotificationService(session).mark_as_read(actor, notification_id)


@router.post("/read-all", response_model=MarkNotificationsReadResponse)
async def mark_all_notifications_as_read(
    actor: ActorDep,
    session: SessionDep,
) -> MarkNotificationsReadResponse:
    """Mark all unread notifications owned by the authenticated user as read."""
    return await NotificationService(session).mark_all_as_read(actor)
