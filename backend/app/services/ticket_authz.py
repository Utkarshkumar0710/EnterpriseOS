"""Authorization rules for IT Service Desk tickets and internal notes."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import Department, Role, User, UserDepartment, UserRole
from app.models.tickets import SupportTicket
from app.schemas.ticket import TicketStatus
from app.security.context import ROLE_ADMIN, ActorContext
from app.services.exceptions import AuthorizationError

IT_DEPARTMENT_CODE = "IT"

_REQUESTER_ALLOWED_TRANSITIONS: frozenset[tuple[TicketStatus, TicketStatus]] = frozenset(
    {
        (TicketStatus.WAITING_FOR_EMPLOYEE, TicketStatus.IN_PROGRESS),
        (TicketStatus.RESOLVED, TicketStatus.CLOSED),
    }
)


class TicketAuthorizationService:
    """Enforces live DB-verified RBAC, ownership, and direct-report scoping."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def is_active_it_admin(self, user_id: uuid.UUID) -> bool:
        """Return True iff user is active, holds admin role, and belongs to active IT dept."""
        stmt = (
            select(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .join(UserDepartment, UserDepartment.user_id == User.id)
            .join(Department, Department.id == UserDepartment.department_id)
            .where(
                User.id == user_id,
                User.is_active.is_(True),
                Role.name == ROLE_ADMIN,
                Department.code == IT_DEPARTMENT_CODE,
                Department.is_active.is_(True),
            )
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def require_active_it_admin(self, actor: ActorContext) -> None:
        """Fail closed unless actor is currently an active IT-department Administrator."""
        if not await self.is_active_it_admin(actor.user_id):
            raise AuthorizationError(
                "Active IT Administrator privileges are required for this operation."
            )

    async def is_direct_report(
        self, *, manager_id: uuid.UUID, user_id: uuid.UUID
    ) -> bool:
        """Return True if user_id currently reports directly to manager_id."""
        stmt = (
            select(User.id)
            .where(User.id == user_id, User.manager_id == manager_id)
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def require_can_view_ticket(
        self, actor: ActorContext, ticket: SupportTicket
    ) -> bool:
        """Authorize ticket access and return whether internal notes may be viewed."""
        if await self.is_active_it_admin(actor.user_id):
            return True
        if ticket.requester_id == actor.user_id:
            return False
        if actor.is_manager and await self.is_direct_report(
            manager_id=actor.user_id, user_id=ticket.requester_id
        ):
            return False
        raise AuthorizationError("You do not have permission to access this ticket.")

    async def require_can_comment(
        self,
        actor: ActorContext,
        ticket: SupportTicket,
        *,
        is_internal: bool,
    ) -> None:
        """Authorize public comment or IT-admin internal note creation."""
        is_it_admin = await self.is_active_it_admin(actor.user_id)
        if is_internal:
            if not is_it_admin:
                raise AuthorizationError(
                    "Only active IT Administrators may create internal notes."
                )
            return

        if is_it_admin or ticket.requester_id == actor.user_id:
            return

        raise AuthorizationError(
            "You do not have permission to comment on this ticket."
        )

    async def require_can_transition_status(
        self,
        actor: ActorContext,
        ticket: SupportTicket,
        *,
        target_status: TicketStatus,
    ) -> None:
        """Authorize a ticket status transition for IT Admin or permitted requester."""
        if await self.is_active_it_admin(actor.user_id):
            return

        current_status = TicketStatus(ticket.status)
        if (
            ticket.requester_id == actor.user_id
            and (current_status, target_status) in _REQUESTER_ALLOWED_TRANSITIONS
        ):
            return

        raise AuthorizationError(
            "You do not have permission to perform this ticket status transition."
        )
