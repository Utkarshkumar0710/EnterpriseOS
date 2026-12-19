"""Data-access repository for IT Service Desk tickets, comments, and events."""

import uuid

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.identity import User
from app.models.tickets import SupportTicket, TicketComment, TicketEvent
from app.repositories.base import BaseRepository


class TicketRepository(BaseRepository[SupportTicket]):
    """Async SQLAlchemy repository for SupportTicket, TicketComment, and TicketEvent."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, SupportTicket)

    @staticmethod
    def _user_load_options() -> tuple[object, ...]:
        return (
            selectinload(SupportTicket.requester),
            selectinload(SupportTicket.assignee),
        )

    @staticmethod
    def _build_filter_clauses(
        *,
        status: str | None = None,
        priority: str | None = None,
        category: str | None = None,
        assignee_id: uuid.UUID | None = None,
        q: str | None = None,
    ) -> list[ColumnElement[bool]]:
        filters: list[ColumnElement[bool]] = []
        if status is not None:
            filters.append(SupportTicket.status == status)
        if priority is not None:
            filters.append(SupportTicket.priority == priority)
        if category is not None:
            filters.append(SupportTicket.category == category)
        if assignee_id is not None:
            filters.append(SupportTicket.assignee_id == assignee_id)
        if q:
            pattern = f"%{q.strip()}%"
            search_clauses: list[ColumnElement[bool]] = [
                SupportTicket.title.ilike(pattern),
                SupportTicket.description.ilike(pattern),
            ]
            if q.strip().isdigit():
                search_clauses.append(
                    SupportTicket.ticket_number == int(q.strip())
                )
            filters.append(or_(*search_clauses))
        return filters

    async def _execute_ticket_list(
        self,
        *,
        filters: list[ColumnElement[bool]],
        limit: int,
        offset: int,
    ) -> tuple[list[SupportTicket], int]:
        count_stmt = select(func.count(SupportTicket.id))
        list_stmt = (
            select(SupportTicket)
            .options(*self._user_load_options())  # type: ignore[arg-type]
            .order_by(SupportTicket.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        for clause in filters:
            count_stmt = count_stmt.where(clause)
            list_stmt = list_stmt.where(clause)

        total = int((await self._session.execute(count_stmt)).scalar_one())
        items = list((await self._session.execute(list_stmt)).scalars().all())
        return items, total

    async def create_ticket(self, ticket: SupportTicket) -> SupportTicket:
        """Persist a new support ticket in the current transaction and reload relations."""
        await self.add(ticket)
        loaded = await self.get_by_id_with_users(ticket.id)
        return loaded if loaded is not None else ticket

    async def get_by_id_with_users(
        self, ticket_id: uuid.UUID
    ) -> SupportTicket | None:
        """Fetch a ticket by ID with requester and assignee eager-loaded."""
        stmt = (
            select(SupportTicket)
            .where(SupportTicket.id == ticket_id)
            .options(*self._user_load_options())  # type: ignore[arg-type]
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_for_update(
        self, ticket_id: uuid.UUID
    ) -> SupportTicket | None:
        """Fetch a ticket by ID with a PostgreSQL row-level FOR UPDATE lock."""
        stmt = (
            select(SupportTicket)
            .where(SupportTicket.id == ticket_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self,
        *,
        requester_id: uuid.UUID,
        idempotency_key: str,
    ) -> SupportTicket | None:
        """Find a ticket by idempotency key scoped to the given requester."""
        stmt = (
            select(SupportTicket)
            .where(
                SupportTicket.requester_id == requester_id,
                SupportTicket.idempotency_key == idempotency_key,
            )
            .options(*self._user_load_options())  # type: ignore[arg-type]
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def idempotency_key_exists(self, idempotency_key: str) -> bool:
        """Return True if an idempotency key is already in use by any ticket."""
        stmt = (
            select(SupportTicket.id)
            .where(SupportTicket.idempotency_key == idempotency_key)
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def list_tickets(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        requester_id: uuid.UUID | None = None,
        status: str | None = None,
        priority: str | None = None,
        category: str | None = None,
        assignee_id: uuid.UUID | None = None,
        q: str | None = None,
    ) -> tuple[list[SupportTicket], int]:
        """List tickets with pagination and SQL-level filters."""
        filters = self._build_filter_clauses(
            status=status,
            priority=priority,
            category=category,
            assignee_id=assignee_id,
            q=q,
        )
        if requester_id is not None:
            filters.append(SupportTicket.requester_id == requester_id)
        return await self._execute_ticket_list(
            filters=filters, limit=limit, offset=offset
        )

    async def list_direct_report_tickets(
        self,
        *,
        manager_id: uuid.UUID,
        include_own: bool = True,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
        priority: str | None = None,
        category: str | None = None,
        assignee_id: uuid.UUID | None = None,
        q: str | None = None,
    ) -> tuple[list[SupportTicket], int]:
        """List tickets for a manager's direct reports (and optionally own tickets)."""
        filters = self._build_filter_clauses(
            status=status,
            priority=priority,
            category=category,
            assignee_id=assignee_id,
            q=q,
        )
        direct_reports_subq = select(User.id).where(User.manager_id == manager_id)
        if include_own:
            filters.append(
                or_(
                    SupportTicket.requester_id == manager_id,
                    SupportTicket.requester_id.in_(direct_reports_subq),
                )
            )
        else:
            filters.append(SupportTicket.requester_id.in_(direct_reports_subq))
        return await self._execute_ticket_list(
            filters=filters, limit=limit, offset=offset
        )

    async def add_comment(self, comment: TicketComment) -> TicketComment:
        """Persist a ticket comment and eager-load its author."""
        self._session.add(comment)
        await self._session.flush()
        stmt = (
            select(TicketComment)
            .where(TicketComment.id == comment.id)
            .options(selectinload(TicketComment.author))
        )
        result = await self._session.execute(stmt)
        loaded = result.scalar_one_or_none()
        return loaded if loaded is not None else comment

    async def list_comments(
        self,
        ticket_id: uuid.UUID,
        *,
        include_internal: bool = False,
    ) -> list[TicketComment]:
        """List ticket comments with SQL-level internal-note filtering."""
        stmt = (
            select(TicketComment)
            .where(TicketComment.ticket_id == ticket_id)
            .options(selectinload(TicketComment.author))
            .order_by(TicketComment.created_at.asc())
        )
        if not include_internal:
            stmt = stmt.where(TicketComment.is_internal.is_(False))
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def add_event(self, event: TicketEvent) -> TicketEvent:
        """Append an immutable ticket timeline event."""
        self._session.add(event)
        await self._session.flush()
        stmt = (
            select(TicketEvent)
            .where(TicketEvent.id == event.id)
            .options(selectinload(TicketEvent.actor))
        )
        result = await self._session.execute(stmt)
        loaded = result.scalar_one_or_none()
        return loaded if loaded is not None else event

    async def list_events(
        self,
        ticket_id: uuid.UUID,
        *,
        include_internal: bool = False,
    ) -> list[TicketEvent]:
        """List immutable timeline events with SQL-level internal-comment filtering."""
        stmt = (
            select(TicketEvent)
            .where(TicketEvent.ticket_id == ticket_id)
            .options(selectinload(TicketEvent.actor))
            .order_by(TicketEvent.created_at.asc())
        )
        if not include_internal:
            stmt = stmt.where(
                or_(
                    TicketEvent.event_type != "commented",
                    TicketEvent.to_value.is_distinct_from("internal"),
                )
            )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
