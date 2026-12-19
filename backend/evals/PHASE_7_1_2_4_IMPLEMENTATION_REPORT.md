# EnterpriseOS Phase 7.1.2.4 — Provisioner Interface & Offline Mock Adapter Implementation Report

**Date:** 2026-12-19  
**Status:** Complete & Verified

---

## 1. Adapter Contract (`backend/app/services/provisioner.py`)

Defined a typed asynchronous `Provisioner` Protocol and immutable data contracts:
- **Input (`ProvisioningRequest`)**: `access_request_id`, `user_id`, `resource_identifier`, `requested_access_level`, `parameter_hash` (secret-free approved parameters only).
- **Methods**:
  - `provision(request: ProvisioningRequest, idempotency_key: str) -> ProvisioningResult`
  - `lookup_existing_grant(idempotency_key: str) -> ProvisioningResult | None`
  - `deprovision(external_grant_reference: str, idempotency_key: str) -> DeprovisionResult`
- **Typed Outcomes**:
  - `ProvisioningResult.status`: `"succeeded"`, `"already_provisioned"`, `"retryable_failure"`, `"permanent_failure"`, `"unknown_outcome"` (with `external_grant_reference`, `external_operation_id`, `is_mock`, `error_code`, `retryable`).
  - `DeprovisionResult.status`: `"deprovisioned"`, `"already_deprovisioned"`, `"not_found"`, `"retryable_failure"`, `"permanent_failure"`, `"unknown_outcome"`.
- **Timeout Guard (`invoke_provision_with_timeout`)**: Enforces `0 < timeout_seconds <= 15.0` (`MAX_PROVISIONER_TIMEOUT_SECONDS = 15.0`) using `asyncio.wait_for`, returning `ProvisioningResult(status="unknown_outcome", error_code="provisioner_timeout", retryable=True)` on `TimeoutError` with secret-free warning logs.

---

## 2. Offline Mock Implementation & Failure Semantics

`OfflineMockAccessProvisioner` (`backend/app/services/provisioner.py`):
- **Deterministic & Idempotent**: Generates `mock-grant-{access_request_id.hex[:12]}` and `mock-op-{sha256[:12]}`, always sets `is_mock=True`, performs zero network I/O, and stores no credentials. Repeated `provision` calls with the same `idempotency_key` return `"already_provisioned"` with identical references.
- **Lookup & Deprovision**: `lookup_existing_grant(idempotency_key)` recovers grants created before a timeout or crash; `deprovision(external_grant_reference, idempotency_key)` idempotently revokes grants (`"deprovisioned"`, `"already_deprovisioned"`, `"not_found"`).
- **Test Fault Injection (`MockFaultPlan`)**: Supports deterministic simulation of `"timeout_after_apply"`, `"timeout_before_apply"`, `"unknown_after_apply"`, `"partial_failure"`, `"retryable_failure"`, and `"permanent_failure"`, sanitizing error codes via `sanitize_error_code`.
- **Backward Compatibility**: Existing `MockAccessProvisioner` and `OfflineMockAccessProvisioner` in `backend/app/services/access_execution_service.py` remain untouched until the Phase 7.1.2.5 worker integration milestone.

---

## 3. Verification Results

| Check | Command | Result |
|---|---|---|
| Ruff | `.\.venv\Scripts\ruff.exe check .` | **Passed** (0 errors) |
| Mypy | `.\.venv\Scripts\mypy.exe app evals` | **Passed** (`141` source files, 0 issues) |
| Import-linter | `.\.venv\Scripts\lint-imports.exe` | **Passed** (`108` files, 3 contracts kept, 0 broken) |
| Pytest | `.\.venv\Scripts\pytest.exe -q tests/test_provisioner_adapter.py tests/test_outbox_lease_engine.py tests/test_outbox_foundation.py tests/test_approval_service.py` | **11 passed** on isolated disposable `enterpriseos_eval_*` / `enterpriseos_test_5_5_2_*` databases |

Tests verified:
- First provisioning success (`succeeded`, `is_mock=True`), duplicate idempotent request (`already_provisioned`), `deprovision`, repeated `deprovision`, and `not_found`.
- `<= 15.0s` timeout enforcement, `timeout_after_apply` → `unknown_outcome` → recovery via `lookup_existing_grant`, `partial_failure`, `unknown_after_apply`, and `permanent_failure`.
- End-to-end simulated crash recovery on an isolated disposable PostgreSQL DB: Worker 1 claims (`OutboxLeaseService`), external `provision` succeeds, DB commit fails, lease expires (`65s`), Worker 2 reclaims (`fencing_token=2`), recovers via `lookup_existing_grant`, and persists a single `AccessGrant(is_mock=True)` before completing the outbox item.
- Secret-free logs verified via `caplog`.

---

## 4. Remaining Risks (Addressed in Next Milestone)

- The production worker loop, `ApprovalService.decide_approval` outbox enqueue wiring, and cancellation-during-flight deprovisioning are intentionally deferred to the next milestone (`Phase 7.1.2.5`).
- Real external IAM adapters (future phase) must implement native `idempotency_key` support or pre-flight `lookup_existing_grant` to preserve at-least-once safety.
