"""Pydantic v2 response schemas for user-scoped in-app notifications."""

import uuid
from datetime import datetime

from app.schemas.common import PaginatedResponse, StrictResponseModel


class NotificationResponse(StrictResponseModel):
    """In-app notification item returned to its owning user."""

    id: uuid.UUID
    title: str
    body: str
    category: str
    resource_type: str | None
    resource_id: str | None
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class NotificationListResponse(PaginatedResponse[NotificationResponse]):
    """Paginated notification list with the user's current unread count."""

    unread_count: int


class UnreadNotificationCountResponse(StrictResponseModel):
    """Unread notification badge count for the authenticated user."""

    unread_count: int


class MarkNotificationsReadResponse(StrictResponseModel):
    """Result summary for mark-all-read operations."""

    marked_count: int
