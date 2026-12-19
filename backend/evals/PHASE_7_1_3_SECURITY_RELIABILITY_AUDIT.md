# EnterpriseOS Phase 7.1.3 — Durable Provisioning Security & Reliability Audit

**Date:** 2026-12-19  
**Audit Mode:** Strictly Read-Only (no code, tests, migrations, configs, or databases modified)  
**Executive Verdict:** **PASS WITH CONDITIONS** (for Phase 7.1.2.5 milestone) / **NOT SAFE FOR CONTINUOUS WORKER ACTIVATION YET**

---

## Executive Summary

The integrated durable provisioning lifecycle (`0008_access_provisioning_outbox`, `OutboxRepository`, `OutboxLeaseService`, `OPAClient.authorize_worker_execution`, `access.rego`, `Provisioner`/`OfflineMockAccessProvisioner`, `ProvisioningWorkerService`, and `ApprovalService.decide_approval`) establishes strong foundational guarantees:

- **Fencing & Concurrency**: `FOR UPDATE SKIP LOCKED` claiming (`outbox_repository.py:42-69`), monotonic `fencing_token` increments, and conditional SQL updates/locks (`renew_lease` at `L71-106`, `lock_for_finalization` at `L108-157`) prevent stale workers from renewing, retrying, or completing grants.
- **Transaction & Lock Discipline**: Claims commit before external I/O (`outbox_lease_service.py:113-133`), read context is snapshotted into `_LoadedExecutionContext` before releasing the read transaction (`provisioning_worker_service.py:130-217`), and finalization acquires `FOR UPDATE` locks in canonical order `access_provisioning_outbox` → `access_requests` → `approval_requests`.
- **OPA & Provenance Fail-Closed Security**: `provisioning_worker` holds zero human roles (`context.py:67-76`), `ToolGateway` blocks forged worker/provenance keys (`gateway.py:47-63`), `OPAClient.authorize_worker_execution` and `access.rego:111-147` require verified non-self human approval provenance and fail closed (`403`/`503`).
- **Least Privilege**: `0008_access_provisioning_outbox.py:136-139` revokes default `DELETE` from `enterpriseos_runtime`, restricting it to `SELECT, INSERT, UPDATE` only.

However, **three Medium** and **two Low** findings must be remediated before activating a continuous background worker in production.

---

## 1. Detailed Verification Across 9 Audit Dimensions

| # | Dimension | Verification Status & Evidence |
|---|---|---|
| **1** | **Fencing** | **Verified (with 1 Medium gap)**: `OutboxRepository.renew_lease` (`outbox_repository.py:94-101`) and `lock_for_finalization` (`L134-142`) enforce `status == 'processing' AND lease_owner == worker_id AND fencing_token == fencing_token`. **Gap (F-01)**: `OutboxLeaseService.cancel_event` (`outbox_lease_service.py:263-281`) calls `lock_for_finalization(outbox_id=outbox_id)` without `worker_id`/`fencing_token` when called from `ProvisioningWorkerService._process_claimed_lease` (`L262-270`). |
| **2** | **Transactions** | **Verified**: `claim_available_events` commits immediately (`outbox_lease_service.py:113`); `_load_execution_context` snapshots plain values and rolls back (`provisioning_worker_service.py:216-217`); zero external I/O occurs under DB locks; `lock_for_finalization` enforces `outbox -> access_request -> approval_request`. |
| **3** | **Authorization** | **Verified**: `build_provisioning_worker_actor()` (`context.py:67-76`) has `role_names=frozenset()`, `is_service_account=True`; `access.rego:111-147` binds `actor_type="worker"`, `initiated_by="provisioning_worker"`, `_has_valid_human_approval_provenance`, `approver_user_id != requester_user_id`, and `parameter_hash_matches`; `ToolGateway` blocks forged `actor_type`/`approval_provenance`/`execution_context`/`initiated_by` (`gateway.py:58-61`). OPA `503`/timeout/malformed JSON fails closed. |
| **4** | **Idempotency & Recovery** | **Verified (with 2 Medium gaps)**: `attempt_count > 1` calls `lookup_existing_grant` before `provision` (`provisioning_worker_service.py:338-347`), `unknown_outcome` reconciles via `lookup_existing_grant` (`L354-368`), and `uq_access_grants_*` / `uq_access_provisioning_outbox_*` prevent duplicate DB rows. **Gaps**: (F-02) `ApprovalService.decide_approval` `replayed=True` (`approval_service.py:267-292`) and `reconcile_stuck_executions()` (`L530-589`) bypass `enqueue_only`/outbox locks; (F-03) `_finalize_grant_tx` `IntegrityError` handler (`provisioning_worker_service.py:465-475`) does not inspect constraint name or verify reloaded `AccessGrant` fields. |
| **5** | **Cancellation & Revocation** | **Verified (with 1 Low gap)**: Mid-flight `rejected` status in `_finalize_grant_tx` (`L430-448`) marks outbox `'cancelled'`, never marks `'executed'`, and calls `_compensate_cancelled_grant` (`L520-574`) which calls `deprovision` or creates `AccessGrant(status="revoked")` + `access_grant.cancellation_alert`. **Gap (F-04)**: `_compensate_cancelled_grant` does not catch unexpected exceptions from `deprovision()` to guarantee fallback to `AccessGrant(status="revoked")` + alert. Note: pre-claim cancellation of an approved request relies on `AccessRequest.status = 'rejected'` since `'cancelled'` is not in `ck_access_requests_status_valid` (`0007:22-28`). |
| **6** | **Expiry & Retries** | **Verified**: `ApprovalRequest.expires_at` is checked only for `pending` approvals (`approval_service.py:320-351, 461-504`); `ProvisioningWorkerService` uses `lease.execution_deadline_at` (`provisioning_worker_service.py:272-278`). Retry backoff + dead-letter + admin `requeue_dead_letter_event` (`L622-667`) are enforced. |
| **7** | **Least Privilege & Data Safety** | **Verified**: `0008:136-139` grants `SELECT, INSERT, UPDATE` only to `enterpriseos_runtime` (no `DELETE`, no DDL); `sanitize_error_code` (`outbox_lease_service.py:32-37`) restricts `last_error_code` to 128 safe chars; audit logs are append-only (`trg_audit_logs_immutable`); `OfflineMockAccessProvisioner` sets `is_mock=True`. |
| **8** | **Backward Compatibility** | **Verified (with F-02 caveat)**: Existing `POST /api/v1/approvals/{approval_id}/decision` behavior is preserved (`enqueue_only=False` default), and `decide_approval` atomically enqueues + syncs `access_provisioning_outbox`. |
| **9** | **Testing Gaps** | **Verified Coverage**: `21/21` OPA tests, `19` targeted pytest tests passed. Uncovered scenarios listed in §3 below. |

---

## 2. Classified Findings

| Severity | ID | Location & Evidence | Risk & Impact | Mandatory Remediation |
|---|---|---|---|---|
| **Medium** | **F-01** | `backend/app/services/outbox_lease_service.py:263-281` & `provisioning_worker_service.py:262-270` | `cancel_event` calls `lock_for_finalization(outbox_id=outbox_id)` without `worker_id`/`fencing_token`. A stale worker seeing `rejected` could cancel an outbox row without token verification. | Add optional `worker_id`/`fencing_token` parameters to `cancel_event` and pass `lease.worker_id`/`lease.fencing_token` when called by a claimed worker. |
| **Medium** | **F-02** | `backend/app/services/approval_service.py:267-292, 530-589` | `decide_approval` `replayed=True` does not honor `enqueue_only=True` and does not sync `access_provisioning_outbox.status`; `reconcile_stuck_executions()` runs `AccessExecutionService` without checking if an outbox lease (`processing`) is active. | Honor `enqueue_only` on `replayed=True`, sync outbox status if `AccessExecutionService` executes, and retire/gate `reconcile_stuck_executions()` once the outbox worker is active. |
| **Medium** | **F-03** | `backend/app/services/provisioning_worker_service.py:465-475` | `_finalize_grant_tx` catches `IntegrityError` on `create_grant` without checking `constraint_name` (`uq_access_grants_*`) or verifying reloaded `AccessGrant` matches `(access_req_id, decision_id, requester_user_id)`. | Mirror `AccessExecutionService` (`L277-298`): inspect `uq_access_grants_*`, reload `AccessGrant`, verify matching IDs/user, and re-raise otherwise. |
| **Low** | **F-04** | `backend/app/services/provisioning_worker_service.py:534-540` | If `self._provisioner.deprovision(...)` raises an unexpected exception, `_compensate_cancelled_grant` aborts before recording `AccessGrant(status="revoked")` and `access_grant.cancellation_alert`. | Wrap `deprovision(...)` in `try/except Exception` so unexpected failures log a sanitized error and fall through to `AccessGrant(status="revoked")` + `cancellation_alert`. |
| **Low** | **F-05** | `backend/app/services/provisioner.py:139-143` | `OfflineMockAccessProvisioner` stores `_grants_by_key` in process-local memory; state does not survive worker restarts (acceptable for mock-only, not for production IAM). | Keep documented as mock-only; require persistent remote state/idempotency keys for future Phase 7.2+ IAM connectors. |

---

## 3. Test Evidence & Uncovered Scenarios

- **Observed Passing Evidence (Phase 7.1.2.5)**:
  - OPA policy suite: `21/21 PASS`
  - Ruff, Mypy (`142` files), Import-linter (`109` files, `3` contracts kept): Passed
  - Targeted Pytest (`7` suites): `19 passed`
- **Uncovered Scenarios (Testing Gaps)**:
  1. `_compensate_cancelled_grant` fallback path when `deprovision()` returns `retryable_failure`/`permanent_failure` or raises an exception (verifying `AccessGrant(status="revoked")` + `access_grant.cancellation_alert`).
  2. `ProvisioningWorkerService` handling `permanent_failure` directly from `Provisioner`.
  3. `ApprovalService.decide_approval` idempotent replay (`replayed=True`) with `enqueue_only=True` and concurrent `reconcile_stuck_executions()` vs. `ProvisioningWorkerService`.
  4. HTTP-level `POST /api/v1/admin/outbox/{id}/requeue` endpoint (not yet implemented).
  5. Multi-process / SIGTERM crash recovery of a live worker container.

---

## 4. Explicit Decision on Continuous Worker Activation

**Decision: NOT SAFE FOR CONTINUOUS WORKER ACTIVATION YET.**

While the Phase 7.1.2.5 service/library implementation **PASSES WITH CONDITIONS**, activating a continuous background worker loop must wait until:
1. Findings **F-01**, **F-02**, **F-03**, and **F-04** are remediated and covered by regression tests.
2. `ApprovalService.decide_approval` defaults to `enqueue_only=True` (or `reconcile_stuck_executions` is retired) so HTTP requests and background workers cannot race on provisioning.
3. A dedicated worker entrypoint (`python -m app.workers.provisioning`) with graceful `SIGTERM` shutdown, health/readiness reporting, and a persistent/production provisioner adapter is implemented.
