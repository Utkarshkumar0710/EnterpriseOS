# EnterpriseOS Phase 7.1.2.5 — Durable Provisioning Worker Execution Lifecycle Implementation Report

**Date:** 2026-12-19  
**Status:** Complete & Verified

---

## 1. Architecture Changes

### 1.1 `ProvisioningWorkerService` (`backend/app/services/provisioning_worker_service.py`)
Implemented the complete durable worker execution lifecycle following Phase 7.1.1 conditions R-1 through R-6:
- **Short Claim Transaction**: `run_once(worker_id, batch_size, now)` claims available or expired-lease outbox rows via `OutboxLeaseService.claim_available_events(...)` (`FOR UPDATE SKIP LOCKED`, incrementing `fencing_token` and `attempt_count`) and commits immediately before any external I/O.
- **Read-Only Context & Provenance Validation**: `_load_execution_context` loads `AccessRequest`, `ApprovalRequest`, `ApprovalDecision`, approver/requester `User` records, and any existing `AccessGrant` into an immutable `_LoadedExecutionContext` snapshot and rolls back the read transaction (zero locks held).
- **OPA Worker Authorization (Fail-Closed)**: Recomputes canonical `parameter_hash`, constructs `ApprovalProvenance`, and calls `OPAClient.authorize_worker_execution(...)` (`actor_type="worker"`, `initiated_by="provisioning_worker"`).
  - OPA `ServiceUnavailableError` (`503`/timeout) schedules `retry_wait` (or `dead_letter` if exhausted).
  - OPA `AuthorizationError` (`403`/invalid provenance/hash mismatch) transitions directly to `dead_letter` and marks `AccessRequest.status = "execution_failed"`.
- **Approval Expiry vs. Execution Deadline Separation**: Uses `lease.execution_deadline_at` (never `ApprovalRequest.expires_at`) for already-approved queued execution items.
- **Typed `Provisioner` Execution & Reconciliation**:
  - Enforces `provisioning_timeout_seconds <= 15.0` and `provisioning_lease_duration_seconds >= max(60, 3 * timeout)`.
  - On retries (`attempt_count > 1`), calls `lookup_existing_grant(idempotency_key)` first before calling `invoke_provision_with_timeout(...)`.
  - Reconciles `unknown_outcome` (including timeouts) via `lookup_existing_grant(idempotency_key)` before scheduling `retry_wait`.
  - Handles `succeeded`, `already_provisioned`, `retryable_failure`, and `permanent_failure` deterministically.
- **Canonical Lock-Ordered Finalization (`_finalize_grant_tx`)**:
  - Acquires `FOR UPDATE` locks in order `access_provisioning_outbox` → `access_requests` → `approval_requests` via `OutboxRepository.lock_for_finalization(outbox_id=..., worker_id=..., fencing_token=...)`.
  - Rejects stale fencing tokens (`"stale_fenced"`) without modifying grants or requests.
  - Handles mid-flight cancellation/rejection (`access_req.status == "rejected"` or `approval_req.status == "rejected"`): never marks `executed`, marks outbox `"cancelled"`, calls `deprovision(...)`, and if deprovision fails/unknown, records `AccessGrant(status="revoked")` + `access_grant.cancellation_alert` audit event.
  - Persists `AccessGrant(is_mock=True)` idempotently (handling `IntegrityError`), marks `AccessRequest.status = "executed"`, completes linked `WorkflowExecution`, notifies requester, and logs secret-free `access_grant.created` audit event.
- **Admin Dead-Letter Requeue (`requeue_dead_letter_event`)**: IT-Admin-only, non-self, audited (`outbox.requeued`) reset of `dead_letter` outbox items when no `AccessGrant` exists.

### 1.2 `ApprovalService.decide_approval` Integration (`backend/app/services/approval_service.py`)
- Updated `decide_approval(..., enqueue_only: bool = False)` to atomically enqueue `AccessProvisioningOutbox(status="pending")` in Tx 1 alongside `ApprovalDecision` via `ApprovalRepository.create_decision_with_outbox(...)`.
- Preserved backward compatibility for existing synchronous callers (`enqueue_only=False`), keeping the outbox row synchronized (`status="completed"`) when `AccessExecutionService` completes, while allowing `enqueue_only=True` for asynchronous worker execution.

---

## 2. Transaction Boundaries & Safety Invariants

1. **Tx 1 (`ApprovalService.decide_approval`)**: Locks `access_requests` → `approval_requests`, enforces OPA `access.decide`, commits `ApprovalDecision` + `AccessProvisioningOutbox` atomically.
2. **Tx A (`OutboxLeaseService.claim_available_events`)**: `FOR UPDATE SKIP LOCKED` claim + `fencing_token += 1` + immediate commit.
3. **External Window (Zero DB Locks Held)**: Read-only snapshot → `OPAClient.authorize_worker_execution` → `lookup_existing_grant` / `invoke_provision_with_timeout(..., <= 15s)`.
4. **Tx B (`_finalize_grant_tx` / `_handle_failure`)**: Canonical lock order `outbox` → `access_request` → `approval_request` with `fencing_token` guard; atomic `AccessGrant` + status + notification + audit commit.
5. **No Background Loop Activated**: `run_once` is invoked explicitly; no continuous daemon or deployment configuration was modified.

---

## 3. Verification Results

| Check | Command | Result |
|---|---|---|
| OPA Policy Unit Tests | `docker exec enterpriseos-opa opa test /policies -v` | **21/21 PASS** |
| Ruff | `.\.venv\Scripts\ruff.exe check .` | **Passed** (0 errors) |
| Mypy | `.\.venv\Scripts\mypy.exe app evals` | **Passed** (`142` source files, 0 issues) |
| Import-linter | `.\.venv\Scripts\lint-imports.exe` | **Passed** (`109` files, 3 contracts kept, 0 broken) |
| Pytest (Approval & Worker Suites) | `.\.venv\Scripts\pytest.exe -q tests/test_provisioning_worker.py tests/test_provisioner_adapter.py tests/test_outbox_lease_engine.py tests/test_outbox_foundation.py tests/test_worker_authz.py tests/test_approval_service.py tests/test_approvals_api.py` | **19 passed** (0 failed, 0 skipped; 2 LangGraph deprecation warnings) |

Tests verified:
- End-to-end `ApprovalService.decide_approval(enqueue_only=True)` → `ProvisioningWorkerService.run_once` against live OPA (`enterpriseos-opa`) and `OfflineMockAccessProvisioner`.
- Concurrent workers (`asyncio.gather`), stale worker fencing (`stale_fenced`), and separation of `ApprovalRequest.expires_at` from `execution_deadline_at`.
- OPA `503` retry → recovery, `timeout_after_apply` → `lookup_existing_grant` reconciliation, OPA `403` → `dead_letter`, and IT Admin `requeue_dead_letter_event` (with non-admin rejection).
- Mid-flight cancellation/rejection deprovisioning without ever marking `executed`.
- Zero lingering `enterpriseos_eval_*` databases; `enterpriseos` and `enterpriseos_demo` untouched.

---

## 4. Known Limitations

- Continuous worker scheduling/daemon execution (`python -m app.workers.provisioning` / container entrypoint) and HTTP admin requeue endpoints remain deferred until the worker deployment phase.
- `OfflineMockAccessProvisioner` is used exclusively; real external IAM connectors remain out of scope.
- `ApprovalService.decide_approval` defaults `enqueue_only=False` for backward compatibility with existing synchronous API/eval tests until worker containers are enabled in production.
