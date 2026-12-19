"""Durable outbox provisioning worker execution lifecycle (Phase 7.1.2.5)."""

from __future__ import annotations

import logging
import random
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.ids import uuid7
from app.core.metrics import metrics
from app.models.identity import User
from app.models.workflows import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
)
from app.repositories.approval_repository import ApprovalRepository
from app.repositories.outbox_repository import OutboxRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.security.context import (
    ActorContext,
    ApprovalProvenance,
    build_provisioning_worker_actor,
)
from app.security.opa_client import OPAClient
from app.services.access_request_service import compute_access_parameter_hash
from app.services.audit_service import AuditService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.services.notification_service import NotificationService
from app.services.outbox_lease_service import (
    ClaimedOutboxLease,
    OutboxLeaseService,
    sanitize_error_code,
)
from app.services.provisioner import (
    Provisioner,
    ProvisioningRequest,
    ProvisioningResult,
    invoke_provision_with_timeout,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _LoadedExecutionContext:
    """Plain-value snapshot loaded before releasing the read transaction."""

    access_req_id: uuid.UUID
    access_req_status: str
    requester_user_id: uuid.UUID
    resource_identifier: str
    requested_access_level: str
    access_req_parameter_hash: str | None
    approval_req_id: uuid.UUID
    approval_req_status: str
    approval_req_parameter_hash: str
    decision_id: uuid.UUID
    decision_value: str
    decision_parameter_hash: str
    decision_created_at: datetime
    approver_id: uuid.UUID | None
    approver_is_service_account: bool
    approver_is_active: bool
    requester_exists: bool
    requester_is_active: bool
    requester_is_service_account: bool
    existing_grant_id: uuid.UUID | None
    existing_grant_ext_ref: str | None
    existing_grant_is_mock: bool


@dataclass(frozen=True, slots=True)
class WorkerBatchSummary:
    """Summary counters for a single ProvisioningWorkerService.run_once execution."""

    claimed: int = 0
    completed: int = 0
    retried: int = 0
    dead_lettered: int = 0
    cancelled: int = 0
    stale_fenced: int = 0


class ProvisioningWorkerService:
    """Executes claimed outbox events with zero DB locks held during external I/O."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        opa_client: OPAClient | None = None,
        provisioner: Provisioner,
        rng: random.Random | None = None,
    ) -> None:
        self._session = session
        self._settings = get_settings()
        if (
            self._settings.provisioning_timeout_seconds > 15.0
            or self._settings.provisioning_lease_duration_seconds < 60
            or self._settings.provisioning_lease_duration_seconds
            < 3 * self._settings.provisioning_timeout_seconds
        ):
            raise ValueError("Invalid provisioning timeout/lease invariant.")
        self._opa = opa_client or OPAClient(
            opa_url=self._settings.opa_url,
            timeout_ms=self._settings.opa_timeout_ms,
        )
        self._provisioner = provisioner
        self._rng = rng
        self._lease_svc = OutboxLeaseService(session)
        self._outbox_repo = OutboxRepository(session)
        self._approvals = ApprovalRepository(session)
        self._workflows = WorkflowRepository(session)
        self._audit = AuditService(session)
        self._notifications = NotificationService(session)

    async def run_once(
        self,
        *,
        worker_id: str,
        batch_size: int = 10,
        now: datetime | None = None,
    ) -> WorkerBatchSummary:
        """Claim a batch of outbox events (releasing DB locks) and process each."""
        leases = await self._lease_svc.claim_available_events(
            worker_id=worker_id,
            batch_size=batch_size,
            now=now,
        )
        counts = {
            "completed": 0,
            "retried": 0,
            "dead_lettered": 0,
            "cancelled": 0,
            "stale_fenced": 0,
        }
        for lease in leases:
            outcome = await self._process_claimed_lease(lease, now=now)
            counts[outcome] += 1

        summary = WorkerBatchSummary(
            claimed=len(leases),
            completed=counts["completed"],
            retried=counts["retried"],
            dead_lettered=counts["dead_lettered"],
            cancelled=counts["cancelled"],
            stale_fenced=counts["stale_fenced"],
        )
        metrics.record_worker_batch(
            outcome="success",
            claimed=summary.claimed,
            completed=summary.completed,
            retried=summary.retried,
            dead_lettered=summary.dead_lettered,
            cancelled=summary.cancelled,
            stale_fenced=summary.stale_fenced,
        )
        return summary

    async def _load_execution_context(
        self,
        lease: ClaimedOutboxLease,
    ) -> _LoadedExecutionContext:
        access_req = (
            await self._session.execute(
                select(AccessRequest).where(AccessRequest.id == lease.access_request_id)
            )
        ).scalar_one()
        approval_req = (
            await self._session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.access_request_id == lease.access_request_id
                )
            )
        ).scalar_one()
        decision = (
            await self._session.execute(
                select(ApprovalDecision).where(
                    ApprovalDecision.id == lease.approval_decision_id
                )
            )
        ).scalar_one()
        approver = (
            await self._session.execute(
                select(User).where(User.id == decision.actor_user_id)
            )
        ).scalar_one_or_none()
        requester = (
            await self._session.execute(
                select(User).where(User.id == access_req.requester_user_id)
            )
        ).scalar_one_or_none()
        existing_grant = await self._approvals.get_grant_by_request(access_req.id)
        snapshot = _LoadedExecutionContext(
            access_req_id=access_req.id,
            access_req_status=access_req.status,
            requester_user_id=access_req.requester_user_id,
            resource_identifier=access_req.resource_identifier,
            requested_access_level=access_req.requested_access_level,
            access_req_parameter_hash=access_req.parameter_hash,
            approval_req_id=approval_req.id,
            approval_req_status=approval_req.status,
            approval_req_parameter_hash=approval_req.parameter_hash,
            decision_id=decision.id,
            decision_value=decision.decision,
            decision_parameter_hash=decision.parameter_hash,
            decision_created_at=decision.created_at,
            approver_id=approver.id if approver is not None else None,
            approver_is_service_account=(
                approver.is_service_account if approver is not None else True
            ),
            approver_is_active=approver.is_active if approver is not None else False,
            requester_exists=requester is not None,
            requester_is_active=requester.is_active if requester is not None else False,
            requester_is_service_account=(
                requester.is_service_account if requester is not None else True
            ),
            existing_grant_id=existing_grant.id if existing_grant is not None else None,
            existing_grant_ext_ref=(
                existing_grant.external_grant_id if existing_grant is not None else None
            ),
            existing_grant_is_mock=(
                existing_grant.is_mock if existing_grant is not None else True
            ),
        )
        await self._session.rollback()
        return snapshot

    async def _process_claimed_lease(
        self,
        lease: ClaimedOutboxLease,
        *,
        now: datetime | None = None,
    ) -> str:
        ts = now or datetime.now(UTC)
        ctx = await self._load_execution_context(lease)

        if ctx.existing_grant_id is not None:
            return await self._finalize_grant_tx(
                lease=lease,
                access_req_id=ctx.access_req_id,
                decision_id=ctx.decision_id,
                requester_user_id=ctx.requester_user_id,
                resource_identifier=ctx.resource_identifier,
                access_level=ctx.requested_access_level,
                external_grant_ref=ctx.existing_grant_ext_ref,
                is_mock=ctx.existing_grant_is_mock,
                now=ts,
            )

        if ctx.access_req_status == "rejected" or ctx.approval_req_status == "rejected":
            try:
                await self._lease_svc.cancel_event(
                    outbox_id=lease.outbox_id,
                    error_code="approval_rejected",
                    worker_id=lease.worker_id,
                    fencing_token=lease.fencing_token,
                    now=ts,
                )
            except ConflictError:
                return "stale_fenced"
            return "cancelled"

        if ts >= lease.execution_deadline_at:
            return await self._handle_failure(
                lease=lease,
                error_code="execution_deadline_exceeded",
                force_dead_letter=True,
                now=ts,
            )

        expected_hash = compute_access_parameter_hash(
            requester_user_id=ctx.requester_user_id,
            resource_identifier=ctx.resource_identifier,
            requested_access_level=ctx.requested_access_level,
        )
        hash_valid = (
            lease.parameter_hash == expected_hash
            and ctx.access_req_parameter_hash == expected_hash
            and ctx.approval_req_parameter_hash == expected_hash
            and ctx.decision_parameter_hash == expected_hash
        )
        if (
            not hash_valid
            or not ctx.requester_exists
            or not ctx.requester_is_active
            or ctx.requester_is_service_account
            or ctx.approver_id is None
        ):
            return await self._handle_failure(
                lease=lease,
                error_code="invalid_request_or_provenance",
                force_dead_letter=True,
                now=ts,
            )

        provenance = ApprovalProvenance(
            approval_decision_id=ctx.decision_id,
            approval_request_id=ctx.approval_req_id,
            access_request_id=ctx.access_req_id,
            approver_user_id=ctx.approver_id,
            approver_is_human=not ctx.approver_is_service_account,
            approver_is_service_account=ctx.approver_is_service_account,
            approver_is_active=ctx.approver_is_active,
            decision=ctx.decision_value,
            parameter_hash=ctx.decision_parameter_hash,
            decided_at=ctx.decision_created_at,
        )
        try:
            await self._opa.authorize_worker_execution(
                worker_actor=build_provisioning_worker_actor(),
                provenance=provenance,
                requester_user_id=str(ctx.requester_user_id),
                approval_status=ctx.approval_req_status,
                access_request_status=ctx.access_req_status,
                expected_parameter_hash=expected_hash,
                is_expired=ts >= lease.execution_deadline_at,
                is_cancelled=False,
                is_revoked=False,
            )
        except ServiceUnavailableError:
            return await self._handle_failure(
                lease=lease,
                error_code="opa_unavailable",
                force_dead_letter=False,
                now=ts,
            )
        except AuthorizationError:
            return await self._handle_failure(
                lease=lease,
                error_code="opa_denied",
                force_dead_letter=True,
                now=ts,
            )

        # External provisioning with ZERO DB locks held.
        prov_req = ProvisioningRequest(
            access_request_id=ctx.access_req_id,
            user_id=ctx.requester_user_id,
            resource_identifier=ctx.resource_identifier,
            requested_access_level=ctx.requested_access_level,
            parameter_hash=expected_hash,
        )

        ext_result: ProvisioningResult | None = None
        if lease.attempt_count > 1:
            ext_result = await self._provisioner.lookup_existing_grant(lease.idempotency_key)

        if ext_result is None:
            ext_result = await invoke_provision_with_timeout(
                self._provisioner,
                request=prov_req,
                idempotency_key=lease.idempotency_key,
                timeout_seconds=self._settings.provisioning_timeout_seconds,
            )

        if ext_result.status == "unknown_outcome":
            reconciled = await self._provisioner.lookup_existing_grant(lease.idempotency_key)
            if reconciled is not None and reconciled.status in (
                "succeeded",
                "already_provisioned",
            ):
                ext_result = reconciled
            else:
                return await self._handle_failure(
                    lease=lease,
                    error_code=ext_result.error_code or "unknown_external_outcome",
                    force_dead_letter=False,
                    now=ts,
                )

        if ext_result.status in ("succeeded", "already_provisioned"):
            return await self._finalize_grant_tx(
                lease=lease,
                access_req_id=ctx.access_req_id,
                decision_id=ctx.decision_id,
                requester_user_id=ctx.requester_user_id,
                resource_identifier=ctx.resource_identifier,
                access_level=ctx.requested_access_level,
                external_grant_ref=ext_result.external_grant_reference,
                is_mock=ext_result.is_mock,
                now=ts,
            )

        if ext_result.status == "retryable_failure":
            return await self._handle_failure(
                lease=lease,
                error_code=ext_result.error_code or "provisioner_retryable_failure",
                force_dead_letter=False,
                now=ts,
            )

        return await self._handle_failure(
            lease=lease,
            error_code=ext_result.error_code or "provisioner_permanent_failure",
            force_dead_letter=True,
            now=ts,
        )

    async def _finalize_grant_tx(
        self,
        *,
        lease: ClaimedOutboxLease,
        access_req_id: uuid.UUID,
        decision_id: uuid.UUID,
        requester_user_id: uuid.UUID,
        resource_identifier: str,
        access_level: str,
        external_grant_ref: str | None,
        is_mock: bool,
        now: datetime,
    ) -> str:
        locked = await self._outbox_repo.lock_for_finalization(
            outbox_id=lease.outbox_id,
            worker_id=lease.worker_id,
            fencing_token=lease.fencing_token,
        )
        if locked is None:
            await self._session.rollback()
            logger.warning(
                "Stale fencing token during finalization",
                extra={"outbox_id": str(lease.outbox_id), "worker_id": lease.worker_id},
            )
            return "stale_fenced"

        outbox, access_req, approval_req = locked
        if access_req.status == "rejected" or approval_req.status == "rejected":
            outbox.status = "cancelled"
            outbox.completed_at = now
            outbox.lease_owner = None
            outbox.lease_expires_at = None
            outbox.last_error_code = "cancelled_during_provisioning"
            await self._session.commit()
            await self._compensate_cancelled_grant(
                access_req_id=access_req_id,
                decision_id=decision_id,
                requester_user_id=requester_user_id,
                resource_identifier=resource_identifier,
                access_level=access_level,
                external_grant_ref=external_grant_ref,
                idempotency_key=lease.idempotency_key,
                is_mock=is_mock,
                now=now,
            )
            return "cancelled"

        existing_grant = await self._approvals.get_grant_by_request(access_req.id)
        if existing_grant is None:
            grant = AccessGrant(
                id=uuid7(),
                access_request_id=access_req.id,
                approval_decision_id=decision_id,
                user_id=requester_user_id,
                resource_identifier=resource_identifier,
                access_level=access_level,
                status="active",
                external_grant_id=external_grant_ref,
                is_mock=is_mock,
            )
            try:
                await self._approvals.create_grant(grant)
            except IntegrityError as exc:
                await self._session.rollback()
                constraint_name = str(
                    getattr(getattr(exc, "orig", None), "constraint_name", "") or ""
                )
                err_text = str(exc).lower()
                is_grant_uniqueness_race = (
                    "uq_access_grants_access_request_id" in constraint_name
                    or "uq_access_grants_approval_decision_id" in constraint_name
                    or "uq_access_grants_access_request_id" in err_text
                    or "uq_access_grants_approval_decision_id" in err_text
                )
                if not is_grant_uniqueness_race:
                    raise
                locked2 = await self._outbox_repo.lock_for_finalization(
                    outbox_id=lease.outbox_id,
                    worker_id=lease.worker_id,
                    fencing_token=lease.fencing_token,
                )
                if locked2 is None:
                    await self._session.rollback()
                    return "stale_fenced"
                outbox, access_req, approval_req = locked2
                reloaded = await self._approvals.get_grant_by_request(access_req.id)
                if (
                    reloaded is None
                    or reloaded.access_request_id != access_req.id
                    or reloaded.approval_decision_id != decision_id
                    or reloaded.user_id != requester_user_id
                    or reloaded.status != "active"
                ):
                    await self._session.rollback()
                    raise exc

        access_req.status = "executed"
        access_req.executed_at = now
        outbox.status = "completed"
        outbox.completed_at = now
        outbox.lease_owner = None
        outbox.lease_expires_at = None
        outbox.last_error_code = None

        if access_req.workflow_execution_id is not None:
            await self._workflows.update_execution_state(
                access_req.workflow_execution_id,
                actor_user_id=access_req.requester_user_id,
                status="completed",
                completed_at=now,
            )

        await self._notifications.notify_user(
            user_id=requester_user_id,
            title="Access request approved and granted",
            body=(
                f"Your {access_level} access request for "
                f"{resource_identifier} has been provisioned."
            ),
            category="approval",
        )
        await self._audit.log_event(
            actor_user_id=None,
            actor_type="system",
            category="permission",
            action="access_grant.created",
            outcome="success",
            resource_type="access_grant",
            resource_id=str(access_req.id),
            details={
                "access_request_id": str(access_req.id),
                "outbox_id": str(outbox.id),
                "fencing_token": lease.fencing_token,
                "is_mock": is_mock,
            },
        )
        await self._session.commit()
        return "completed"

    async def _compensate_cancelled_grant(
        self,
        *,
        access_req_id: uuid.UUID,
        decision_id: uuid.UUID,
        requester_user_id: uuid.UUID,
        resource_identifier: str,
        access_level: str,
        external_grant_ref: str | None,
        idempotency_key: str,
        is_mock: bool,
        now: datetime,
    ) -> None:
        deprov_ok = False
        deprov_error: str | None = None
        if external_grant_ref is not None:
            try:
                res = await self._provisioner.deprovision(
                    external_grant_ref, f"deprov-{idempotency_key}"
                )
                deprov_ok = res.status in ("deprovisioned", "already_deprovisioned", "not_found")
                if not deprov_ok:
                    deprov_error = res.error_code or f"deprovision_{res.status}"
            except Exception as exc:
                deprov_error = sanitize_error_code(type(exc).__name__)
                logger.warning(
                    "Deprovision raised unexpected exception during cancellation",
                    extra={
                        "access_request_id": str(access_req_id),
                        "error_code": deprov_error,
                    },
                )

        if deprov_ok:
            await self._audit.log_event(
                actor_user_id=None,
                actor_type="system",
                category="permission",
                action="access_grant.deprovisioned_on_cancel",
                outcome="success",
                resource_type="access_request",
                resource_id=str(access_req_id),
                details={"external_grant_reference": external_grant_ref},
            )
        else:
            if await self._approvals.get_grant_by_request(access_req_id) is None:
                revoked_grant = AccessGrant(
                    id=uuid7(),
                    access_request_id=access_req_id,
                    approval_decision_id=decision_id,
                    user_id=requester_user_id,
                    resource_identifier=resource_identifier,
                    access_level=access_level,
                    status="revoked",
                    external_grant_id=external_grant_ref,
                    is_mock=is_mock,
                    revoked_at=now,
                )
                await self._approvals.create_grant(revoked_grant)
            await self._audit.log_event(
                actor_user_id=None,
                actor_type="system",
                category="permission",
                action="access_grant.cancellation_alert",
                outcome="failure",
                resource_type="access_request",
                resource_id=str(access_req_id),
                details={
                    "external_grant_reference": external_grant_ref,
                    "error_code": deprov_error or "deprovision_failed",
                },
            )
        await self._session.commit()

    async def _handle_failure(
        self,
        *,
        lease: ClaimedOutboxLease,
        error_code: str,
        force_dead_letter: bool,
        now: datetime,
    ) -> str:
        safe_code = sanitize_error_code(error_code)
        try:
            if force_dead_letter:
                locked = await self._outbox_repo.lock_for_finalization(
                    outbox_id=lease.outbox_id,
                    worker_id=lease.worker_id,
                    fencing_token=lease.fencing_token,
                )
                if locked is None:
                    await self._session.rollback()
                    return "stale_fenced"
                outbox, access_req, _ = locked
                outbox.status = "dead_letter"
                outbox.completed_at = now
                outbox.lease_owner = None
                outbox.lease_expires_at = None
                outbox.last_error_code = safe_code
                if access_req.status in ("approved", "execution_pending"):
                    access_req.status = "execution_failed"
                if access_req.workflow_execution_id is not None:
                    await self._workflows.update_execution_state(
                        access_req.workflow_execution_id,
                        actor_user_id=access_req.requester_user_id,
                        status="failed",
                        error_code=safe_code,
                        completed_at=now,
                    )
                await self._audit.log_event(
                    actor_user_id=None,
                    actor_type="system",
                    category="permission",
                    action="outbox.dead_lettered",
                    outcome="failure",
                    resource_type="access_provisioning_outbox",
                    resource_id=str(outbox.id),
                    details={"error_code": safe_code, "access_request_id": str(access_req.id)},
                )
                await self._session.commit()
                return "dead_lettered"

            updated = await self._lease_svc.schedule_retry_or_dead_letter(
                lease=lease,
                error_code=safe_code,
                now=now,
                rng=self._rng,
            )
            return "dead_lettered" if updated.status == "dead_letter" else "retried"
        except ConflictError:
            return "stale_fenced"

    async def requeue_dead_letter_event(
        self,
        *,
        actor: ActorContext,
        outbox_id: uuid.UUID,
        reason: str,
        now: datetime | None = None,
    ) -> AccessProvisioningOutbox:
        """Admin-only audited requeue for dead-lettered outbox events."""
        if not actor.is_admin or actor.is_service_account or actor.must_change_password:
            raise AuthorizationError("Only active IT Administrators may requeue dead-letter items.")
        cleaned_reason = reason.strip()
        if len(cleaned_reason) < 3:
            raise ValidationError("Requeue reason must be at least 3 characters.")

        locked = await self._outbox_repo.lock_for_finalization(outbox_id=outbox_id)
        if locked is None:
            await self._session.rollback()
            raise NotFoundError("Outbox event not found.")

        outbox, access_req, _ = locked
        if access_req.requester_user_id == actor.user_id:
            await self._session.rollback()
            raise AuthorizationError("Administrators cannot requeue their own access requests.")
        if outbox.status != "dead_letter":
            await self._session.rollback()
            raise ConflictError(f"Outbox event is '{outbox.status}', not 'dead_letter'.")
        if await self._approvals.get_grant_by_request(access_req.id) is not None:
            await self._session.rollback()
            raise ConflictError("AccessGrant already exists for this request.")

        ts = now or datetime.now(UTC)
        outbox.status = "pending"
        outbox.attempt_count = 0
        outbox.available_at = ts
        outbox.lease_owner = None
        outbox.lease_expires_at = None
        outbox.last_error_code = None
        outbox.completed_at = None
        outbox.execution_deadline_at = ts + timedelta(
            hours=self._settings.provisioning_execution_deadline_hours
        )
        access_req.status = "approved"

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            actor_type="user",
            category="permission",
            action="outbox.requeued",
            outcome="success",
            resource_type="access_provisioning_outbox",
            resource_id=str(outbox.id),
            details={"access_request_id": str(access_req.id), "reason": cleaned_reason},
        )
        await self._session.commit()
        return outbox
