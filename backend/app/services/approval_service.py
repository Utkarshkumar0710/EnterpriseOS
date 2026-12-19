"""Human-in-the-Loop ApprovalService coordinating decisions, expiry, and recovery."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.ids import uuid7
from app.models.identity import Department, UserDepartment
from app.models.workflows import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
)
from app.repositories.approval_repository import ApprovalRepository
from app.repositories.user_repository import UserRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.approval import (
    AccessGrantResponse,
    ApprovalDecisionChoice,
    ApprovalDecisionCreateRequest,
    ApprovalDecisionResponse,
    ApprovalDecisionResultResponse,
    ApprovalRequestDetailResponse,
    ApprovalRequestSummaryResponse,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.services.access_execution_service import (
    AccessExecutionService,
    MockAccessProvisioner,
)
from app.services.access_request_service import compute_access_parameter_hash
from app.services.audit_service import AuditService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
)
from app.services.notification_service import NotificationService


def _to_decision_response(decision: ApprovalDecision) -> ApprovalDecisionResponse:
    return ApprovalDecisionResponse(
        id=decision.id,
        approval_request_id=decision.approval_request_id,
        actor_user_id=decision.actor_user_id,
        decision=decision.decision,
        reason=decision.reason,
        parameter_hash=decision.parameter_hash,
        idempotency_key=decision.idempotency_key,
        created_at=decision.created_at,
    )


def _to_grant_response(grant: AccessGrant) -> AccessGrantResponse:
    return AccessGrantResponse(
        id=grant.id,
        access_request_id=grant.access_request_id,
        approval_decision_id=grant.approval_decision_id,
        user_id=grant.user_id,
        resource_identifier=grant.resource_identifier,
        access_level=grant.access_level,
        status=grant.status,
        external_grant_id=grant.external_grant_id,
        is_mock=grant.is_mock,
        granted_at=grant.granted_at,
        expires_at=grant.expires_at,
    )


def _to_summary_response(apr: ApprovalRequest) -> ApprovalRequestSummaryResponse:
    req = apr.access_request
    return ApprovalRequestSummaryResponse(
        id=apr.id,
        access_request_id=apr.access_request_id,
        requester_user_id=req.requester_user_id,
        requester_name=req.requester.full_name,
        requester_email=req.requester.email,
        resource_identifier=req.resource_identifier,
        requested_access_level=req.requested_access_level,
        assigned_approver_id=apr.assigned_approver_id,
        approver_strategy=apr.approver_strategy,
        status=apr.status,
        access_request_status=req.status,
        expires_at=apr.expires_at,
        decided_at=apr.decided_at,
        created_at=apr.created_at,
    )


def _to_detail_response(
    apr: ApprovalRequest,
    *,
    decision: ApprovalDecision | None,
    grant: AccessGrant | None,
) -> ApprovalRequestDetailResponse:
    req = apr.access_request
    summary = _to_summary_response(apr)
    return ApprovalRequestDetailResponse(
        **summary.model_dump(),
        business_justification=req.business_justification,
        parameter_hash=apr.parameter_hash,
        workflow_execution_id=req.workflow_execution_id,
        decision=_to_decision_response(decision) if decision is not None else None,
        grant=_to_grant_response(grant) if grant is not None else None,
    )


class ApprovalService:
    """Manages manager/admin approval queues, immutable decisions, expiry, and recovery."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        opa_client: OPAClient | None = None,
        provisioner: MockAccessProvisioner | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._opa = opa_client or OPAClient(settings=self._settings)
        self._provisioner = provisioner
        self._approvals = ApprovalRepository(session)
        self._users = UserRepository(session)
        self._workflows = WorkflowRepository(session)
        self._notifications = NotificationService(session)
        self._audit = AuditService(session)

    @staticmethod
    def _ensure_reviewer(actor: ActorContext) -> None:
        if actor.is_service_account:
            raise AuthorizationError("Service accounts cannot review or decide approvals.")
        if actor.must_change_password:
            raise AuthorizationError(
                "Password change is required before accessing approvals."
            )
        if not (actor.is_admin or actor.is_manager):
            raise AuthorizationError("Only managers and administrators may access approvals.")

    async def _is_currently_authorized_manager(
        self,
        actor: ActorContext,
        access_req: AccessRequest,
        approval_req: ApprovalRequest,
    ) -> bool:
        """Revalidate current organizational authority at decision time."""
        if actor.user_id == access_req.requester_user_id:
            return False
        if not actor.is_manager:
            return False
        if access_req.requester.manager_id == actor.user_id:
            return True

        dept_head_stmt = (
            select(Department.head_user_id)
            .join(UserDepartment, UserDepartment.department_id == Department.id)
            .where(
                UserDepartment.user_id == access_req.requester_user_id,
                UserDepartment.is_primary.is_(True),
                Department.is_active.is_(True),
            )
            .limit(1)
        )
        head_id = (await self._session.execute(dept_head_stmt)).scalar_one_or_none()
        return (
            head_id == actor.user_id
            and approval_req.assigned_approver_id == actor.user_id
        )

    async def list_approvals(
        self,
        actor: ActorContext,
        *,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedResponse[ApprovalRequestSummaryResponse]:
        """List approval tasks for currently authorized Manager or org-wide for Admin."""
        self._ensure_reviewer(actor)
        manager_actor_id = None if actor.is_admin else actor.user_id
        items, total = await self._approvals.list_approvals(
            manager_actor_id=manager_actor_id,
            status=status,
            limit=limit,
            offset=offset,
        )
        return PaginatedResponse[ApprovalRequestSummaryResponse](
            items=[_to_summary_response(item) for item in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_approval(
        self,
        actor: ActorContext,
        approval_id: uuid.UUID,
    ) -> ApprovalRequestDetailResponse:
        """Retrieve approval detail after verifying scope and OPA `access.review`."""
        self._ensure_reviewer(actor)
        apr = await self._approvals.get_approval_with_relations(approval_id)
        if apr is None:
            raise NotFoundError("Approval request was not found.")

        req = apr.access_request
        is_auth_mgr = await self._is_currently_authorized_manager(actor, req, apr)
        if not actor.is_admin and not is_auth_mgr:
            raise NotFoundError("Approval request was not found.")

        await self._opa.authorize_access(
            actor=actor,
            action="access.review",
            resource={
                "requester_user_id": str(req.requester_user_id),
                "assigned_approver_id": str(apr.assigned_approver_id),
                "approver_is_authorized": is_auth_mgr,
            },
        )
        decision = await self._approvals.get_decision_by_approval(apr.id)
        grant = await self._approvals.get_grant_by_request(req.id)
        return _to_detail_response(apr, decision=decision, grant=grant)

    async def decide_approval(
        self,
        actor: ActorContext,
        approval_id: uuid.UUID,
        payload: ApprovalDecisionCreateRequest,
        *,
        enqueue_only: bool | None = None,
    ) -> ApprovalDecisionResultResponse:
        """Record an immutable human decision and execute or enqueue approved grants."""
        effective_enqueue_only = (
            self._settings.provisioning_worker_enabled
            if enqueue_only is None
            else enqueue_only
        )
        self._ensure_reviewer(actor)

        actor_user = await self._users.get_by_id_with_relations(actor.user_id)
        if actor_user is None or not actor_user.is_active or actor_user.is_service_account:
            raise AuthorizationError("Reviewer account is not active.")

        existing_dec = await self._approvals.get_decision_by_idempotency(
            actor.user_id,
            payload.idempotency_key,
        )
        if existing_dec is not None:
            if (
                existing_dec.approval_request_id != approval_id
                or existing_dec.decision != payload.decision.value
            ):
                raise ConflictError(
                    "Idempotency key is already in use for a different decision."
                )
            reloaded = await self._approvals.get_approval_with_relations(approval_id)
            if reloaded is None:
                raise NotFoundError("Approval request was not found.")
            grant = await self._approvals.get_grant_by_request(reloaded.access_request_id)

            # F-01: Safely resume/reconcile incomplete execution on idempotent replay
            # without creating a second ApprovalDecision or duplicate AccessGrant.
            if (
                existing_dec.decision == ApprovalDecisionChoice.APPROVED.value
                and grant is None
                and reloaded.access_request.status
                in ("approved", "execution_pending", "execution_failed")
            ):
                if reloaded.access_request.requester_user_id == actor.user_id:
                    raise AuthorizationError(
                        "Requester cannot approve or execute their own request."
                    )
                is_auth_mgr = await self._is_currently_authorized_manager(
                    actor, reloaded.access_request, reloaded
                )
                if not actor.is_admin and not is_auth_mgr:
                    raise AuthorizationError(
                        "You are not currently authorized to execute this approval."
                    )

                existing_outbox = await self._approvals.get_outbox_by_request(
                    reloaded.access_request_id
                )
                if existing_outbox is None:
                    now_replay = datetime.now(UTC)
                    replay_hash = compute_access_parameter_hash(
                        requester_user_id=reloaded.access_request.requester_user_id,
                        resource_identifier=reloaded.access_request.resource_identifier,
                        requested_access_level=reloaded.access_request.requested_access_level,
                    )
                    await self._approvals.enqueue_outbox_event(
                        AccessProvisioningOutbox(
                            id=uuid7(),
                            access_request_id=reloaded.access_request_id,
                            approval_decision_id=existing_dec.id,
                            idempotency_key=f"prov-{reloaded.access_request_id.hex}",
                            parameter_hash=replay_hash,
                            status="pending",
                            available_at=now_replay,
                            execution_deadline_at=now_replay
                            + timedelta(
                                hours=self._settings.provisioning_execution_deadline_hours
                            ),
                        )
                    )
                    await self._session.commit()

                if not effective_enqueue_only:
                    exec_service = AccessExecutionService(
                        self._session,
                        opa_client=self._opa,
                        provisioner=self._provisioner,
                    )
                    await exec_service.execute_approved_request(
                        access_request_id=reloaded.access_request_id,
                        approver_actor=actor,
                    )
                    synced_outbox = await self._approvals.get_outbox_by_request(
                        reloaded.access_request_id
                    )
                    if synced_outbox is not None and synced_outbox.status in (
                        "pending",
                        "retry_wait",
                    ):
                        synced_outbox.status = "completed"
                        synced_outbox.completed_at = datetime.now(UTC)
                        await self._session.commit()

                reloaded = await self._approvals.get_approval_with_relations(approval_id)
                if reloaded is None:
                    raise NotFoundError("Approval request was not found.")
                grant = await self._approvals.get_grant_by_request(
                    reloaded.access_request_id
                )

            return ApprovalDecisionResultResponse(
                approval_request=_to_detail_response(
                    reloaded, decision=existing_dec, grant=grant
                ),
                replayed=True,
            )

        locked = await self._approvals.lock_access_and_approval(approval_id)
        if locked is None:
            raise NotFoundError("Approval request was not found.")
        access_req, approval_req = locked

        if access_req.requester_user_id == actor.user_id:
            raise AuthorizationError("Requester cannot approve or reject their own request.")

        is_auth_mgr = await self._is_currently_authorized_manager(
            actor, access_req, approval_req
        )
        if not actor.is_admin and not is_auth_mgr:
            raise AuthorizationError(
                "You are not currently authorized to decide this approval request."
            )

        now = datetime.now(UTC)
        if approval_req.status == "pending" and approval_req.expires_at <= now:
            approval_req.status = "expired"
            access_req.status = "expired"
            if access_req.workflow_execution_id is not None:
                await self._workflows.update_execution_state(
                    access_req.workflow_execution_id,
                    actor_user_id=access_req.requester_user_id,
                    status="failed",
                    completed_at=now,
                    error_code="approval_expired",
                )
            await self._notifications.notify_user(
                user_id=access_req.requester_user_id,
                title="Access request expired",
                body=f"Your access request for '{access_req.resource_identifier}' expired.",
                category="approval",
                resource_type="access_request",
                resource_id=str(access_req.id),
            )
            await self._audit.log_event(
                actor_user_id=actor.user_id,
                actor_type="system",
                category="approval",
                action="approval.expired",
                outcome="failure",
                resource_type="approval_request",
                resource_id=str(approval_req.id),
                details={"access_request_id": str(access_req.id)},
            )
            await self._session.commit()
            raise ConflictError("Approval request has expired.")

        if approval_req.status != "pending" or access_req.status != "pending":
            raise ConflictError("Approval request has already been decided.")

        expected_hash = compute_access_parameter_hash(
            requester_user_id=access_req.requester_user_id,
            resource_identifier=access_req.resource_identifier,
            requested_access_level=access_req.requested_access_level,
        )
        if (
            approval_req.parameter_hash != expected_hash
            or access_req.parameter_hash != expected_hash
        ):
            raise ConflictError("Access request parameters do not match approval hash.")

        await self._opa.authorize_access(
            actor=actor,
            action="access.decide",
            resource={
                "requester_user_id": str(access_req.requester_user_id),
                "assigned_approver_id": str(approval_req.assigned_approver_id),
                "approver_is_authorized": is_auth_mgr,
                "approval_status": approval_req.status,
                "is_expired": False,
            },
        )

        decision_record = ApprovalDecision(
            id=uuid7(),
            approval_request_id=approval_req.id,
            actor_user_id=actor.user_id,
            decision=payload.decision.value,
            reason=payload.reason,
            parameter_hash=expected_hash,
            idempotency_key=payload.idempotency_key,
        )
        outbox_record: AccessProvisioningOutbox | None = None
        if payload.decision == ApprovalDecisionChoice.APPROVED:
            outbox_record = AccessProvisioningOutbox(
                id=uuid7(),
                access_request_id=access_req.id,
                approval_decision_id=decision_record.id,
                idempotency_key=f"prov-{access_req.id.hex}",
                parameter_hash=expected_hash,
                status="pending",
                available_at=now,
                execution_deadline_at=now
                + timedelta(hours=self._settings.provisioning_execution_deadline_hours),
            )
        try:
            await self._approvals.create_decision_with_outbox(
                decision=decision_record,
                outbox=outbox_record,
            )
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("Approval request has already been decided.") from exc

        approval_req.status = payload.decision.value
        approval_req.decided_at = now
        access_req.decided_at = now

        if payload.decision == ApprovalDecisionChoice.REJECTED:
            access_req.status = "rejected"
            if access_req.workflow_execution_id is not None:
                await self._workflows.update_execution_state(
                    access_req.workflow_execution_id,
                    actor_user_id=access_req.requester_user_id,
                    status="completed",
                    completed_at=now,
                )
            await self._notifications.notify_user(
                user_id=access_req.requester_user_id,
                title="Access request rejected",
                body=(
                    f"Your access request for '{access_req.resource_identifier}' was rejected."
                ),
                category="approval",
                resource_type="access_request",
                resource_id=str(access_req.id),
            )
        else:
            access_req.status = "approved"

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            actor_type="user",
            category="approval",
            action="approval.decided",
            outcome="success",
            resource_type="approval_decision",
            resource_id=str(decision_record.id),
            details={
                "approval_request_id": str(approval_req.id),
                "access_request_id": str(access_req.id),
                "decision": payload.decision.value,
            },
        )
        await self._session.commit()

        if payload.decision == ApprovalDecisionChoice.APPROVED and not effective_enqueue_only:
            exec_service = AccessExecutionService(
                self._session,
                opa_client=self._opa,
                provisioner=self._provisioner,
            )
            await exec_service.execute_approved_request(
                access_request_id=access_req.id,
                approver_actor=actor,
            )
            if outbox_record is not None:
                synced_outbox = await self._approvals.get_outbox_by_request(access_req.id)
                if synced_outbox is not None and synced_outbox.status == "pending":
                    synced_outbox.status = "completed"
                    synced_outbox.completed_at = datetime.now(UTC)
                    await self._session.commit()

        reloaded_final = await self._approvals.get_approval_with_relations(approval_id)
        if reloaded_final is None:
            raise NotFoundError("Approval request was not found.")
        final_decision = await self._approvals.get_decision_by_approval(approval_id)
        final_grant = await self._approvals.get_grant_by_request(
            reloaded_final.access_request_id
        )
        return ApprovalDecisionResultResponse(
            approval_request=_to_detail_response(
                reloaded_final, decision=final_decision, grant=final_grant
            ),
            replayed=False,
        )

    async def expire_stale_approvals(self, *, limit: int = 50) -> int:
        """Expire pending approvals past expires_at using SKIP LOCKED."""
        now = datetime.now(UTC)
        expired = await self._approvals.find_expired_pending_approvals(
            cutoff=now, limit=limit
        )
        count = 0
        for apr in expired:
            req = await self._approvals.get_access_request_with_requester(
                apr.access_request_id
            )
            apr.status = "expired"
            if req is not None and req.status == "pending":
                req.status = "expired"
                if req.workflow_execution_id is not None:
                    await self._workflows.update_execution_state(
                        req.workflow_execution_id,
                        actor_user_id=req.requester_user_id,
                        status="failed",
                        completed_at=now,
                        error_code="approval_expired",
                    )
                await self._notifications.notify_user(
                    user_id=req.requester_user_id,
                    title="Access request expired",
                    body=f"Your access request for '{req.resource_identifier}' expired.",
                    category="approval",
                    resource_type="access_request",
                    resource_id=str(req.id),
                )
            await self._audit.log_event(
                actor_user_id=apr.assigned_approver_id,
                actor_type="system",
                category="approval",
                action="approval.expired",
                outcome="failure",
                resource_type="approval_request",
                resource_id=str(apr.id),
                details={"access_request_id": str(apr.access_request_id)},
            )
            count += 1
        if count > 0:
            await self._session.commit()
        return count

    async def reconcile_stuck_executions(
        self,
        *,
        stale_after_seconds: int = 60,
        limit: int = 50,
    ) -> dict[str, int]:
        """Reconcile approved/execution_pending requests safely without duplicate grants.

        Gated when ``provisioning_worker_enabled`` is True and skips any request with
        an active/terminal outbox entry (``processing``, ``completed``, ``dead_letter``)
        so legacy reconciliation cannot race with the durable outbox worker.
        """
        if self._settings.provisioning_worker_enabled:
            return {"reconciled": 0, "failed": 0}

        cutoff = datetime.now(UTC) - timedelta(seconds=stale_after_seconds)
        stuck = await self._approvals.find_stuck_executions(cutoff=cutoff, limit=limit)
        reconciled = 0
        failed = 0

        for req in stuck:
            outbox = await self._approvals.get_outbox_by_request(req.id)
            if outbox is not None and outbox.status in (
                "processing",
                "completed",
                "dead_letter",
                "cancelled",
            ):
                continue

            apr = await self._approvals.get_approval_by_access_request(req.id)
            dec = (
                await self._approvals.get_decision_by_approval(apr.id)
                if apr is not None
                else None
            )
            if apr is None or dec is None or dec.decision != "approved":
                continue

            approver_user = await self._users.get_by_id_with_relations(dec.actor_user_id)
            if approver_user is None or not approver_user.is_active:
                continue

            approver_actor = ActorContext(
                user_id=approver_user.id,
                role_names=frozenset(ur.role.name for ur in approver_user.user_roles),
                department_ids=frozenset(
                    ud.department_id for ud in approver_user.department_memberships
                ),
                is_service_account=approver_user.is_service_account,
                must_change_password=approver_user.must_change_password,
            )
            exec_service = AccessExecutionService(
                self._session,
                opa_client=self._opa,
                provisioner=self._provisioner,
            )
            try:
                await exec_service.execute_approved_request(
                    access_request_id=req.id,
                    approver_actor=approver_actor,
                )
                synced_outbox = await self._approvals.get_outbox_by_request(req.id)
                if synced_outbox is not None and synced_outbox.status in (
                    "pending",
                    "retry_wait",
                ):
                    synced_outbox.status = "completed"
                    synced_outbox.completed_at = datetime.now(UTC)
                await self._audit.log_event(
                    actor_user_id=dec.actor_user_id,
                    actor_type="system",
                    category="approval",
                    action="approval.reconciled",
                    outcome="success",
                    resource_type="access_request",
                    resource_id=str(req.id),
                )
                await self._session.commit()
                reconciled += 1
            except Exception:
                failed += 1
        return {"reconciled": reconciled, "failed": failed}
