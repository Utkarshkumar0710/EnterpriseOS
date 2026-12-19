"""Repository for ApprovalRequest, ApprovalDecision, AccessGrant, and scoped requests."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.identity import Department, User, UserDepartment
from app.models.workflows import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
)
from app.repositories.base import BaseRepository


class ApprovalRepository(BaseRepository[ApprovalRequest]):
    """Data-access operations for approval requests, immutable decisions, and grants."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, ApprovalRequest)

    async def create_approval_request(
        self, approval: ApprovalRequest
    ) -> ApprovalRequest:
        """Persist a new ApprovalRequest row."""
        return await self.add(approval)

    async def get_approval_with_relations(
        self, approval_id: uuid.UUID
    ) -> ApprovalRequest | None:
        """Fetch an ApprovalRequest with its AccessRequest and requester loaded."""
        stmt = (
            select(ApprovalRequest)
            .where(ApprovalRequest.id == approval_id)
            .options(
                selectinload(ApprovalRequest.access_request).selectinload(
                    AccessRequest.requester
                )
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_approval_by_access_request(
        self, access_request_id: uuid.UUID
    ) -> ApprovalRequest | None:
        """Fetch ApprovalRequest by its unique access_request_id."""
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.access_request_id == access_request_id
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def lock_access_and_approval(
        self, approval_id: uuid.UUID
    ) -> tuple[AccessRequest, ApprovalRequest] | None:
        """Lock AccessRequest then ApprovalRequest in consistent order (FOR UPDATE)."""
        apr_lookup = (
            await self._session.execute(
                select(ApprovalRequest.access_request_id).where(
                    ApprovalRequest.id == approval_id
                )
            )
        ).scalar_one_or_none()
        if apr_lookup is None:
            return None

        access_req = (
            await self._session.execute(
                select(AccessRequest)
                .where(AccessRequest.id == apr_lookup)
                .options(selectinload(AccessRequest.requester))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if access_req is None:
            return None

        approval_req = (
            await self._session.execute(
                select(ApprovalRequest)
                .where(ApprovalRequest.id == approval_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if approval_req is None:
            return None

        return access_req, approval_req

    async def lock_access_request_for_execution(
        self, access_request_id: uuid.UUID
    ) -> tuple[AccessRequest, ApprovalRequest, ApprovalDecision | None] | None:
        """Lock AccessRequest, ApprovalRequest, and read ApprovalDecision in lock order."""
        access_req = (
            await self._session.execute(
                select(AccessRequest)
                .where(AccessRequest.id == access_request_id)
                .options(selectinload(AccessRequest.requester))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if access_req is None:
            return None

        approval_req = (
            await self._session.execute(
                select(ApprovalRequest)
                .where(ApprovalRequest.access_request_id == access_request_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if approval_req is None:
            return None

        decision = (
            await self._session.execute(
                select(ApprovalDecision).where(
                    ApprovalDecision.approval_request_id == approval_req.id
                )
            )
        ).scalar_one_or_none()
        return access_req, approval_req, decision

    async def list_approvals(
        self,
        *,
        manager_actor_id: uuid.UUID | None = None,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ApprovalRequest], int]:
        """List approval tasks for org-wide Admin or currently authorized Manager."""
        filters = []
        if manager_actor_id is not None:
            dept_head_match = select(UserDepartment.user_id).join(
                Department, Department.id == UserDepartment.department_id
            ).where(
                UserDepartment.user_id == AccessRequest.requester_user_id,
                UserDepartment.is_primary.is_(True),
                Department.is_active.is_(True),
                Department.head_user_id == manager_actor_id,
            )
            direct_mgr_match = select(User.id).where(
                User.id == AccessRequest.requester_user_id,
                User.manager_id == manager_actor_id,
            )
            filters.append(AccessRequest.requester_user_id != manager_actor_id)
            filters.append(
                or_(
                    AccessRequest.requester_user_id.in_(direct_mgr_match),
                    and_(
                        ApprovalRequest.assigned_approver_id == manager_actor_id,
                        AccessRequest.requester_user_id.in_(dept_head_match),
                    ),
                )
            )
        if status is not None:
            filters.append(ApprovalRequest.status == status)

        count_stmt = (
            select(func.count(ApprovalRequest.id))
            .join(AccessRequest, AccessRequest.id == ApprovalRequest.access_request_id)
            .where(*filters)
        )
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(ApprovalRequest)
            .join(AccessRequest, AccessRequest.id == ApprovalRequest.access_request_id)
            .where(*filters)
            .options(
                selectinload(ApprovalRequest.access_request).selectinload(
                    AccessRequest.requester
                )
            )
            .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def list_access_requests_scoped(
        self,
        *,
        requester_user_id: uuid.UUID | None = None,
        manager_id: uuid.UUID | None = None,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[AccessRequest], int]:
        """List AccessRequests scoped to self, self+direct reports, or org-wide."""
        filters = []
        if requester_user_id is not None and manager_id is not None:
            direct_report_ids = select(User.id).where(User.manager_id == manager_id)
            filters.append(
                or_(
                    AccessRequest.requester_user_id == requester_user_id,
                    AccessRequest.requester_user_id.in_(direct_report_ids),
                )
            )
        elif requester_user_id is not None:
            filters.append(AccessRequest.requester_user_id == requester_user_id)

        if status is not None:
            filters.append(AccessRequest.status == status)

        count_stmt = select(func.count(AccessRequest.id)).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(AccessRequest)
            .where(*filters)
            .options(selectinload(AccessRequest.requester))
            .order_by(AccessRequest.created_at.desc(), AccessRequest.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def get_access_request_with_requester(
        self, request_id: uuid.UUID
    ) -> AccessRequest | None:
        """Fetch an AccessRequest with requester loaded."""
        stmt = (
            select(AccessRequest)
            .where(AccessRequest.id == request_id)
            .options(selectinload(AccessRequest.requester))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_decision_by_idempotency(
        self,
        actor_user_id: uuid.UUID,
        idempotency_key: str,
    ) -> ApprovalDecision | None:
        """Look up an immutable ApprovalDecision by actor and idempotency key."""
        stmt = select(ApprovalDecision).where(
            ApprovalDecision.actor_user_id == actor_user_id,
            ApprovalDecision.idempotency_key == idempotency_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_decision_by_approval(
        self, approval_request_id: uuid.UUID
    ) -> ApprovalDecision | None:
        """Look up ApprovalDecision by unique approval_request_id."""
        stmt = select(ApprovalDecision).where(
            ApprovalDecision.approval_request_id == approval_request_id
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_decision(self, decision: ApprovalDecision) -> ApprovalDecision:
        """Persist an immutable ApprovalDecision row."""
        self._session.add(decision)
        await self._session.flush()
        return decision

    async def enqueue_outbox_event(
        self, outbox: AccessProvisioningOutbox
    ) -> AccessProvisioningOutbox:
        """Stage and flush an AccessProvisioningOutbox row in the active transaction."""
        self._session.add(outbox)
        await self._session.flush()
        return outbox

    async def create_decision_with_outbox(
        self,
        *,
        decision: ApprovalDecision,
        outbox: AccessProvisioningOutbox | None = None,
    ) -> tuple[ApprovalDecision, AccessProvisioningOutbox | None]:
        """Persist an ApprovalDecision and optional outbox event in the same transaction."""
        self._session.add(decision)
        if outbox is not None:
            self._session.add(outbox)
        await self._session.flush()
        return decision, outbox

    async def get_outbox_by_request(
        self, access_request_id: uuid.UUID
    ) -> AccessProvisioningOutbox | None:
        """Look up an outbox entry by unique access_request_id."""
        stmt = select(AccessProvisioningOutbox).where(
            AccessProvisioningOutbox.access_request_id == access_request_id
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_outbox_by_idempotency_key(
        self, idempotency_key: str
    ) -> AccessProvisioningOutbox | None:
        """Look up an outbox entry by unique idempotency_key."""
        stmt = select(AccessProvisioningOutbox).where(
            AccessProvisioningOutbox.idempotency_key == idempotency_key
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_grant_by_request(
        self, access_request_id: uuid.UUID
    ) -> AccessGrant | None:
        """Look up AccessGrant by unique access_request_id."""
        stmt = select(AccessGrant).where(
            AccessGrant.access_request_id == access_request_id
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_grant(self, grant: AccessGrant) -> AccessGrant:
        """Persist a new AccessGrant row."""
        self._session.add(grant)
        await self._session.flush()
        return grant

    async def find_expired_pending_approvals(
        self,
        *,
        cutoff: datetime,
        limit: int = 50,
    ) -> list[ApprovalRequest]:
        """Lock and return pending approvals past expires_at (SKIP LOCKED)."""
        stmt = (
            select(ApprovalRequest)
            .where(
                ApprovalRequest.status == "pending",
                ApprovalRequest.expires_at <= cutoff,
            )
            .order_by(ApprovalRequest.expires_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_stuck_executions(
        self,
        *,
        cutoff: datetime,
        limit: int = 50,
    ) -> list[AccessRequest]:
        """Lock and return approved/execution_pending requests older than cutoff."""
        stmt = (
            select(AccessRequest)
            .where(
                AccessRequest.status.in_(("approved", "execution_pending")),
                AccessRequest.decided_at.is_not(None),
                AccessRequest.decided_at <= cutoff,
            )
            .order_by(AccessRequest.decided_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list((await self._session.execute(stmt)).scalars().all())
