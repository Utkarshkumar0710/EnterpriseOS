"""Domain service for governed enterprise access requests and approver assignment."""

from __future__ import annotations

import hashlib
import json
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
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
)
from app.repositories.approval_repository import ApprovalRepository
from app.repositories.user_repository import UserRepository
from app.repositories.workflow_repository import AccessRequestRepository
from app.schemas.access_request import (
    AccessRequestCreateInput,
    AccessRequestDetailResponse,
    AccessRequestResponse,
    AccessResourceListResponse,
    RequestableResource,
)
from app.schemas.approval import AccessGrantResponse, ApprovalDecisionResponse
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.services.audit_service import AuditService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.services.notification_service import NotificationService

_REQUESTABLE_CATALOG: tuple[RequestableResource, ...] = (
    RequestableResource(
        resource_id="vpn_corporate",
        name="Corporate VPN",
        category="network",
        description="Remote encrypted access to internal corporate networks.",
        allowed_access_levels=["read"],
    ),
    RequestableResource(
        resource_id="github_enterprise",
        name="GitHub Enterprise",
        category="engineering",
        description="Source code repositories and pull-request collaboration.",
        allowed_access_levels=["read", "write"],
    ),
    RequestableResource(
        resource_id="jira_project_workspace",
        name="Jira Project Workspace",
        category="collaboration",
        description="Issue tracking and sprint planning boards.",
        allowed_access_levels=["read", "write", "admin"],
    ),
    RequestableResource(
        resource_id="prod_observability_readonly",
        name="Production Observability (Read-Only)",
        category="operations",
        description="Read-only dashboards, metrics, and log viewers.",
        allowed_access_levels=["read"],
    ),
    RequestableResource(
        resource_id="aws_sandbox_developer",
        name="AWS Sandbox Environment",
        category="cloud",
        description="Isolated non-production cloud sandbox account.",
        allowed_access_levels=["read", "write"],
    ),
)

_CATALOG_BY_ID: dict[str, RequestableResource] = {
    item.resource_id: item for item in _REQUESTABLE_CATALOG
}


def compute_access_parameter_hash(
    *,
    requester_user_id: uuid.UUID,
    resource_identifier: str,
    requested_access_level: str,
) -> str:
    """Compute canonical SHA-256 hash binding approval/execution to exact parameters."""
    canonical = json.dumps(
        {
            "requester_user_id": str(requester_user_id),
            "resource_identifier": resource_identifier,
            "requested_access_level": requested_access_level,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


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


def _to_response(
    record: AccessRequest,
    *,
    approval: ApprovalRequest | None = None,
) -> AccessRequestResponse:
    return AccessRequestResponse(
        id=record.id,
        requester_user_id=record.requester_user_id,
        resource_identifier=record.resource_identifier,
        requested_access_level=record.requested_access_level,
        business_justification=record.business_justification,
        status=record.status,
        workflow_execution_id=record.workflow_execution_id,
        parameter_hash=record.parameter_hash,
        expires_at=record.expires_at,
        decided_at=record.decided_at,
        executed_at=record.executed_at,
        approval_request_id=approval.id if approval is not None else None,
        assigned_approver_id=(
            approval.assigned_approver_id if approval is not None else None
        ),
        idempotency_key=record.idempotency_key,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


class AccessRequestService:
    """Manages resource discovery, access request creation, and scoped listing.

    This service intentionally cannot approve requests or grant permissions.
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        opa_client: OPAClient | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._opa = opa_client
        self._repo = AccessRequestRepository(session)
        self._approvals = ApprovalRepository(session)
        self._users = UserRepository(session)
        self._notifications = NotificationService(session)
        self._audit = AuditService(session)

    @staticmethod
    def _ensure_eligible_actor(actor: ActorContext) -> None:
        if actor.is_service_account:
            raise AuthorizationError("Service accounts cannot submit user access requests.")
        if actor.must_change_password:
            raise AuthorizationError(
                "Password change is required before accessing this resource."
            )

    async def _resolve_eligible_approver(
        self, requester_id: uuid.UUID
    ) -> tuple[uuid.UUID, str]:
        """Resolve approver in order: active manager -> dept head -> non-self admin."""
        requester = await self._users.get_by_id_with_relations(requester_id)
        if requester is None or not requester.is_active:
            raise AuthorizationError("Requester account is not active.")

        if requester.manager_id is not None and requester.manager_id != requester_id:
            mgr = await self._users.get_by_id_with_relations(requester.manager_id)
            if mgr is not None and mgr.is_active and not mgr.is_service_account:
                return mgr.id, "direct_manager"

        dept_stmt = (
            select(Department.head_user_id)
            .join(UserDepartment, UserDepartment.department_id == Department.id)
            .where(
                UserDepartment.user_id == requester_id,
                UserDepartment.is_primary.is_(True),
                Department.is_active.is_(True),
            )
            .limit(1)
        )
        dept_head_id = (await self._session.execute(dept_stmt)).scalar_one_or_none()
        if dept_head_id is not None and dept_head_id != requester_id:
            head = await self._users.get_by_id_with_relations(dept_head_id)
            if head is not None and head.is_active and not head.is_service_account:
                return head.id, "department_head"

        admins, _ = await self._users.list_users(
            limit=10, offset=0, is_active=True, role_name="admin"
        )
        for admin in admins:
            if admin.id != requester_id and not admin.is_service_account:
                return admin.id, "admin"

        raise ValidationError(
            "No eligible active approver is available for this access request."
        )

    async def list_resources(self, actor: ActorContext) -> AccessResourceListResponse:
        """Return the curated static catalog of requestable enterprise resources."""
        self._ensure_eligible_actor(actor)
        items = list(_REQUESTABLE_CATALOG)
        return AccessResourceListResponse(items=items, total=len(items))

    async def create_pending_request(
        self,
        actor: ActorContext,
        payload: AccessRequestCreateInput,
        *,
        workflow_execution_id: uuid.UUID | None = None,
        commit: bool = True,
    ) -> AccessRequestResponse:
        """Create AccessRequest + ApprovalRequest atomically with approver notification."""
        self._ensure_eligible_actor(actor)

        if self._opa is not None:
            await self._opa.authorize_access(actor=actor, action="access.create")

        resource = _CATALOG_BY_ID.get(payload.resource_id)
        if resource is None:
            raise ValidationError(
                f"Unknown or non-requestable resource: {payload.resource_id}."
            )
        if payload.requested_access_level not in resource.allowed_access_levels:
            raise ValidationError(
                f"Access level '{payload.requested_access_level}' is not valid for "
                f"resource '{resource.resource_id}'."
            )

        resolved_key = (
            payload.idempotency_key
            if payload.idempotency_key is not None
            else f"ar-{uuid7().hex}"
        )
        if payload.idempotency_key is not None:
            existing = await self._repo.get_by_idempotency(
                actor.user_id,
                resolved_key,
            )
            if existing is not None:
                existing_apr = await self._approvals.get_approval_by_access_request(
                    existing.id
                )
                return _to_response(existing, approval=existing_apr)

        approver_id, strategy = await self._resolve_eligible_approver(actor.user_id)
        param_hash = compute_access_parameter_hash(
            requester_user_id=actor.user_id,
            resource_identifier=resource.resource_id,
            requested_access_level=payload.requested_access_level,
        )
        expires_at = datetime.now(UTC) + timedelta(
            hours=self._settings.access_request_ttl_hours
        )

        record = AccessRequest(
            id=uuid7(),
            requester_user_id=actor.user_id,
            workflow_execution_id=workflow_execution_id,
            resource_identifier=resource.resource_id,
            requested_access_level=payload.requested_access_level,
            business_justification=payload.justification,
            status="pending",
            parameter_hash=param_hash,
            idempotency_key=resolved_key,
            expires_at=expires_at,
        )
        try:
            created = await self._repo.create_pending_request(record)
        except IntegrityError as exc:
            await self._session.rollback()
            if payload.idempotency_key is not None:
                existing = await self._repo.get_by_idempotency(
                    actor.user_id,
                    resolved_key,
                )
                if existing is not None:
                    existing_apr = await self._approvals.get_approval_by_access_request(
                        existing.id
                    )
                    return _to_response(existing, approval=existing_apr)
            raise ConflictError("Access request conflicts with an existing record.") from exc

        approval = ApprovalRequest(
            id=uuid7(),
            access_request_id=created.id,
            assigned_approver_id=approver_id,
            approver_strategy=strategy,
            status="pending",
            parameter_hash=param_hash,
            expires_at=expires_at,
        )
        await self._approvals.create_approval_request(approval)

        await self._notifications.notify_user(
            user_id=approver_id,
            title="New access approval requested",
            body=(
                f"Access request for '{created.resource_identifier}' "
                f"({created.requested_access_level}) requires your review."
            ),
            category="approval",
            resource_type="access_request",
            resource_id=str(created.id),
        )

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="access_request.created",
            category="permission",
            outcome="success",
            resource_type="access_request",
            resource_id=str(created.id),
            details={
                "resource_identifier": created.resource_identifier,
                "requested_access_level": created.requested_access_level,
                "status": created.status,
                "workflow_execution_id": (
                    str(workflow_execution_id) if workflow_execution_id else None
                ),
            },
        )
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            actor_type="system",
            action="approval.assigned",
            category="approval",
            outcome="success",
            resource_type="approval_request",
            resource_id=str(approval.id),
            details={
                "access_request_id": str(created.id),
                "assigned_approver_id": str(approver_id),
                "approver_strategy": strategy,
            },
        )

        if commit:
            await self._session.commit()
        else:
            await self._session.flush()
        return _to_response(created, approval=approval)

    async def list_requests(
        self,
        actor: ActorContext,
        *,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedResponse[AccessRequestResponse]:
        """List access requests scoped to Employee (own), Manager (own+reports), or Admin (all)."""
        self._ensure_eligible_actor(actor)
        if actor.is_admin:
            items, total = await self._approvals.list_access_requests_scoped(
                status=status, limit=limit, offset=offset
            )
        elif actor.is_manager:
            items, total = await self._approvals.list_access_requests_scoped(
                requester_user_id=actor.user_id,
                manager_id=actor.user_id,
                status=status,
                limit=limit,
                offset=offset,
            )
        else:
            items, total = await self._approvals.list_access_requests_scoped(
                requester_user_id=actor.user_id,
                status=status,
                limit=limit,
                offset=offset,
            )

        responses: list[AccessRequestResponse] = []
        for req in items:
            apr = await self._approvals.get_approval_by_access_request(req.id)
            responses.append(_to_response(req, approval=apr))

        return PaginatedResponse[AccessRequestResponse](
            items=responses,
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_request(
        self,
        actor: ActorContext,
        request_id: uuid.UUID,
    ) -> AccessRequestDetailResponse:
        """Return access request detail for requester, manager, assigned approver, or admin."""
        self._ensure_eligible_actor(actor)
        req = await self._approvals.get_access_request_with_requester(request_id)
        if req is None:
            raise NotFoundError("Access request was not found.")

        apr = await self._approvals.get_approval_by_access_request(req.id)
        is_owner = req.requester_user_id == actor.user_id
        is_direct_manager = (
            actor.is_manager and req.requester.manager_id == actor.user_id
        )
        is_assigned = apr is not None and apr.assigned_approver_id == actor.user_id
        if not (actor.is_admin or is_owner or is_direct_manager or is_assigned):
            raise NotFoundError("Access request was not found.")

        if self._opa is not None:
            await self._opa.authorize_access(
                actor=actor,
                action="access.read",
                resource={
                    "requester_user_id": str(req.requester_user_id),
                    "assigned_approver_id": (
                        str(apr.assigned_approver_id) if apr is not None else ""
                    ),
                    "approver_is_authorized": is_assigned,
                },
            )

        decision = (
            await self._approvals.get_decision_by_approval(apr.id)
            if apr is not None
            else None
        )
        grant = await self._approvals.get_grant_by_request(req.id)
        base = _to_response(req, approval=apr)
        return AccessRequestDetailResponse(
            **base.model_dump(),
            decision=_to_decision_response(decision) if decision is not None else None,
            grant=_to_grant_response(grant) if grant is not None else None,
        )
