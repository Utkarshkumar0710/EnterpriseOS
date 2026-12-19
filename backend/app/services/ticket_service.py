"""Enterprise IT Service Desk domain service: lifecycle, comments, events, and audit."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.identity import User
from app.models.tickets import SupportTicket, TicketComment, TicketEvent
from app.repositories.ticket_repository import TicketRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.ticket import (
    TicketAssignRequest,
    TicketCategory,
    TicketCommentCreateRequest,
    TicketCommentResponse,
    TicketCreateRequest,
    TicketDetailResponse,
    TicketEventResponse,
    TicketEventType,
    TicketListQuery,
    TicketPriority,
    TicketPriorityUpdateRequest,
    TicketSource,
    TicketStatus,
    TicketStatusUpdateRequest,
    TicketSummaryResponse,
    TicketUserSummary,
)
from app.security.context import ActorContext
from app.services.audit_service import AuditService
from app.services.exceptions import ConflictError, NotFoundError, ValidationError
from app.services.notification_service import NotificationService
from app.services.ticket_authz import TicketAuthorizationService

_ALLOWED_TRANSITIONS: dict[TicketStatus, frozenset[TicketStatus]] = {
    TicketStatus.OPEN: frozenset({TicketStatus.ASSIGNED}),
    TicketStatus.ASSIGNED: frozenset({TicketStatus.IN_PROGRESS}),
    TicketStatus.IN_PROGRESS: frozenset(
        {TicketStatus.WAITING_FOR_EMPLOYEE, TicketStatus.RESOLVED}
    ),
    TicketStatus.WAITING_FOR_EMPLOYEE: frozenset({TicketStatus.IN_PROGRESS}),
    TicketStatus.RESOLVED: frozenset({TicketStatus.CLOSED}),
    TicketStatus.CLOSED: frozenset(),
}


def _to_user_summary(user: User) -> TicketUserSummary:
    return TicketUserSummary(
        id=user.id,
        employee_code=user.employee_code,
        full_name=user.full_name,
        email=user.email,
    )


def _to_comment_response(comment: TicketComment) -> TicketCommentResponse:
    return TicketCommentResponse(
        id=comment.id,
        ticket_id=comment.ticket_id,
        author=_to_user_summary(comment.author),
        body=comment.body,
        is_internal=comment.is_internal,
        created_at=comment.created_at,
    )


def _to_event_response(event: TicketEvent) -> TicketEventResponse:
    return TicketEventResponse(
        id=event.id,
        ticket_id=event.ticket_id,
        actor=_to_user_summary(event.actor) if event.actor is not None else None,
        event_type=TicketEventType(event.event_type),
        from_value=event.from_value,
        to_value=event.to_value,
        created_at=event.created_at,
    )


def _to_summary_response(ticket: SupportTicket) -> TicketSummaryResponse:
    return TicketSummaryResponse(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        title=ticket.title,
        category=TicketCategory(ticket.category),
        priority=TicketPriority(ticket.priority),
        status=TicketStatus(ticket.status),
        source=TicketSource(ticket.source),
        requester=_to_user_summary(ticket.requester),
        assignee=_to_user_summary(ticket.assignee) if ticket.assignee else None,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def _to_detail_response(
    ticket: SupportTicket,
    *,
    comments: list[TicketComment],
    events: list[TicketEvent],
) -> TicketDetailResponse:
    summary = _to_summary_response(ticket)
    return TicketDetailResponse(
        **summary.model_dump(),
        description=ticket.description,
        ai_suggestion=ticket.ai_suggestion,
        workflow_execution_id=ticket.workflow_execution_id,
        comments=[_to_comment_response(c) for c in comments],
        events=[_to_event_response(e) for e in events],
    )


class TicketService:
    """Manages IT Service Desk tickets, lifecycle transitions, comments, and events."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tickets = TicketRepository(session)
        self._users = UserRepository(session)
        self._authz = TicketAuthorizationService(session)
        self._notifications = NotificationService(session)
        self._audit = AuditService(session)

    async def _reload_detail(
        self, ticket_id: uuid.UUID, *, include_internal: bool
    ) -> TicketDetailResponse:
        ticket = await self._tickets.get_by_id_with_users(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")
        comments = await self._tickets.list_comments(
            ticket_id, include_internal=include_internal
        )
        events = await self._tickets.list_events(
            ticket_id, include_internal=include_internal
        )
        return _to_detail_response(ticket, comments=comments, events=events)

    async def create_ticket(
        self, actor: ActorContext, payload: TicketCreateRequest
    ) -> TicketDetailResponse:
        """Create a support ticket for the authenticated actor with idempotency support."""
        if payload.idempotency_key is not None:
            existing = await self._tickets.get_by_idempotency_key(
                requester_id=actor.user_id,
                idempotency_key=payload.idempotency_key,
            )
            if existing is not None:
                include_internal = await self._authz.is_active_it_admin(actor.user_id)
                return await self._reload_detail(
                    existing.id, include_internal=include_internal
                )
            if await self._tickets.idempotency_key_exists(payload.idempotency_key):
                raise ConflictError("Idempotency key is already in use.")

        ticket = SupportTicket(
            id=uuid7(),
            requester_id=actor.user_id,
            title=payload.title,
            description=payload.description,
            category=payload.category.value,
            priority=payload.priority.value,
            status=TicketStatus.OPEN.value,
            source=payload.source.value,
            idempotency_key=payload.idempotency_key,
        )
        try:
            created = await self._tickets.create_ticket(ticket)
        except IntegrityError as exc:
            await self._session.rollback()
            if payload.idempotency_key is not None:
                existing = await self._tickets.get_by_idempotency_key(
                    requester_id=actor.user_id,
                    idempotency_key=payload.idempotency_key,
                )
                if existing is not None:
                    include_internal = await self._authz.is_active_it_admin(
                        actor.user_id
                    )
                    return await self._reload_detail(
                        existing.id, include_internal=include_internal
                    )
                raise ConflictError("Idempotency key is already in use.") from exc
            raise exc

        await self._tickets.add_event(
            TicketEvent(
                id=uuid7(),
                ticket_id=created.id,
                actor_id=actor.user_id,
                event_type=TicketEventType.CREATED.value,
                to_value=TicketStatus.OPEN.value,
            )
        )
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="ticket.created",
            category="user_action",
            outcome="success",
            resource_type="ticket",
            resource_id=str(created.id),
            details={
                "ticket_number": created.ticket_number,
                "category": created.category,
                "priority": created.priority,
            },
        )
        await self._session.commit()
        include_internal = await self._authz.is_active_it_admin(actor.user_id)
        return await self._reload_detail(
            created.id, include_internal=include_internal
        )

    async def list_tickets(
        self, actor: ActorContext, query: TicketListQuery
    ) -> PaginatedResponse[TicketSummaryResponse]:
        """List tickets scoped to the actor's role (IT Admin, Manager, or Employee)."""
        status_val = query.status.value if query.status is not None else None
        priority_val = query.priority.value if query.priority is not None else None
        category_val = query.category.value if query.category is not None else None

        if await self._authz.is_active_it_admin(actor.user_id):
            items, total = await self._tickets.list_tickets(
                limit=query.limit,
                offset=query.offset,
                status=status_val,
                priority=priority_val,
                category=category_val,
                assignee_id=query.assignee_id,
                q=query.q,
            )
        elif actor.is_manager:
            items, total = await self._tickets.list_direct_report_tickets(
                manager_id=actor.user_id,
                include_own=True,
                limit=query.limit,
                offset=query.offset,
                status=status_val,
                priority=priority_val,
                category=category_val,
                assignee_id=query.assignee_id,
                q=query.q,
            )
        else:
            items, total = await self._tickets.list_tickets(
                limit=query.limit,
                offset=query.offset,
                requester_id=actor.user_id,
                status=status_val,
                priority=priority_val,
                category=category_val,
                assignee_id=query.assignee_id,
                q=query.q,
            )

        return PaginatedResponse[TicketSummaryResponse](
            items=[_to_summary_response(item) for item in items],
            total=total,
            limit=query.limit,
            offset=query.offset,
        )

    async def get_ticket(
        self, actor: ActorContext, ticket_id: uuid.UUID
    ) -> TicketDetailResponse:
        """Retrieve ticket details, comments (filtered by role), and event timeline."""
        ticket = await self._tickets.get_by_id_with_users(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")
        can_view_internal = await self._authz.require_can_view_ticket(actor, ticket)
        comments = await self._tickets.list_comments(
            ticket_id, include_internal=can_view_internal
        )
        events = await self._tickets.list_events(
            ticket_id, include_internal=can_view_internal
        )
        return _to_detail_response(ticket, comments=comments, events=events)

    async def assign_ticket(
        self,
        actor: ActorContext,
        ticket_id: uuid.UUID,
        payload: TicketAssignRequest,
    ) -> TicketDetailResponse:
        """Assign a ticket to an active IT Administrator (IT-Admin only)."""
        await self._authz.require_active_it_admin(actor)

        target_assignee = await self._users.get_by_id(payload.assignee_id)
        if target_assignee is None:
            raise NotFoundError("Target assignee user was not found.")
        if not await self._authz.is_active_it_admin(payload.assignee_id):
            raise ValidationError(
                "Tickets may only be assigned to active IT Administrators."
            )

        ticket = await self._tickets.get_by_id_for_update(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")
        if ticket.status in {TicketStatus.RESOLVED.value, TicketStatus.CLOSED.value}:
            raise ValidationError(
                "Resolved or closed tickets cannot be reassigned."
            )

        previous_assignee_id = str(ticket.assignee_id) if ticket.assignee_id else None
        ticket.assignee_id = payload.assignee_id

        if ticket.status == TicketStatus.OPEN.value:
            ticket.status = TicketStatus.ASSIGNED.value
            await self._tickets.add_event(
                TicketEvent(
                    id=uuid7(),
                    ticket_id=ticket.id,
                    actor_id=actor.user_id,
                    event_type=TicketEventType.STATUS_CHANGED.value,
                    from_value=TicketStatus.OPEN.value,
                    to_value=TicketStatus.ASSIGNED.value,
                )
            )

        await self._tickets.add_event(
            TicketEvent(
                id=uuid7(),
                ticket_id=ticket.id,
                actor_id=actor.user_id,
                event_type=TicketEventType.ASSIGNED.value,
                from_value=previous_assignee_id,
                to_value=str(payload.assignee_id),
            )
        )

        if payload.assignee_id != actor.user_id:
            await self._notifications.notify_user(
                user_id=payload.assignee_id,
                title=f"Ticket #{ticket.ticket_number} Assigned",
                body=f"You have been assigned ticket: {ticket.title}",
                resource_id=str(ticket.id),
            )
        if ticket.requester_id not in {actor.user_id, payload.assignee_id}:
            await self._notifications.notify_user(
                user_id=ticket.requester_id,
                title=f"Ticket #{ticket.ticket_number} Assigned",
                body=f"Your ticket '{ticket.title}' has been assigned to IT support.",
                resource_id=str(ticket.id),
            )

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="ticket.assigned",
            category="user_action",
            outcome="success",
            resource_type="ticket",
            resource_id=str(ticket.id),
            details={
                "ticket_number": ticket.ticket_number,
                "from_assignee_id": previous_assignee_id,
                "to_assignee_id": str(payload.assignee_id),
            },
        )
        await self._session.commit()
        self._session.expire(ticket)
        return await self._reload_detail(ticket_id, include_internal=True)

    async def update_priority(
        self,
        actor: ActorContext,
        ticket_id: uuid.UUID,
        payload: TicketPriorityUpdateRequest,
    ) -> TicketDetailResponse:
        """Update ticket priority (active IT Administrator only)."""
        await self._authz.require_active_it_admin(actor)

        ticket = await self._tickets.get_by_id_for_update(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")
        if ticket.status == TicketStatus.CLOSED.value:
            raise ValidationError("Closed tickets cannot change priority.")

        previous_priority = ticket.priority
        if previous_priority != payload.priority.value:
            ticket.priority = payload.priority.value
            await self._tickets.add_event(
                TicketEvent(
                    id=uuid7(),
                    ticket_id=ticket.id,
                    actor_id=actor.user_id,
                    event_type=TicketEventType.PRIORITY_CHANGED.value,
                    from_value=previous_priority,
                    to_value=payload.priority.value,
                )
            )
            await self._audit.log_event(
                actor_user_id=actor.user_id,
                action="ticket.priority_changed",
                category="user_action",
                outcome="success",
                resource_type="ticket",
                resource_id=str(ticket.id),
                details={
                    "ticket_number": ticket.ticket_number,
                    "from_priority": previous_priority,
                    "to_priority": payload.priority.value,
                },
            )
            await self._session.commit()
            self._session.expire(ticket)

        return await self._reload_detail(ticket_id, include_internal=True)

    async def transition_status(
        self,
        actor: ActorContext,
        ticket_id: uuid.UUID,
        payload: TicketStatusUpdateRequest,
    ) -> TicketDetailResponse:
        """Transition a ticket along the approved lifecycle with row locking."""
        ticket = await self._tickets.get_by_id_for_update(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")

        await self._authz.require_can_transition_status(
            actor, ticket, target_status=payload.status
        )

        current_status = TicketStatus(ticket.status)
        if payload.status not in _ALLOWED_TRANSITIONS[current_status]:
            raise ValidationError(
                f"Invalid status transition from '{current_status.value}' "
                f"to '{payload.status.value}'."
            )

        now = datetime.now(UTC)
        ticket.status = payload.status.value
        if payload.status == TicketStatus.RESOLVED:
            ticket.resolved_at = now
        elif payload.status == TicketStatus.CLOSED:
            ticket.closed_at = now

        await self._tickets.add_event(
            TicketEvent(
                id=uuid7(),
                ticket_id=ticket.id,
                actor_id=actor.user_id,
                event_type=TicketEventType.STATUS_CHANGED.value,
                from_value=current_status.value,
                to_value=payload.status.value,
            )
        )

        if actor.user_id != ticket.requester_id:
            await self._notifications.notify_user(
                user_id=ticket.requester_id,
                title=f"Ticket #{ticket.ticket_number} Status Updated",
                body=(
                    f"Ticket '{ticket.title}' moved from "
                    f"{current_status.value} to {payload.status.value}."
                ),
                resource_id=str(ticket.id),
            )
        elif ticket.assignee_id is not None and ticket.assignee_id != actor.user_id:
            await self._notifications.notify_user(
                user_id=ticket.assignee_id,
                title=f"Ticket #{ticket.ticket_number} Updated by Requester",
                body=(
                    f"Ticket '{ticket.title}' moved from "
                    f"{current_status.value} to {payload.status.value}."
                ),
                resource_id=str(ticket.id),
            )

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="ticket.status_changed",
            category="user_action",
            outcome="success",
            resource_type="ticket",
            resource_id=str(ticket.id),
            details={
                "ticket_number": ticket.ticket_number,
                "from_status": current_status.value,
                "to_status": payload.status.value,
            },
        )
        await self._session.commit()
        self._session.expire(ticket)
        include_internal = await self._authz.is_active_it_admin(actor.user_id)
        return await self._reload_detail(
            ticket_id, include_internal=include_internal
        )

    async def add_comment(
        self,
        actor: ActorContext,
        ticket_id: uuid.UUID,
        payload: TicketCommentCreateRequest,
    ) -> TicketCommentResponse:
        """Add a public comment or IT-admin internal note to a ticket."""
        ticket = await self._tickets.get_by_id_for_update(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")

        await self._authz.require_can_comment(
            actor, ticket, is_internal=payload.is_internal
        )
        if ticket.status == TicketStatus.CLOSED.value:
            raise ValidationError("Cannot add comments to a closed ticket.")

        comment = await self._tickets.add_comment(
            TicketComment(
                id=uuid7(),
                ticket_id=ticket.id,
                author_id=actor.user_id,
                body=payload.body,
                is_internal=payload.is_internal,
            )
        )
        await self._tickets.add_event(
            TicketEvent(
                id=uuid7(),
                ticket_id=ticket.id,
                actor_id=actor.user_id,
                event_type=TicketEventType.COMMENTED.value,
                to_value="internal" if payload.is_internal else "public",
            )
        )

        if not payload.is_internal:
            if actor.user_id != ticket.requester_id:
                await self._notifications.notify_user(
                    user_id=ticket.requester_id,
                    title=f"New Comment on Ticket #{ticket.ticket_number}",
                    body=f"IT support commented on '{ticket.title}'.",
                    resource_id=str(ticket.id),
                )
            elif (
                ticket.assignee_id is not None
                and ticket.assignee_id != actor.user_id
            ):
                await self._notifications.notify_user(
                    user_id=ticket.assignee_id,
                    title=f"New Reply on Ticket #{ticket.ticket_number}",
                    body=f"Requester commented on '{ticket.title}'.",
                    resource_id=str(ticket.id),
                )

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="ticket.commented",
            category="user_action",
            outcome="success",
            resource_type="ticket",
            resource_id=str(ticket.id),
            details={
                "ticket_number": ticket.ticket_number,
                "comment_id": str(comment.id),
                "is_internal": payload.is_internal,
            },
        )
        await self._session.commit()
        return _to_comment_response(comment)

    async def list_events(
        self, actor: ActorContext, ticket_id: uuid.UUID
    ) -> list[TicketEventResponse]:
        """Return chronological timeline events for an authorized ticket."""
        ticket = await self._tickets.get_by_id_with_users(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket was not found.")
        can_view_internal = await self._authz.require_can_view_ticket(actor, ticket)
        events = await self._tickets.list_events(
            ticket_id, include_internal=can_view_internal
        )
        return [_to_event_response(event) for event in events]
