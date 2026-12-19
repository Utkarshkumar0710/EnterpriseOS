"""Controlled post-approval access execution service and offline mock provisioner."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.workflows import AccessGrant
from app.repositories.approval_repository import ApprovalRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.services.access_request_service import compute_access_parameter_hash
from app.services.audit_service import AuditService
from app.services.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.services.notification_service import NotificationService


class MockAccessProvisioner(Protocol):
    """Port for provisioning an approved access request."""

    async def provision(
        self,
        *,
        access_request_id: uuid.UUID,
        user_id: uuid.UUID,
        resource_identifier: str,
        access_level: str,
    ) -> str:
        """Provision access and return a stable external grant identifier."""
        ...


class OfflineMockAccessProvisioner:
    """Deterministic offline mock provisioner (no real external permissions)."""

    async def provision(
        self,
        *,
        access_request_id: uuid.UUID,
        user_id: uuid.UUID,
        resource_identifier: str,
        access_level: str,
    ) -> str:
        """Return a deterministic mock external grant identifier."""
        del user_id, resource_identifier, access_level
        return f"mock-grant-{access_request_id.hex[:12]}"


class AccessExecutionService:
    """Revalidates approved requests, enforces OPA, and records AccessGrants."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        opa_client: OPAClient | None = None,
        provisioner: MockAccessProvisioner | None = None,
    ) -> None:
        self._session = session
        self._opa = opa_client or OPAClient()
        self._provisioner = provisioner or OfflineMockAccessProvisioner()
        self._approvals = ApprovalRepository(session)
        self._workflows = WorkflowRepository(session)
        self._notifications = NotificationService(session)
        self._audit = AuditService(session)

    async def _complete_linked_workflow(
        self,
        *,
        workflow_execution_id: uuid.UUID | None,
        actor_user_id: uuid.UUID,
        status: str,
        error_code: str | None = None,
    ) -> None:
        if workflow_execution_id is None:
            return
        await self._workflows.update_execution_state(
            workflow_execution_id,
            actor_user_id=actor_user_id,
            status=status,
            completed_at=datetime.now(UTC),
            error_code=error_code,
        )

    async def execute_approved_request(
        self,
        *,
        access_request_id: uuid.UUID,
        approver_actor: ActorContext,
    ) -> AccessGrant:
        """Independently revalidate and execute an approved AccessRequest.

        Architectural note (F-02): OfflineMockAccessProvisioner runs in-memory inside
        this transaction. Before introducing any real external HTTP provisioner, move
        external I/O outside PostgreSQL FOR UPDATE row locks using a durable
        claim/lease or outbox pattern with idempotent reconciliation.
        """
        locked = await self._approvals.lock_access_request_for_execution(access_request_id)
        if locked is None:
            raise NotFoundError("Access request was not found.")
        access_req, approval_req, decision = locked

        # Idempotent reconciliation if grant was already persisted before workflow finished
        existing_grant = await self._approvals.get_grant_by_request(access_req.id)
        if existing_grant is not None:
            if access_req.status != "executed":
                access_req.status = "executed"
                access_req.executed_at = access_req.executed_at or datetime.now(UTC)
            await self._complete_linked_workflow(
                workflow_execution_id=access_req.workflow_execution_id,
                actor_user_id=access_req.requester_user_id,
                status="completed",
            )
            await self._session.commit()
            return existing_grant

        if decision is None or decision.decision != "approved":
            raise ConflictError("Access request does not have an approved decision.")
        if approval_req.status != "approved":
            raise ConflictError("Approval request is not in approved state.")
        if access_req.status not in ("approved", "execution_pending", "execution_failed"):
            raise ConflictError(
                f"Access request status '{access_req.status}' cannot be executed."
            )

        now = datetime.now(UTC)
        if approval_req.expires_at <= now:
            approval_req.status = "expired"
            access_req.status = "expired"
            await self._complete_linked_workflow(
                workflow_execution_id=access_req.workflow_execution_id,
                actor_user_id=access_req.requester_user_id,
                status="failed",
                error_code="approval_expired",
            )
            await self._audit.log_event(
                actor_user_id=approver_actor.user_id,
                actor_type="system",
                category="approval",
                action="approval.expired",
                outcome="failure",
                resource_type="access_request",
                resource_id=str(access_req.id),
                details={"reason": "expired_before_execution"},
            )
            await self._session.commit()
            raise ConflictError("Approval expired before execution could run.")

        if not access_req.requester.is_active or access_req.requester.is_service_account:
            access_req.status = "execution_failed"
            await self._complete_linked_workflow(
                workflow_execution_id=access_req.workflow_execution_id,
                actor_user_id=access_req.requester_user_id,
                status="failed",
                error_code="requester_inactive",
            )
            await self._session.commit()
            raise ConflictError("Requester account is inactive or ineligible.")

        expected_hash = compute_access_parameter_hash(
            requester_user_id=access_req.requester_user_id,
            resource_identifier=access_req.resource_identifier,
            requested_access_level=access_req.requested_access_level,
        )
        hash_matches = (
            access_req.parameter_hash == expected_hash
            and approval_req.parameter_hash == expected_hash
            and decision.parameter_hash == expected_hash
        )
        if not hash_matches:
            access_req.status = "execution_failed"
            await self._complete_linked_workflow(
                workflow_execution_id=access_req.workflow_execution_id,
                actor_user_id=access_req.requester_user_id,
                status="failed",
                error_code="parameter_hash_mismatch",
            )
            await self._audit.log_event(
                actor_user_id=approver_actor.user_id,
                actor_type="system",
                category="security",
                action="access_grant.execution_failed",
                outcome="denied",
                resource_type="access_request",
                resource_id=str(access_req.id),
                details={"error_code": "parameter_hash_mismatch"},
            )
            await self._session.commit()
            raise ConflictError("Request parameters do not match the approved hash.")

        await self._opa.authorize_access(
            actor=approver_actor,
            action="access.execute",
            resource={
                "requester_user_id": str(access_req.requester_user_id),
                "approval_status": approval_req.status,
                "is_expired": False,
                "parameter_hash_matches": True,
            },
            execution_context={"initiated_by": "approval_service"},
        )

        access_req.status = "execution_pending"
        await self._session.flush()

        try:
            external_grant_id = await self._provisioner.provision(
                access_request_id=access_req.id,
                user_id=access_req.requester_user_id,
                resource_identifier=access_req.resource_identifier,
                access_level=access_req.requested_access_level,
            )
        except Exception as exc:
            access_req.status = "execution_failed"
            await self._complete_linked_workflow(
                workflow_execution_id=access_req.workflow_execution_id,
                actor_user_id=access_req.requester_user_id,
                status="failed",
                error_code="provisioning_failed",
            )
            await self._notifications.notify_user(
                user_id=access_req.requester_user_id,
                title="Access provisioning failed",
                body=(
                    f"Provisioning for '{access_req.resource_identifier}' failed after approval."
                ),
                category="approval",
                resource_type="access_request",
                resource_id=str(access_req.id),
            )
            await self._notifications.notify_user(
                user_id=approval_req.assigned_approver_id,
                title="Access provisioning failed",
                body=(
                    f"Provisioning for approved request '{access_req.resource_identifier}' failed."
                ),
                category="approval",
                resource_type="access_request",
                resource_id=str(access_req.id),
            )
            await self._audit.log_event(
                actor_user_id=approver_actor.user_id,
                actor_type="system",
                category="permission",
                action="access_grant.execution_failed",
                outcome="failure",
                resource_type="access_request",
                resource_id=str(access_req.id),
                details={"error_type": type(exc).__name__},
            )
            await self._session.commit()
            raise ServiceUnavailableError("Access provisioning failed.") from exc

        grant = AccessGrant(
            id=uuid7(),
            access_request_id=access_req.id,
            approval_decision_id=decision.id,
            user_id=access_req.requester_user_id,
            resource_identifier=access_req.resource_identifier,
            access_level=access_req.requested_access_level,
            status="active",
            external_grant_id=external_grant_id,
            is_mock=True,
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
            if is_grant_uniqueness_race:
                reloaded = await self._approvals.get_grant_by_request(access_req.id)
                if (
                    reloaded is not None
                    and reloaded.access_request_id == access_req.id
                    and reloaded.approval_decision_id == decision.id
                    and reloaded.user_id == access_req.requester_user_id
                ):
                    return reloaded
            raise

        access_req.status = "executed"
        access_req.executed_at = datetime.now(UTC)
        await self._complete_linked_workflow(
            workflow_execution_id=access_req.workflow_execution_id,
            actor_user_id=access_req.requester_user_id,
            status="completed",
        )
        await self._notifications.notify_user(
            user_id=access_req.requester_user_id,
            title="Access request approved and granted",
            body=(
                f"Your request for '{access_req.resource_identifier}' "
                f"({access_req.requested_access_level}) has been approved and granted."
            ),
            category="approval",
            resource_type="access_request",
            resource_id=str(access_req.id),
        )
        await self._audit.log_event(
            actor_user_id=approver_actor.user_id,
            actor_type="system",
            category="permission",
            action="access_grant.created",
            outcome="success",
            resource_type="access_grant",
            resource_id=str(grant.id),
            details={
                "access_request_id": str(access_req.id),
                "resource_identifier": grant.resource_identifier,
                "access_level": grant.access_level,
                "is_mock": grant.is_mock,
            },
        )
        await self._session.commit()
        return grant
