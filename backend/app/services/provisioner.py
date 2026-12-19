"""Typed async Provisioner contract and deterministic offline mock adapter (Phase 7.1.2.4)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from app.services.outbox_lease_service import sanitize_error_code

logger = logging.getLogger(__name__)

MAX_PROVISIONER_TIMEOUT_SECONDS = 15.0

ProvisioningOutcomeStatus = Literal[
    "succeeded",
    "already_provisioned",
    "retryable_failure",
    "permanent_failure",
    "unknown_outcome",
]

DeprovisionOutcomeStatus = Literal[
    "deprovisioned",
    "already_deprovisioned",
    "not_found",
    "retryable_failure",
    "permanent_failure",
    "unknown_outcome",
]


@dataclass(frozen=True, slots=True)
class ProvisioningRequest:
    """Approved, secret-free access request parameters passed to a Provisioner."""

    access_request_id: uuid.UUID
    user_id: uuid.UUID
    resource_identifier: str
    requested_access_level: str
    parameter_hash: str


@dataclass(frozen=True, slots=True)
class ProvisioningResult:
    """Typed outcome of an external provisioning or lookup call."""

    status: ProvisioningOutcomeStatus
    external_grant_reference: str | None = None
    external_operation_id: str | None = None
    is_mock: bool = True
    error_code: str | None = None
    retryable: bool = False


@dataclass(frozen=True, slots=True)
class DeprovisionResult:
    """Typed outcome of an external deprovisioning call."""

    status: DeprovisionOutcomeStatus
    external_grant_reference: str
    is_mock: bool = True
    error_code: str | None = None
    retryable: bool = False


class Provisioner(Protocol):
    """Typed asynchronous port for idempotent external access provisioning.

    Production IAM Adapter Boundary Requirements:
    - Authentication: Authenticate to target IAM APIs using dedicated machine credentials
      (mTLS or OAuth2 client credentials) loaded from mounted secrets, never user JWTs.
    - Idempotency: Propagate ``idempotency_key`` on every mutating request and implement
      ``lookup_existing_grant`` against remote IAM state so timeout/crash retries reconcile.
    - Revocation: Implement idempotent ``deprovision`` for compensation/access expiry.
    - Failure Handling: Classify transient 429/5xx/network errors as ``retryable_failure``,
      4xx policy/schema rejections as ``permanent_failure``, and ambiguous timeouts as
      ``unknown_outcome`` (triggers reconciliation before retry). Never leak secrets in
      ``error_code``.
    - Testing Gate: Must pass sandboxed integration, timeout/reconciliation, and
      duplicate-suppression tests before replacing ``OfflineMockAccessProvisioner``.
    """

    provider_name: str
    is_mock: bool

    async def provision(
        self,
        request: ProvisioningRequest,
        idempotency_key: str,
    ) -> ProvisioningResult:
        """Provision access idempotently for an approved request."""
        ...

    async def lookup_existing_grant(
        self,
        idempotency_key: str,
    ) -> ProvisioningResult | None:
        """Look up a previously provisioned grant by deterministic idempotency key."""
        ...

    async def deprovision(
        self,
        external_grant_reference: str,
        idempotency_key: str,
    ) -> DeprovisionResult:
        """Revoke or compensate an external grant idempotently."""
        ...


async def invoke_provision_with_timeout(
    provisioner: Provisioner,
    *,
    request: ProvisioningRequest,
    idempotency_key: str,
    timeout_seconds: float = MAX_PROVISIONER_TIMEOUT_SECONDS,
) -> ProvisioningResult:
    """Invoke provisioner.provision with strict <=15s timeout enforcement."""
    if timeout_seconds <= 0 or timeout_seconds > MAX_PROVISIONER_TIMEOUT_SECONDS:
        raise ValueError(
            f"timeout_seconds must be in (0, {MAX_PROVISIONER_TIMEOUT_SECONDS}]."
        )
    try:
        return await asyncio.wait_for(
            provisioner.provision(request, idempotency_key),
            timeout=timeout_seconds,
        )
    except TimeoutError:
        logger.warning(
            "Provisioner call timed out",
            extra={
                "access_request_id": str(request.access_request_id),
                "timeout_seconds": timeout_seconds,
            },
        )
        return ProvisioningResult(
            status="unknown_outcome",
            external_grant_reference=None,
            external_operation_id=None,
            is_mock=getattr(provisioner, "is_mock", True),
            error_code="provisioner_timeout",
            retryable=True,
        )


@dataclass(frozen=True, slots=True)
class MockFaultPlan:
    """Test-controlled fault injection behavior for a specific idempotency key."""

    mode: Literal[
        "timeout_after_apply",
        "timeout_before_apply",
        "unknown_after_apply",
        "partial_failure",
        "retryable_failure",
        "permanent_failure",
    ]
    delay_seconds: float = 0.0
    error_code: str = "simulated_fault"
    remaining_triggers: int = 1


class OfflineMockAccessProvisioner:
    """Deterministic offline mock Provisioner for development/demo use ONLY.

    WARNING: This adapter does NOT connect to any real enterprise IAM system and does
    NOT grant real external permissions. All grants carry ``is_mock=True``.

    LIMITATION (F-05): This mock adapter stores grant and deprovision state strictly in
    process-local memory (``_grants_by_key``, ``_deprovisioned_refs``), which does NOT
    survive worker process restarts and is NOT production-persistent.
    """

    provider_name: str = "offline_mock"
    is_mock: bool = True

    def __init__(self) -> None:
        self._grants_by_key: dict[str, ProvisioningResult] = {}
        self._deprovisioned_refs: set[str] = set()
        self._deprovision_keys: dict[str, DeprovisionResult] = {}
        self._faults: dict[str, MockFaultPlan] = {}

    def register_fault(self, idempotency_key: str, plan: MockFaultPlan) -> None:
        """Register a deterministic test fault for a given idempotency key."""
        self._faults[idempotency_key] = plan

    @staticmethod
    def _stable_grant_ref(request: ProvisioningRequest) -> str:
        return f"mock-grant-{request.access_request_id.hex[:12]}"

    @staticmethod
    def _stable_op_id(idempotency_key: str) -> str:
        digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:12]
        return f"mock-op-{digest}"

    async def provision(
        self,
        request: ProvisioningRequest,
        idempotency_key: str,
    ) -> ProvisioningResult:
        """Provision deterministically and idempotently in memory."""
        cleaned_key = idempotency_key.strip()
        if not cleaned_key:
            return ProvisioningResult(
                status="permanent_failure",
                is_mock=True,
                error_code="empty_idempotency_key",
                retryable=False,
            )

        existing = self._grants_by_key.get(cleaned_key)
        fault = self._faults.get(cleaned_key)
        if fault is not None and fault.remaining_triggers > 0:
            self._faults[cleaned_key] = MockFaultPlan(
                mode=fault.mode,
                delay_seconds=fault.delay_seconds,
                error_code=fault.error_code,
                remaining_triggers=fault.remaining_triggers - 1,
            )
            safe_err = sanitize_error_code(fault.error_code)

            if fault.mode == "timeout_after_apply":
                if existing is None:
                    self._grants_by_key[cleaned_key] = ProvisioningResult(
                        status="succeeded",
                        external_grant_reference=self._stable_grant_ref(request),
                        external_operation_id=self._stable_op_id(cleaned_key),
                        is_mock=True,
                    )
                if fault.delay_seconds > 0:
                    await asyncio.sleep(fault.delay_seconds)
                return ProvisioningResult(
                    status="unknown_outcome",
                    is_mock=True,
                    error_code=safe_err,
                    retryable=True,
                )

            if fault.mode == "timeout_before_apply":
                if fault.delay_seconds > 0:
                    await asyncio.sleep(fault.delay_seconds)
                return ProvisioningResult(
                    status="unknown_outcome",
                    is_mock=True,
                    error_code=safe_err,
                    retryable=True,
                )

            if fault.mode == "unknown_after_apply":
                if existing is None:
                    self._grants_by_key[cleaned_key] = ProvisioningResult(
                        status="succeeded",
                        external_grant_reference=self._stable_grant_ref(request),
                        external_operation_id=self._stable_op_id(cleaned_key),
                        is_mock=True,
                    )
                return ProvisioningResult(
                    status="unknown_outcome",
                    is_mock=True,
                    error_code=safe_err,
                    retryable=True,
                )

            if fault.mode == "partial_failure":
                return ProvisioningResult(
                    status="retryable_failure",
                    external_operation_id=self._stable_op_id(cleaned_key),
                    is_mock=True,
                    error_code=safe_err,
                    retryable=True,
                )

            if fault.mode == "retryable_failure":
                return ProvisioningResult(
                    status="retryable_failure",
                    is_mock=True,
                    error_code=safe_err,
                    retryable=True,
                )

            if fault.mode == "permanent_failure":
                return ProvisioningResult(
                    status="permanent_failure",
                    is_mock=True,
                    error_code=safe_err,
                    retryable=False,
                )

        if existing is not None:
            return ProvisioningResult(
                status="already_provisioned",
                external_grant_reference=existing.external_grant_reference,
                external_operation_id=existing.external_operation_id,
                is_mock=True,
            )

        created = ProvisioningResult(
            status="succeeded",
            external_grant_reference=self._stable_grant_ref(request),
            external_operation_id=self._stable_op_id(cleaned_key),
            is_mock=True,
        )
        self._grants_by_key[cleaned_key] = created
        return created

    async def lookup_existing_grant(
        self,
        idempotency_key: str,
    ) -> ProvisioningResult | None:
        """Return previously created mock grant for idempotency_key if present."""
        cleaned_key = idempotency_key.strip()
        existing = self._grants_by_key.get(cleaned_key)
        if existing is None:
            return None
        return ProvisioningResult(
            status="already_provisioned",
            external_grant_reference=existing.external_grant_reference,
            external_operation_id=existing.external_operation_id,
            is_mock=True,
        )

    async def deprovision(
        self,
        external_grant_reference: str,
        idempotency_key: str,
    ) -> DeprovisionResult:
        """Idempotently revoke a mock external grant reference."""
        cleaned_ref = external_grant_reference.strip()
        cleaned_key = idempotency_key.strip()
        if cleaned_key in self._deprovision_keys:
            prior = self._deprovision_keys[cleaned_key]
            return DeprovisionResult(
                status="already_deprovisioned",
                external_grant_reference=prior.external_grant_reference,
                is_mock=True,
            )

        known_refs = {
            r.external_grant_reference
            for r in self._grants_by_key.values()
            if r.external_grant_reference is not None
        }
        if cleaned_ref in self._deprovisioned_refs:
            res = DeprovisionResult(
                status="already_deprovisioned",
                external_grant_reference=cleaned_ref,
                is_mock=True,
            )
            self._deprovision_keys[cleaned_key] = res
            return res

        if cleaned_ref not in known_refs:
            return DeprovisionResult(
                status="not_found",
                external_grant_reference=cleaned_ref,
                is_mock=True,
                error_code="grant_not_found",
                retryable=False,
            )

        self._deprovisioned_refs.add(cleaned_ref)
        res = DeprovisionResult(
            status="deprovisioned",
            external_grant_reference=cleaned_ref,
            is_mock=True,
        )
        self._deprovision_keys[cleaned_key] = res
        return res
