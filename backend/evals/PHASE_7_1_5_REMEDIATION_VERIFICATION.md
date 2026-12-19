# EnterpriseOS Phase 7.1.5 — Independent Remediation Verification

**Date:** 2026-12-19  
**Audit Mode:** Strictly Read-Only Verification (no files, configs, migrations, or databases modified)  
**Verdict:** **PASS** (for Phase 7.1 durable provisioning codebase & remediations)

---

## 1. Independent Verification of Findings F-01 through F-05

### F-01 — Cancellation Fencing: **PASS**
- **Evidence**:
  - `backend/app/services/outbox_lease_service.py:275-310` (`OutboxLeaseService.cancel_event`):
    - Accepts `worker_id: str | None = None` and `fencing_token: int | None = None`.
    - Enforces `(worker_id is None) != (fencing_token is None)` → raises `ValidationError` (`L289-290`).
    - Calls `self._repo.lock_for_finalization(outbox_id=outbox_id, worker_id=worker_id, fencing_token=fencing_token)` (`L292-296`).
    - When `locked is None`, rolls back and raises `ConflictError` if `worker_id` & `fencing_token` were provided (rejecting stale claims without mutation), or `NotFoundError` for missing unclaimed events (`L297-303`).
  - `backend/app/services/provisioning_worker_service.py:256-267` (`_process_claimed_lease`):
    - Passes `worker_id=lease.worker_id, fencing_token=lease.fencing_token` to `cancel_event(...)` and maps `ConflictError` to `"stale_fenced"`.

### F-02 — Approval Replay & Reconciliation: **PASS**
- **Evidence**:
  - `backend/app/services/approval_service.py:267-345` (`decide_approval`, `replayed=True` branch):
    - Checks `get_outbox_by_request(reloaded.access_request_id)` (`L285-287`) and enqueues an outbox row only if missing (`L288-310`), preventing duplicate `ApprovalDecision` or duplicate `AccessProvisioningOutbox` rows.
    - Runs `AccessExecutionService.execute_approved_request(...)` **only** when `not enqueue_only` (`L312-321`) and atomically syncs `synced_outbox.status = "completed"` (`L322-331`). When `enqueue_only=True`, returns `replayed=True` with `grant=None` so the worker handles execution.
  - `backend/app/core/config.py:74`: `provisioning_worker_enabled: bool = False`.
  - `backend/app/services/approval_service.py:571-653` (`reconcile_stuck_executions`):
    - Immediately returns `{"reconciled": 0, "failed": 0}` if `self._settings.provisioning_worker_enabled` is `True` (`L583-584`).
    - Skips any request whose outbox row is in `("processing", "completed", "dead_letter", "cancelled")` (`L592-599`), and syncs `"pending"`/`"retry_wait"` outbox rows to `"completed"` upon legacy reconciliation (`L633-639`).

### F-03 — `IntegrityError` Validation: **PASS**
- **Evidence**:
  - `backend/app/services/provisioning_worker_service.py:465-500` (`_finalize_grant_tx`):
    - Inspects `constraint_name` and `err_text` for `"uq_access_grants_access_request_id"` or `"uq_access_grants_approval_decision_id"` (`L469-478`); unrelated `IntegrityError`s roll back and re-raise (`L468, L479-480`).
    - For grant-uniqueness races, re-locks via `lock_for_finalization(outbox_id=..., worker_id=..., fencing_token=...)` (`L481-489`), reloads `AccessGrant`, and validates `reloaded is not None`, `reloaded.access_request_id == access_req.id`, `reloaded.approval_decision_id == decision_id`, `reloaded.user_id == requester_user_id`, and `reloaded.status == "active"`, rolling back and re-raising `exc` on any mismatch (`L490-499`).

### F-04 — Compensation Failure Handling: **PASS**
- **Evidence**:
  - `backend/app/services/provisioning_worker_service.py:430-448, 544-616` (`_finalize_grant_tx` & `_compensate_cancelled_grant`):
    - On `access_req.status == "rejected"` or `approval_req.status == "rejected"`, marks `outbox.status = "cancelled"`, commits, and never sets `access_req.status = "executed"` (`L430-448`).
    - `_compensate_cancelled_grant` wraps `self._provisioner.deprovision(...)` in `try ... except Exception` (`L560-575`). Both non-success `DeprovisionResult` statuses (`not in ("deprovisioned", "already_deprovisioned", "not_found")`) and unexpected exceptions fall through to the `else:` branch (`L588-615`), which persists `AccessGrant(status="revoked", revoked_at=now)` (if none exists) and `AuditLog(action="access_grant.cancellation_alert", outcome="failure")`, then commits (`L616`).

### F-05 — Mock Provisioner Limitation: **PASS**
- **Evidence**:
  - `backend/app/services/provisioner.py:149-162`: `OfflineMockAccessProvisioner` docstring explicitly documents its process-local in-memory state limitation and specifies remote `idempotency_key` persistence, `lookup_existing_grant`, `<= 15s` timeout, secret-free error codes, and idempotent `deprovision` requirements for future Phase 7.2+ real IAM adapters.

---

## 2. Phase 7.1.1 Safety Conditions (R-1 through R-6) Verification

| Condition | Verification |
|---|---|
| **R-1** (OPA `worker` + provenance) | **PASS** — `access.rego:111-147`, `OPAClient.authorize_worker_execution`, `21/21` OPA tests. |
| **R-2** (Timeout `<= 15s`, lease `>= 60s`, `>= 3x`) | **PASS** — `config.py:69-70` & runtime check (`LEASE_S: 60`, `TIMEOUT_S: 15.0`). |
| **R-3** (Canonical Tx B lock order) | **PASS** — `OutboxRepository.lock_for_finalization` locks `outbox -> access_requests -> approval_requests`. |
| **R-4** (Idempotency & lookup contract) | **PASS** — `Provisioner` Protocol (`provision`, `lookup_existing_grant`, `deprovision`) + lookup-before-retry. |
| **R-5** (Cancellation-in-flight compensation) | **PASS** — `_finalize_grant_tx` + `_compensate_cancelled_grant` verified with exception fallback. |
| **R-6** (`expires_at` vs. `execution_deadline_at`) | **PASS** — `ProvisioningWorkerService` evaluates `lease.execution_deadline_at` only. |

---

## 3. Configuration, Database State & Unverified Cases

- **Observed Settings & Databases**:
  - `provisioning_worker_enabled`: `False` (no continuous background worker loop active).
  - `enterpriseos`: `0002_identity_org` (untouched).
  - `enterpriseos_demo`: `0007_access_approvals` (untouched).
  - Lingering `enterpriseos_eval_*` databases: `[]` (none).
- **Latest Observed Test Baseline (from Phase 7.1.4)**:
  - OPA: `21/21 PASS`; Ruff, Mypy (`142` files), Import-linter (`109` files, `3` contracts): Passed; Full `pytest -q`: `172 passed`.
- **Unverified / Out-of-Scope Cases**:
  - Continuous worker daemon process (`python -m app.workers.provisioning`, `SIGTERM` graceful shutdown), HTTP `POST /api/v1/admin/outbox/{id}/requeue` router, and a real persistent external IAM connector are not yet implemented (deferred to worker deployment / Phase 7.2+).

---

## 4. Recommendation on Continuous Worker Activation

**KEEP CONTINUOUS WORKER DISABLED (`provisioning_worker_enabled=False`) FOR NOW.**

The Phase 7.1 durable provisioning engine and all five F-01–F-05 remediations are **verified and PASS**, but continuous background activation should wait until a dedicated worker entrypoint/container with `SIGTERM` shutdown, readiness/liveness monitoring, and a persistent production `Provisioner` adapter (replacing process-local `OfflineMockAccessProvisioner`) is implemented.
