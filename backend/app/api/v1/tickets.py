"""IT Service Desk ticket endpoints (/api/v1/tickets)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.redis import get_redis_client
from app.schemas.common import PaginatedResponse
from app.schemas.ticket import (
    TicketAssignRequest,
    TicketCategory,
    TicketCommentCreateRequest,
    TicketCommentResponse,
    TicketCreateRequest,
    TicketDetailResponse,
    TicketEventResponse,
    TicketListQuery,
    TicketPriority,
    TicketPriorityUpdateRequest,
    TicketStatus,
    TicketStatusUpdateRequest,
    TicketSummaryResponse,
)
from app.security.context import ActorContext
from app.security.rate_limit import enforce_ticket_write_rate_limit
from app.services.ticket_service import TicketService

router = APIRouter(prefix="/tickets", tags=["tickets"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
RedisDep = Annotated[Redis, Depends(get_redis_client)]


@router.post(
    "",
    response_model=TicketDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_ticket(
    payload: TicketCreateRequest,
    actor: ActorDep,
    session: SessionDep,
    redis_client: RedisDep,
) -> TicketDetailResponse:
    """Create a support ticket for the authenticated user."""
    await enforce_ticket_write_rate_limit(
        redis_client,
        user_id=actor.user_id,
        settings=get_settings(),
    )
    return await TicketService(session).create_ticket(actor, payload)


@router.get("", response_model=PaginatedResponse[TicketSummaryResponse])
async def list_tickets(
    actor: ActorDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assignee_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedResponse[TicketSummaryResponse]:
    """List tickets scoped to the authenticated actor's role."""
    query = TicketListQuery(
        limit=limit,
        offset=offset,
        status=status_filter,
        priority=priority,
        category=category,
        assignee_id=assignee_id,
        q=q,
    )
    return await TicketService(session).list_tickets(actor, query)


@router.get("/{ticket_id}", response_model=TicketDetailResponse)
async def get_ticket(
    ticket_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> TicketDetailResponse:
    """Retrieve ticket details, role-filtered comments, and event timeline."""
    return await TicketService(session).get_ticket(actor, ticket_id)


@router.patch("/{ticket_id}/assign", response_model=TicketDetailResponse)
async def assign_ticket(
    ticket_id: uuid.UUID,
    payload: TicketAssignRequest,
    actor: ActorDep,
    session: SessionDep,
) -> TicketDetailResponse:
    """Assign a ticket to an active IT Administrator (IT-Admin only)."""
    return await TicketService(session).assign_ticket(actor, ticket_id, payload)


@router.patch("/{ticket_id}/priority", response_model=TicketDetailResponse)
async def update_ticket_priority(
    ticket_id: uuid.UUID,
    payload: TicketPriorityUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> TicketDetailResponse:
    """Update ticket priority (IT-Admin only)."""
    return await TicketService(session).update_priority(actor, ticket_id, payload)


@router.patch("/{ticket_id}/status", response_model=TicketDetailResponse)
async def transition_ticket_status(
    ticket_id: uuid.UUID,
    payload: TicketStatusUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> TicketDetailResponse:
    """Transition a ticket along the approved lifecycle."""
    return await TicketService(session).transition_status(actor, ticket_id, payload)


@router.post(
    "/{ticket_id}/comments",
    response_model=TicketCommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_ticket_comment(
    ticket_id: uuid.UUID,
    payload: TicketCommentCreateRequest,
    actor: ActorDep,
    session: SessionDep,
    redis_client: RedisDep,
) -> TicketCommentResponse:
    """Post a public comment or IT-admin internal note on a ticket."""
    await enforce_ticket_write_rate_limit(
        redis_client,
        user_id=actor.user_id,
        settings=get_settings(),
    )
    return await TicketService(session).add_comment(actor, ticket_id, payload)


@router.get("/{ticket_id}/events", response_model=list[TicketEventResponse])
async def list_ticket_events(
    ticket_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> list[TicketEventResponse]:
    """Return chronological timeline events for an authorized ticket."""
    return await TicketService(session).list_events(actor, ticket_id)
