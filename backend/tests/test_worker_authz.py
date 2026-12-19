"""Unit and live-OPA authorization tests for Phase 7.1.2.2 provisioning_worker."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import httpx
import pytest
from app.core.config import get_settings
from app.core.ids import uuid7
from app.security.context import (
    ActorContext,
    ApprovalProvenance,
    build_provisioning_worker_actor,
)
from app.security.opa_client import OPAClient
from app.services.exceptions import AuthorizationError, ServiceUnavailableError
from app.tools.gateway import ToolGateway
from sqlalchemy.ext.asyncio import AsyncSession


def _provenance(
    *,
    approver_id=None,
    decision: str = "approved",
    approver_is_human: bool = True,
    approver_is_service_account: bool = False,
    approver_is_active: bool = True,
    parameter_hash: str = "a" * 64,
) -> ApprovalProvenance:
    return ApprovalProvenance(
        approval_decision_id=uuid7(),
        approval_request_id=uuid7(),
        access_request_id=uuid7(),
        approver_user_id=approver_id or uuid7(),
        approver_is_human=approver_is_human,
        approver_is_service_account=approver_is_service_account,
        approver_is_active=approver_is_active,
        decision=decision,
        parameter_hash=parameter_hash,
        decided_at=datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_live_opa_worker_authorization_matrix() -> None:
    """Verify valid worker allow and all unauthorized/invalid cases against live OPA."""
    settings = get_settings()
    opa = OPAClient(opa_url=settings.opa_url, timeout_ms=settings.opa_timeout_ms)

    worker = build_provisioning_worker_actor()
    requester_id = str(uuid7())
    prov = _provenance()

    # 1. Valid worker + valid provenance -> allowed
    decision = await opa.authorize_worker_execution(
        worker_actor=worker,
        provenance=prov,
        requester_user_id=requester_id,
        approval_status="approved",
        access_request_status="approved",
        expected_parameter_hash="a" * 64,
    )
    assert decision.allow is True

    # 2. Employee / Manager / Agent / Generic service account attempting access.execute directly
    employee = ActorContext(user_id=uuid7(), role_names=frozenset({"employee"}))
    manager = ActorContext(user_id=uuid7(), role_names=frozenset({"manager"}))
    svc = ActorContext(
        user_id=uuid7(), role_names=frozenset({"admin"}), is_service_account=True
    )

    for actor, actor_type, initiated_by in (
        (employee, "user", "user"),
        (manager, "user", "user"),
        (manager, "agent", "agent"),
        (svc, "service", "provisioning_worker"),
    ):
        with pytest.raises(AuthorizationError):
            await opa.authorize_access(
                actor=actor,
                action="access.execute",
                actor_type=actor_type,
                resource={
                    "access_request_id": str(prov.access_request_id),
                    "approval_request_id": str(prov.approval_request_id),
                    "requester_user_id": requester_id,
                    "approval_status": "approved",
                    "access_request_status": "approved",
                    "is_expired": False,
                    "is_cancelled": False,
                    "is_revoked": False,
                    "parameter_hash_matches": True,
                },
                execution_context={"initiated_by": initiated_by},
            )

    # 3. Missing provenance in direct OPA evaluate_access for worker -> denied by OPA
    with pytest.raises(AuthorizationError):
        await opa.authorize_access(
            actor=worker,
            action="access.execute",
            actor_type="worker",
            resource={
                "access_request_id": str(prov.access_request_id),
                "approval_request_id": str(prov.approval_request_id),
                "requester_user_id": requester_id,
                "approval_status": "approved",
                "access_request_status": "approved",
                "is_expired": False,
                "is_cancelled": False,
                "is_revoked": False,
                "parameter_hash_matches": True,
            },
            execution_context={"initiated_by": "provisioning_worker"},
        )


@pytest.mark.asyncio
async def test_worker_provenance_and_state_fail_closed_locally_and_on_opa_errors() -> None:
    """Verify local provenance checks, OPA 403, 503, timeout, and malformed JSON."""
    worker = build_provisioning_worker_actor()
    requester_id = str(uuid7())

    def _allow_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"result": {"allow": True, "reasons": []}})

    opa_allow = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_allow_handler),
    )

    # Self-approved
    self_prov = _provenance(approver_id=uuid7())
    with pytest.raises(AuthorizationError):
        await opa_allow.authorize_worker_execution(
            worker_actor=worker,
            provenance=self_prov,
            requester_user_id=str(self_prov.approver_user_id),
            approval_status="approved",
            access_request_status="approved",
            expected_parameter_hash=self_prov.parameter_hash,
        )

    # Expired, cancelled, rejected, revoked, hash mismatch
    valid_prov = _provenance()
    for kwargs in (
        {"is_expired": True},
        {"is_cancelled": True},
        {"is_revoked": True},
        {"approval_status": "rejected"},
        {"expected_parameter_hash": "b" * 64},
    ):
        base = {
            "worker_actor": worker,
            "provenance": valid_prov,
            "requester_user_id": requester_id,
            "approval_status": "approved",
            "access_request_status": "approved",
            "expected_parameter_hash": valid_prov.parameter_hash,
        }
        base.update(kwargs)
        with pytest.raises(AuthorizationError):
            await opa_allow.authorize_worker_execution(**base)  # type: ignore[arg-type]

    # OPA 403 / explicit deny
    opa_deny = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"result": {"allow": False, "reasons": ["Denied"]}})
        ),
    )
    with pytest.raises(AuthorizationError) as exc_403:
        await opa_deny.authorize_worker_execution(
            worker_actor=worker,
            provenance=valid_prov,
            requester_user_id=requester_id,
            approval_status="approved",
            access_request_status="approved",
            expected_parameter_hash=valid_prov.parameter_hash,
        )
    assert exc_403.value.status_code == 403

    # OPA 503, timeout, malformed response -> ServiceUnavailableError (503)
    for handler in (
        lambda _r: httpx.Response(503, json={"error": "down"}),
        lambda _r: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")),
        lambda _r: httpx.Response(200, content=b"not-json"),
    ):
        opa_err = OPAClient(
            opa_url="http://opa.test:8181",
            timeout_ms=100,
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(ServiceUnavailableError) as exc_503:
            await opa_err.authorize_worker_execution(
                worker_actor=worker,
                provenance=valid_prov,
                requester_user_id=requester_id,
                approval_status="approved",
                access_request_status="approved",
                expected_parameter_hash=valid_prov.parameter_hash,
            )
        assert exc_503.value.status_code == 503


@pytest.mark.asyncio
async def test_client_cannot_forge_worker_identity_or_provenance_via_tool_gateway() -> None:
    """ToolGateway must reject forged actor_type, execution_context, or approval_provenance."""
    mock_session = MagicMock(spec=AsyncSession)
    gateway = ToolGateway(
        mock_session,
        opa_client=OPAClient(opa_url="http://opa.test:8181"),
    )
    employee = ActorContext(user_id=uuid7(), role_names=frozenset({"employee"}))

    for forged_key, forged_val in (
        ("actor_type", "worker"),
        ("approval_provenance", {"decision": "approved"}),
        ("execution_context", {"initiated_by": "provisioning_worker"}),
        ("initiated_by", "provisioning_worker"),
    ):
        with pytest.raises(AuthorizationError, match="Forged actor identity"):
            await gateway.execute(
                actor=employee,
                workflow_execution_id=uuid7(),
                agent_name="access_request_agent",
                tool_name="access.list_resources",
                arguments={forged_key: forged_val},
                idempotency_key=f"forge-{forged_key}",
            )
