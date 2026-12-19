"""Durable outbox worker claim, lease renewal, fencing, and retry/dead-letter engine."""

from __future__ import annotations

import random
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.workflows import AccessProvisioningOutbox
from app.repositories.outbox_repository import OutboxRepository
from app.services.audit_service import AuditService
from app.services.exceptions import ConflictError, NotFoundError, ValidationError

VALID_OUTBOX_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"processing", "cancelled"}),
    "retry_wait": frozenset({"processing", "cancelled", "dead_letter"}),
    "processing": frozenset({"completed", "retry_wait", "dead_letter", "cancelled"}),
    "completed": frozenset(),
    "dead_letter": frozenset(),
    "cancelled": frozenset(),
}

_SAFE_ERROR_CODE_RE = re.compile(r"[^a-zA-Z0-9_.\-]+")


def sanitize_error_code(raw_code: str) -> str:
    """Normalize an error code to a short, secret-free identifier (max 128 chars)."""
    cleaned = _SAFE_ERROR_CODE_RE.sub("_", raw_code.strip()).strip("_")
    if not cleaned:
        return "unknown_error"
    return cleaned[:128]


def validate_outbox_transition(current_status: str, target_status: str) -> None:
    """Raise ConflictError if an outbox state transition is not permitted."""
    allowed = VALID_OUTBOX_TRANSITIONS.get(current_status)
    if allowed is None:
        raise ValidationError(f"Unknown outbox status '{current_status}'.")
    if target_status not in allowed:
        raise ConflictError(
            f"Invalid outbox state transition: '{current_status}' -> '{target_status}'."
        )


def compute_retry_backoff_seconds(
    *,
    attempt_count: int,
    base_seconds: float = 5.0,
    max_seconds: float = 300.0,
    jitter_ratio: float = 0.2,
    rng: random.Random | None = None,
) -> float:
    """Compute bounded exponential backoff with jitter for transient retries."""
    if attempt_count < 1:
        raise ValueError("attempt_count must be >= 1.")
    if base_seconds <= 0 or max_seconds < base_seconds:
        raise ValueError("Invalid retry backoff bounds.")
    exp_delay = float(min(base_seconds * (2 ** (attempt_count - 1)), max_seconds))
    generator = rng or random.Random()  # noqa: S311
    jitter = generator.uniform(0.0, exp_delay * max(0.0, jitter_ratio))
    return float(min(exp_delay + jitter, max_seconds))


@dataclass(frozen=True, slots=True)
class ClaimedOutboxLease:
    """Immutable snapshot of a claimed outbox lease held outside DB transactions."""

    outbox_id: uuid.UUID
    access_request_id: uuid.UUID
    approval_decision_id: uuid.UUID
    idempotency_key: str
    parameter_hash: str
    worker_id: str
    fencing_token: int
    lease_expires_at: datetime
    attempt_count: int
    max_attempts: int
    execution_deadline_at: datetime


class OutboxLeaseService:
    """Coordinates short transactional claim, lease renewal, and finalization steps."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = OutboxRepository(session)
        self._audit = AuditService(session)
        self._settings = get_settings()

    async def claim_available_events(
        self,
        *,
        worker_id: str,
        batch_size: int = 10,
        lease_duration_seconds: int | None = None,
        now: datetime | None = None,
    ) -> list[ClaimedOutboxLease]:
        """Claim claimable or expired-lease rows and commit immediately (no locks held)."""
        lease_secs = (
            lease_duration_seconds
            if lease_duration_seconds is not None
            else self._settings.provisioning_lease_duration_seconds
        )
        if lease_secs < 60:
            raise ValidationError("lease_duration_seconds must be at least 60.")

        rows = await self._repo.claim_batch(
            worker_id=worker_id,
            batch_size=batch_size,
            lease_duration_seconds=lease_secs,
            now=now,
        )
        await self._session.commit()
        return [
            ClaimedOutboxLease(
                outbox_id=row.id,
                access_request_id=row.access_request_id,
                approval_decision_id=row.approval_decision_id,
                idempotency_key=row.idempotency_key,
                parameter_hash=row.parameter_hash,
                worker_id=row.lease_owner or worker_id,
                fencing_token=row.fencing_token,
                lease_expires_at=row.lease_expires_at or datetime.now(UTC),
                attempt_count=row.attempt_count,
                max_attempts=row.max_attempts,
                execution_deadline_at=row.execution_deadline_at,
            )
            for row in rows
        ]

    async def renew_lease(
        self,
        *,
        lease: ClaimedOutboxLease,
        lease_duration_seconds: int | None = None,
        now: datetime | None = None,
    ) -> ClaimedOutboxLease:
        """Conditionally renew a lease; fails with ConflictError on stale fencing token."""
        lease_secs = (
            lease_duration_seconds
            if lease_duration_seconds is not None
            else self._settings.provisioning_lease_duration_seconds
        )
        if lease_secs < 60:
            raise ValidationError("lease_duration_seconds must be at least 60.")

        updated = await self._repo.renew_lease(
            outbox_id=lease.outbox_id,
            worker_id=lease.worker_id,
            fencing_token=lease.fencing_token,
            lease_duration_seconds=lease_secs,
            now=now,
        )
        if updated is None:
            await self._session.rollback()
            raise ConflictError(
                "Stale fencing token or inactive lease; cannot renew outbox lease."
            )
        await self._session.commit()
        return ClaimedOutboxLease(
            outbox_id=updated.id,
            access_request_id=updated.access_request_id,
            approval_decision_id=updated.approval_decision_id,
            idempotency_key=updated.idempotency_key,
            parameter_hash=updated.parameter_hash,
            worker_id=updated.lease_owner or lease.worker_id,
            fencing_token=updated.fencing_token,
            lease_expires_at=updated.lease_expires_at or datetime.now(UTC),
            attempt_count=updated.attempt_count,
            max_attempts=updated.max_attempts,
            execution_deadline_at=updated.execution_deadline_at,
        )

    async def complete_claimed_event(
        self,
        *,
        lease: ClaimedOutboxLease,
        now: datetime | None = None,
    ) -> AccessProvisioningOutbox:
        """Finalize a claimed outbox row as completed if its fencing token is current."""
        locked = await self._repo.lock_for_finalization(
            outbox_id=lease.outbox_id,
            worker_id=lease.worker_id,
            fencing_token=lease.fencing_token,
        )
        if locked is None:
            await self._session.rollback()
            raise ConflictError(
                "Stale fencing token or inactive lease; cannot complete outbox event."
            )
        outbox, _, _ = locked
        validate_outbox_transition(outbox.status, "completed")
        ts = now or datetime.now(UTC)
        outbox.status = "completed"
        outbox.completed_at = ts
        outbox.lease_owner = None
        outbox.lease_expires_at = None
        outbox.last_error_code = None
        await self._session.commit()
        return outbox

    async def schedule_retry_or_dead_letter(
        self,
        *,
        lease: ClaimedOutboxLease,
        error_code: str,
        now: datetime | None = None,
        rng: random.Random | None = None,
    ) -> AccessProvisioningOutbox:
        """Transition a failed attempt to retry_wait or dead_letter using fencing checks."""
        locked = await self._repo.lock_for_finalization(
            outbox_id=lease.outbox_id,
            worker_id=lease.worker_id,
            fencing_token=lease.fencing_token,
        )
        if locked is None:
            await self._session.rollback()
            raise ConflictError(
                "Stale fencing token or inactive lease; cannot update retry state."
            )
        outbox, access_req, _ = locked
        ts = now or datetime.now(UTC)
        safe_code = sanitize_error_code(error_code)

        exhausted = outbox.attempt_count >= outbox.max_attempts
        past_deadline = ts >= outbox.execution_deadline_at
        if exhausted or past_deadline:
            validate_outbox_transition(outbox.status, "dead_letter")
            outbox.status = "dead_letter"
            outbox.completed_at = ts
            outbox.lease_owner = None
            outbox.lease_expires_at = None
            outbox.last_error_code = safe_code
            if access_req.status in ("approved", "execution_pending"):
                access_req.status = "execution_failed"
            await self._audit.log_event(
                actor_type="system",
                actor_user_id=None,
                action="outbox.dead_lettered",
                category="permission",
                outcome="failure",
                resource_type="access_provisioning_outbox",
                resource_id=str(outbox.id),
                details={
                    "access_request_id": str(access_req.id),
                    "attempt_count": outbox.attempt_count,
                    "max_attempts": outbox.max_attempts,
                    "error_code": safe_code,
                    "past_deadline": past_deadline,
                },
            )
            await self._session.commit()
            return outbox

        validate_outbox_transition(outbox.status, "retry_wait")
        backoff = compute_retry_backoff_seconds(
            attempt_count=max(1, outbox.attempt_count),
            base_seconds=self._settings.provisioning_retry_base_seconds,
            max_seconds=self._settings.provisioning_retry_max_seconds,
            rng=rng,
        )
        outbox.status = "retry_wait"
        outbox.available_at = ts + timedelta(seconds=backoff)
        outbox.lease_owner = None
        outbox.lease_expires_at = None
        outbox.last_error_code = safe_code
        await self._session.commit()
        return outbox

    async def cancel_event(
        self,
        *,
        outbox_id: uuid.UUID,
        error_code: str = "request_cancelled",
        worker_id: str | None = None,
        fencing_token: int | None = None,
        now: datetime | None = None,
    ) -> AccessProvisioningOutbox:
        """Cancel a non-terminal outbox event in canonical lock order.

        When ``worker_id`` or ``fencing_token`` is supplied, both must be present and
        must match the active ``processing`` lease or ConflictError is raised.
        """
        if (worker_id is None) != (fencing_token is None):
            raise ValidationError("worker_id and fencing_token must both be provided.")

        locked = await self._repo.lock_for_finalization(
            outbox_id=outbox_id,
            worker_id=worker_id,
            fencing_token=fencing_token,
        )
        if locked is None:
            await self._session.rollback()
            if worker_id is not None and fencing_token is not None:
                raise ConflictError(
                    "Stale fencing token or inactive lease; cannot cancel outbox event."
                )
            raise NotFoundError("Outbox event not found.")
        outbox, _, _ = locked
        validate_outbox_transition(outbox.status, "cancelled")
        ts = now or datetime.now(UTC)
        outbox.status = "cancelled"
        outbox.completed_at = ts
        outbox.lease_owner = None
        outbox.lease_expires_at = None
        outbox.last_error_code = sanitize_error_code(error_code)
        await self._session.commit()
        return outbox
