"""Pydantic v2 request and response schemas for the Enterprise IT Service Desk."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from app.schemas.common import StrictRequestModel, StrictResponseModel


class TicketCategory(StrEnum):
    """Allowed IT Service Desk ticket categories."""

    HARDWARE = "hardware"
    SOFTWARE = "software"
    NETWORK = "network"
    ACCOUNT_ACCESS = "account_access"
    EMAIL = "email"
    OTHER = "other"


class TicketPriority(StrEnum):
    """Allowed ticket priority levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TicketStatus(StrEnum):
    """Approved IT Service Desk ticket lifecycle states."""

    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    WAITING_FOR_EMPLOYEE = "waiting_for_employee"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TicketSource(StrEnum):
    """Channel from which the ticket originated."""

    WEB = "web"
    ASSISTANT = "assistant"


class TicketEventType(StrEnum):
    """Immutable ticket timeline event types."""

    CREATED = "created"
    STATUS_CHANGED = "status_changed"
    ASSIGNED = "assigned"
    PRIORITY_CHANGED = "priority_changed"
    COMMENTED = "commented"
    AI_SUGGESTED = "ai_suggested"


class TicketUserSummary(StrictResponseModel):
    """Sanitized user summary for ticket requester, assignee, comment author, or actor."""

    id: uuid.UUID
    employee_code: str
    full_name: str
    email: str


class TicketCreateRequest(StrictRequestModel):
    """Request payload for creating a support ticket."""

    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=10000)
    category: TicketCategory
    priority: TicketPriority = TicketPriority.MEDIUM
    source: TicketSource = TicketSource.WEB
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class TicketListQuery(StrictRequestModel):
    """Query parameters for paginated ticket listing and filtering."""

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: TicketCategory | None = None
    assignee_id: uuid.UUID | None = None
    q: str | None = Field(default=None, max_length=100)


class TicketAssignRequest(StrictRequestModel):
    """IT-admin request payload to assign a ticket to an active IT administrator."""

    assignee_id: uuid.UUID


class TicketPriorityUpdateRequest(StrictRequestModel):
    """IT-admin request payload to update ticket priority."""

    priority: TicketPriority


class TicketStatusUpdateRequest(StrictRequestModel):
    """Request payload to transition a ticket along the approved lifecycle."""

    status: TicketStatus


class TicketCommentCreateRequest(StrictRequestModel):
    """Request payload to post a public comment or IT-admin internal note."""

    body: str = Field(min_length=1, max_length=5000)
    is_internal: bool = False


class TicketCommentResponse(StrictResponseModel):
    """Public or internal comment representation."""

    id: uuid.UUID
    ticket_id: uuid.UUID
    author: TicketUserSummary
    body: str
    is_internal: bool
    created_at: datetime


class TicketEventResponse(StrictResponseModel):
    """Immutable ticket timeline event representation."""

    id: uuid.UUID
    ticket_id: uuid.UUID
    actor: TicketUserSummary | None
    event_type: TicketEventType
    from_value: str | None
    to_value: str | None
    created_at: datetime


class TicketSummaryResponse(StrictResponseModel):
    """Summary representation for ticket list views."""

    id: uuid.UUID
    ticket_number: int
    title: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    source: TicketSource
    requester: TicketUserSummary
    assignee: TicketUserSummary | None
    resolved_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TicketDetailResponse(TicketSummaryResponse):
    """Detailed ticket view including description, comments, and event timeline."""

    description: str
    ai_suggestion: str | None
    workflow_execution_id: uuid.UUID | None
    comments: list[TicketCommentResponse] = Field(default_factory=list)
    events: list[TicketEventResponse] = Field(default_factory=list)
