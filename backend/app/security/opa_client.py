"""Async Open Policy Agent (OPA) client with strict fail-closed validation."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.security.context import (
    PROVISIONING_WORKER_USER_ID,
    ActorContext,
    ApprovalProvenance,
)
from app.services.exceptions import AuthorizationError, ServiceUnavailableError

logger = logging.getLogger(__name__)

_TOOLS_DECISION_PATH = "/v1/data/enterpriseos/tools/decision"
_ACCESS_DECISION_PATH = "/v1/data/enterpriseos/access/decision"


@dataclass(frozen=True, slots=True)
class OPADecision:
    """Validated policy decision returned by OPA."""

    allow: bool
    reasons: tuple[str, ...]
    policy_path: str


class OPAClient:
    """Fail-closed async HTTP client for OPA tool authorization decisions."""

    def __init__(
        self,
        *,
        opa_url: str | None = None,
        timeout_ms: int | None = None,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        cfg = settings or get_settings()
        base_url = (opa_url if opa_url is not None else cfg.opa_url).strip()
        if not base_url:
            raise ValueError("OPA URL must not be empty.")
        resolved_timeout_ms = timeout_ms if timeout_ms is not None else cfg.opa_timeout_ms
        if resolved_timeout_ms <= 0:
            raise ValueError("OPA timeout_ms must be positive.")

        self._opa_url = base_url.rstrip("/")
        self._timeout_seconds = resolved_timeout_ms / 1000.0
        self._transport = transport

    async def _post_decision(
        self,
        *,
        path: str,
        policy_path: str,
        payload: dict[str, Any],
        log_context: dict[str, Any],
    ) -> OPADecision:
        url = f"{self._opa_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            logger.warning(
                "OPA evaluation timed out",
                extra={**log_context, "error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError(
                "Authorization policy service timed out."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning(
                "OPA evaluation transport error",
                extra={**log_context, "error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError(
                "Authorization policy service is unavailable."
            ) from exc

        if response.status_code != 200:
            logger.warning(
                "OPA returned non-200 status",
                extra={**log_context, "status_code": response.status_code},
            )
            raise ServiceUnavailableError(
                "Authorization policy service returned an unexpected status."
            )

        try:
            body = response.json()
        except ValueError as exc:
            logger.warning("OPA returned invalid JSON", extra=log_context)
            raise ServiceUnavailableError(
                "Authorization policy service returned malformed JSON."
            ) from exc

        if not isinstance(body, dict) or "result" not in body:
            logger.warning("OPA response missing result field", extra=log_context)
            raise ServiceUnavailableError(
                "Authorization policy response was missing a decision result."
            )

        result = body["result"]
        if not isinstance(result, dict):
            logger.warning("OPA result field is not an object", extra=log_context)
            raise ServiceUnavailableError(
                "Authorization policy response contained an invalid result."
            )

        allow = result.get("allow")
        if not isinstance(allow, bool):
            logger.warning("OPA decision missing boolean allow", extra=log_context)
            raise ServiceUnavailableError(
                "Authorization policy decision was incomplete."
            )

        raw_reasons = result.get("reasons", [])
        if not isinstance(raw_reasons, list) or not all(
            isinstance(item, str) for item in raw_reasons
        ):
            logger.warning("OPA decision contained invalid reasons list", extra=log_context)
            raise ServiceUnavailableError(
                "Authorization policy decision contained invalid reasons."
            )

        return OPADecision(
            allow=allow,
            reasons=tuple(raw_reasons),
            policy_path=policy_path,
        )

    async def evaluate_tool(
        self,
        *,
        actor: ActorContext,
        agent: str,
        tool: str,
        action: str = "execute",
        resource: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> OPADecision:
        """Evaluate an agent tool invocation against OPA `enterpriseos.tools.decision`.

        Fails closed with ``ServiceUnavailableError`` on any transport failure, timeout,
        non-200 status, or malformed/missing decision payload.
        """
        payload: dict[str, Any] = {
            "input": {
                "actor": {
                    "user_id": str(actor.user_id),
                    "roles": sorted(actor.role_names),
                    "department_ids": sorted(str(d) for d in actor.department_ids),
                    "is_service_account": actor.is_service_account,
                    "must_change_password": actor.must_change_password,
                },
                "agent": agent,
                "tool": tool,
                "action": action,
                "resource": resource or {},
                "context": context or {},
            }
        }
        return await self._post_decision(
            path=_TOOLS_DECISION_PATH,
            policy_path="enterpriseos/tools/decision",
            payload=payload,
            log_context={"agent": agent, "tool": tool},
        )

    async def evaluate_access(
        self,
        *,
        actor: ActorContext,
        action: str,
        resource: dict[str, Any] | None = None,
        execution_context: dict[str, Any] | None = None,
        actor_type: str = "user",
        approval_provenance: dict[str, Any] | None = None,
    ) -> OPADecision:
        """Evaluate an access/approval decision against `enterpriseos.access.decision`.

        Fails closed with ``ServiceUnavailableError`` on any transport failure, timeout,
        non-200 status, or malformed/missing decision payload.
        """
        payload_input: dict[str, Any] = {
            "actor": {
                "user_id": str(actor.user_id),
                "roles": sorted(actor.role_names),
                "department_ids": sorted(str(d) for d in actor.department_ids),
                "is_service_account": actor.is_service_account,
                "must_change_password": actor.must_change_password,
                "actor_type": actor_type,
            },
            "action": action,
            "resource": resource or {},
            "execution_context": execution_context or {},
        }
        if approval_provenance is not None:
            payload_input["approval_provenance"] = approval_provenance
        payload: dict[str, Any] = {"input": payload_input}
        return await self._post_decision(
            path=_ACCESS_DECISION_PATH,
            policy_path="enterpriseos/access/decision",
            payload=payload,
            log_context={"action": action},
        )

    async def authorize_access(
        self,
        *,
        actor: ActorContext,
        action: str,
        resource: dict[str, Any] | None = None,
        execution_context: dict[str, Any] | None = None,
        actor_type: str = "user",
        approval_provenance: dict[str, Any] | None = None,
    ) -> OPADecision:
        """Evaluate OPA access policy and raise ``AuthorizationError`` when denied."""
        decision = await self.evaluate_access(
            actor=actor,
            action=action,
            resource=resource,
            execution_context=execution_context,
            actor_type=actor_type,
            approval_provenance=approval_provenance,
        )
        if not decision.allow:
            reason = (
                decision.reasons[0]
                if decision.reasons
                else "Access action denied by authorization policy."
            )
            raise AuthorizationError(reason)
        return decision

    async def authorize_worker_execution(
        self,
        *,
        worker_actor: ActorContext,
        provenance: ApprovalProvenance,
        requester_user_id: str,
        approval_status: str,
        access_request_status: str,
        expected_parameter_hash: str,
        is_expired: bool = False,
        is_cancelled: bool = False,
        is_revoked: bool = False,
    ) -> OPADecision:
        """Authorize background provisioning_worker execution using server-verified provenance."""
        if (
            worker_actor.user_id != PROVISIONING_WORKER_USER_ID
            or not worker_actor.is_service_account
            or worker_actor.role_names
        ):
            raise AuthorizationError("Invalid provisioning worker identity.")
        if (
            not provenance.approver_is_human
            or provenance.approver_is_service_account
            or not provenance.approver_is_active
            or provenance.decision != "approved"
            or str(provenance.approver_user_id) == requester_user_id
        ):
            raise AuthorizationError(
                "Worker execution requires valid non-self human approval provenance."
            )
        if (
            is_expired
            or is_cancelled
            or is_revoked
            or approval_status != "approved"
            or access_request_status not in ("approved", "execution_pending")
            or provenance.parameter_hash != expected_parameter_hash
        ):
            raise AuthorizationError(
                "Access request state or parameter hash is not eligible for worker execution."
            )

        return await self.authorize_access(
            actor=worker_actor,
            action="access.execute",
            actor_type="worker",
            resource={
                "access_request_id": str(provenance.access_request_id),
                "approval_request_id": str(provenance.approval_request_id),
                "requester_user_id": requester_user_id,
                "approval_status": approval_status,
                "access_request_status": access_request_status,
                "is_expired": is_expired,
                "is_cancelled": is_cancelled,
                "is_revoked": is_revoked,
                "parameter_hash_matches": provenance.parameter_hash == expected_parameter_hash,
            },
            execution_context={"initiated_by": "provisioning_worker"},
            approval_provenance={
                "approval_decision_id": str(provenance.approval_decision_id),
                "approval_request_id": str(provenance.approval_request_id),
                "access_request_id": str(provenance.access_request_id),
                "approver_user_id": str(provenance.approver_user_id),
                "approver_is_human": provenance.approver_is_human,
                "approver_is_service_account": provenance.approver_is_service_account,
                "approver_is_active": provenance.approver_is_active,
                "decision": provenance.decision,
                "decided_at": provenance.decided_at.isoformat(),
            },
        )

    async def authorize_tool(
        self,
        *,
        actor: ActorContext,
        agent: str,
        tool: str,
        action: str = "execute",
        resource: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> OPADecision:
        """Evaluate OPA policy and raise ``AuthorizationError`` when denied."""
        decision = await self.evaluate_tool(
            actor=actor,
            agent=agent,
            tool=tool,
            action=action,
            resource=resource,
            context=context,
        )
        if not decision.allow:
            reason = (
                decision.reasons[0]
                if decision.reasons
                else "Tool execution denied by authorization policy."
            )
            raise AuthorizationError(reason)
        return decision
