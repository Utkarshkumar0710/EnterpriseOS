"""Tests for fail-closed OPAClient and live OPA tool policy evaluation."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from app.core.ids import uuid7
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.services.exceptions import AuthorizationError, ServiceUnavailableError


def _make_actor(
    *,
    roles: frozenset[str] = frozenset({"employee"}),
    is_service_account: bool = False,
    must_change_password: bool = False,
) -> ActorContext:
    return ActorContext(
        user_id=uuid7(),
        role_names=roles,
        department_ids=frozenset(),
        is_service_account=is_service_account,
        must_change_password=must_change_password,
    )


async def test_opa_client_allow_and_explicit_deny() -> None:
    """OPAClient returns OPADecision on 200 and raises AuthorizationError on deny."""
    captured_payload: dict[str, object] = {}

    def _allow_handler(request: httpx.Request) -> httpx.Response:
        captured_payload.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"result": {"allow": True, "reasons": []}})

    actor = _make_actor(roles=frozenset({"employee"}))
    allow_client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_allow_handler),
    )
    decision = await allow_client.authorize_tool(
        actor=actor,
        agent="knowledge_agent",
        tool="knowledge.query",
    )
    assert decision.allow is True
    assert captured_payload["input"]["actor"]["user_id"] == str(actor.user_id)  # type: ignore[index]

    def _deny_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"result": {"allow": False, "reasons": ["Denied by policy."]}},
        )

    deny_client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_deny_handler),
    )
    with pytest.raises(AuthorizationError) as exc_info:
        await deny_client.authorize_tool(
            actor=actor,
            agent="knowledge_agent",
            tool="tickets.create",
        )
    assert exc_info.value.status_code == 403
    assert "Denied by policy." in exc_info.value.message


@pytest.mark.parametrize(
    "exc_to_raise",
    [
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("connection refused"),
    ],
)
async def test_opa_client_timeout_and_connection_error_fail_closed(
    exc_to_raise: Exception,
) -> None:
    """Timeouts and connection errors must fail closed with ServiceUnavailableError (503)."""

    def _error_handler(_request: httpx.Request) -> httpx.Response:
        raise exc_to_raise

    client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=250,
        transport=httpx.MockTransport(_error_handler),
    )
    with pytest.raises(ServiceUnavailableError) as exc_info:
        await client.authorize_tool(
            actor=_make_actor(),
            agent="knowledge_agent",
            tool="knowledge.query",
        )
    assert exc_info.value.status_code == 503


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda: httpx.Response(500, text="internal error"),
        lambda: httpx.Response(404, text="not found"),
        lambda: httpx.Response(200, content=b"{not-json"),
        lambda: httpx.Response(200, json={}),
        lambda: httpx.Response(200, json={"result": "invalid"}),
        lambda: httpx.Response(200, json={"result": {"allow": "yes"}}),
        lambda: httpx.Response(200, json={"result": {"allow": True, "reasons": "bad"}}),
    ],
)
async def test_opa_client_malformed_or_non_200_fails_closed(
    response_factory: object,
) -> None:
    """Non-200, malformed JSON, or invalid decision shapes must fail closed with 503."""

    def _handler(_request: httpx.Request) -> httpx.Response:
        return response_factory()  # type: ignore[operator]

    client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_handler),
    )
    with pytest.raises(ServiceUnavailableError) as exc_info:
        await client.authorize_tool(
            actor=_make_actor(),
            agent="knowledge_agent",
            tool="knowledge.query",
        )
    assert exc_info.value.status_code == 503


async def test_live_opa_container_policy_evaluation() -> None:
    """Verify active `enterpriseos.tools` policy against the local OPA container if up."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as probe:
            health = await probe.get("http://127.0.0.1:8181/health")
            if health.status_code != 200:
                pytest.skip("Local OPA container is not healthy.")
    except httpx.HTTPError:
        pytest.skip("Local OPA container is not reachable on 127.0.0.1:8181.")

    client = OPAClient(opa_url="http://127.0.0.1:8181", timeout_ms=500)
    employee = _make_actor(roles=frozenset({"employee"}))
    admin = _make_actor(roles=frozenset({"admin"}))

    for agent, tool in [
        ("knowledge_agent", "knowledge.query"),
        ("it_support_agent", "tickets.create"),
        ("it_support_agent", "tickets.list_own"),
        ("it_support_agent", "tickets.get_own"),
        ("access_request_agent", "access.list_resources"),
        ("access_request_agent", "access.create_request"),
    ]:
        decision = await client.authorize_tool(actor=employee, agent=agent, tool=tool)
        assert decision.allow is True

    with pytest.raises(AuthorizationError):
        await client.authorize_tool(
            actor=admin,
            agent="access_request_agent",
            tool="access.grant",
        )
    with pytest.raises(AuthorizationError):
        await client.authorize_tool(
            actor=admin,
            agent="access_request_agent",
            tool="access.approve",
        )
    with pytest.raises(AuthorizationError):
        await client.authorize_tool(
            actor=_make_actor(must_change_password=True),
            agent="knowledge_agent",
            tool="knowledge.query",
        )
    with pytest.raises(AuthorizationError):
        await client.authorize_tool(
            actor=_make_actor(roles=frozenset({"unknown"}), is_service_account=False),
            agent="knowledge_agent",
            tool="knowledge.query",
        )
    assert isinstance(uuid.UUID(str(employee.user_id)), uuid.UUID)


async def test_opa_client_evaluate_access_and_fail_closed() -> None:
    """OPAClient.authorize_access enforces allow/deny (403) and fails closed (503)."""
    actor = _make_actor(roles=frozenset({"manager"}))

    def _allow_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"result": {"allow": True, "requires_approval": True, "reasons": []}},
        )

    allow_client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_allow_handler),
    )
    decision = await allow_client.authorize_access(
        actor=actor,
        action="access.decide",
        resource={"approval_status": "pending", "is_expired": False},
    )
    assert decision.allow is True

    def _deny_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "result": {
                    "allow": False,
                    "requires_approval": True,
                    "reasons": ["Self-approval is denied."],
                }
            },
        )

    deny_client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_deny_handler),
    )
    with pytest.raises(AuthorizationError) as deny_exc:
        await deny_client.authorize_access(actor=actor, action="access.decide")
    assert deny_exc.value.status_code == 403

    def _err_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("OPA timeout")

    outage_client = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_err_handler),
    )
    with pytest.raises(ServiceUnavailableError) as outage_exc:
        await outage_client.authorize_access(actor=actor, action="access.execute")
    assert outage_exc.value.status_code == 503


async def test_live_opa_container_access_policy_evaluation() -> None:
    """Verify active `enterpriseos.access` policy against local OPA container if up."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as probe:
            health = await probe.get("http://127.0.0.1:8181/health")
            if health.status_code != 200:
                pytest.skip("Local OPA container is not healthy.")
    except httpx.HTTPError:
        pytest.skip("Local OPA container is not reachable on 127.0.0.1:8181.")

    client = OPAClient(opa_url="http://127.0.0.1:8181", timeout_ms=500)
    emp = _make_actor(roles=frozenset({"employee"}))
    mgr = _make_actor(roles=frozenset({"manager"}))
    admin = _make_actor(roles=frozenset({"admin"}))

    # Self-approval denied
    with pytest.raises(AuthorizationError):
        await client.authorize_access(
            actor=mgr,
            action="access.decide",
            resource={
                "requester_user_id": str(mgr.user_id),
                "assigned_approver_id": str(mgr.user_id),
                "approver_is_authorized": True,
                "approval_status": "pending",
                "is_expired": False,
            },
        )

    # Authorized manager allowed
    ok = await client.authorize_access(
        actor=mgr,
        action="access.decide",
        resource={
            "requester_user_id": str(emp.user_id),
            "assigned_approver_id": str(mgr.user_id),
            "approver_is_authorized": True,
            "approval_status": "pending",
            "is_expired": False,
        },
    )
    assert ok.allow is True

    # Non-self admin allowed
    ok_adm = await client.authorize_access(
        actor=admin,
        action="access.decide",
        resource={
            "requester_user_id": str(emp.user_id),
            "assigned_approver_id": str(mgr.user_id),
            "approver_is_authorized": False,
            "approval_status": "pending",
            "is_expired": False,
        },
    )
    assert ok_adm.allow is True

    # Execute with hash mismatch denied
    with pytest.raises(AuthorizationError):
        await client.authorize_access(
            actor=mgr,
            action="access.execute",
            resource={
                "requester_user_id": str(emp.user_id),
                "approval_status": "approved",
                "is_expired": False,
                "parameter_hash_matches": False,
            },
            execution_context={"initiated_by": "approval_service"},
        )

    # Execute with trusted approval_service allowed
    ok_exec = await client.authorize_access(
        actor=mgr,
        action="access.execute",
        resource={
            "requester_user_id": str(emp.user_id),
            "approval_status": "approved",
            "is_expired": False,
            "parameter_hash_matches": True,
        },
        execution_context={"initiated_by": "approval_service"},
    )
    assert ok_exec.allow is True
