"""Repository for durable AccessProvisioningOutbox claiming, leases, and locking."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflows import (
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalRequest,
)
from app.repositories.base import BaseRepository


class OutboxRepository(BaseRepository[AccessProvisioningOutbox]):
    """Data-access operations for transactional outbox claiming, leases, and locking."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AccessProvisioningOutbox)

    async def claim_batch(
        self,
        *,
        worker_id: str,
        batch_size: int = 10,
        lease_duration_seconds: int = 60,
        now: datetime | None = None,
    ) -> list[AccessProvisioningOutbox]:
        """Atomically claim available or expired-lease outbox rows via SKIP LOCKED."""
        cleaned_worker = worker_id.strip()
        if not cleaned_worker:
            raise ValueError("worker_id must not be empty.")
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1.")
        if lease_duration_seconds < 60:
            raise ValueError("lease_duration_seconds must be >= 60.")

        ts = now or datetime.now(UTC)
        lease_exp = ts + timedelta(seconds=lease_duration_seconds)

        stmt = (
            select(AccessProvisioningOutbox)
            .where(
                or_(
                    and_(
                        AccessProvisioningOutbox.status.in_(("pending", "retry_wait")),
                        AccessProvisioningOutbox.available_at <= ts,
                    ),
                    and_(
                        AccessProvisioningOutbox.status == "processing",
                        AccessProvisioningOutbox.lease_expires_at.is_not(None),
                        AccessProvisioningOutbox.lease_expires_at <= ts,
                    ),
                )
            )
            .order_by(
                AccessProvisioningOutbox.available_at.asc(),
                AccessProvisioningOutbox.created_at.asc(),
            )
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        for row in rows:
            row.status = "processing"
            row.lease_owner = cleaned_worker
            row.lease_expires_at = lease_exp
            row.fencing_token += 1
            row.attempt_count += 1
        if rows:
            await self._session.flush()
        return rows

    async def renew_lease(
        self,
        *,
        outbox_id: uuid.UUID,
        worker_id: str,
        fencing_token: int,
        lease_duration_seconds: int = 60,
        now: datetime | None = None,
    ) -> AccessProvisioningOutbox | None:
        """Conditionally extend a lease only if worker_id and fencing_token still match."""
        cleaned_worker = worker_id.strip()
        if not cleaned_worker:
            raise ValueError("worker_id must not be empty.")
        if lease_duration_seconds < 60:
            raise ValueError("lease_duration_seconds must be >= 60.")

        ts = now or datetime.now(UTC)
        new_exp = ts + timedelta(seconds=lease_duration_seconds)

        stmt = (
            update(AccessProvisioningOutbox)
            .where(
                AccessProvisioningOutbox.id == outbox_id,
                AccessProvisioningOutbox.status == "processing",
                AccessProvisioningOutbox.lease_owner == cleaned_worker,
                AccessProvisioningOutbox.fencing_token == fencing_token,
            )
            .values(lease_expires_at=new_exp, updated_at=ts)
            .returning(AccessProvisioningOutbox)
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is not None:
            await self._session.flush()
        return row

    async def lock_for_finalization(
        self,
        *,
        outbox_id: uuid.UUID,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> tuple[AccessProvisioningOutbox, AccessRequest, ApprovalRequest] | None:
        """Acquire locks in canonical order: outbox -> access_request -> approval_request.

        When ``worker_id`` and ``fencing_token`` are provided, returns ``None`` if the
        outbox row is no longer in ``processing`` with that exact lease owner and token.
        """
        outbox_stmt = (
            select(AccessProvisioningOutbox)
            .where(AccessProvisioningOutbox.id == outbox_id)
            .with_for_update()
        )
        outbox = (await self._session.execute(outbox_stmt)).scalar_one_or_none()
        if outbox is None:
            return None

        if (
            worker_id is not None
            and fencing_token is not None
            and (
                outbox.status != "processing"
                or outbox.lease_owner != worker_id
                or outbox.fencing_token != fencing_token
            )
        ):
            return None

        req_stmt = (
            select(AccessRequest)
            .where(AccessRequest.id == outbox.access_request_id)
            .with_for_update()
        )
        access_req = (await self._session.execute(req_stmt)).scalar_one()

        apr_stmt = (
            select(ApprovalRequest)
            .where(ApprovalRequest.access_request_id == access_req.id)
            .with_for_update()
        )
        approval_req = (await self._session.execute(apr_stmt)).scalar_one()

        return outbox, access_req, approval_req
