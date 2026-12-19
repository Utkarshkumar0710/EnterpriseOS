# EnterpriseOS Phase 7.2.2.0 — Integration & Readiness Audit

**Date:** 2026-12-19  
**Audit Mode:** Strictly Read-Only (no files, configs, migrations, services, or databases modified)  
**Scope:** Approval-to-outbox wiring, safe configuration transition, FastAPI `/health/ready`, and frontend async status UX

---

## 1. Current-State Architecture & Classified Findings

| Severity | ID | Finding & Evidence | Impact |
|---|---|---|---|
| **High** | **H-01** | **`ApprovalService.decide_approval` ignores `settings.provisioning_worker_enabled`** (`backend/app/api/v1/approvals.py:82`, `backend/app/services/approval_service.py:237`) | Enabling `PROVISIONING_WORKER_ENABLED=true` today leaves `enqueue_only=False` by default, causing **both** the HTTP request and `ProvisioningWorkerRunner` to race on provisioning. |
| **High** | **H-02** | **No `/api/v1/health/ready` readiness probe** (`backend/app/main.py:62-65` only exposes `/api/v1/health/live`) | Load balancers/orchestrators route traffic to API instances even when PostgreSQL, Redis, or OPA is down or the app is shutting down. |
| **Medium** | **M-01** | **Frontend `ApprovalDetailPanel` lacks async-queued indicator / auto-refresh** (`frontend/src/components/approvals/ApprovalDetailPanel.tsx:123-135, 190-209`) | When `enqueue_only=True` returns `approved`/`execution_pending` with `grant=null`, reviewers see `"Decision recorded (approved)."` with no hint that provisioning is queued asynchronously or auto-refresh to `"executed"`. |
| **Medium** | **M-02** | **`dispose_engine()` omitted from FastAPI `lifespan` shutdown** (`backend/app/main.py:21-29` vs. `database.py:56-62`) | Runtime SQLAlchemy engine connections are not explicitly disposed when FastAPI shuts down. |
| **Low** | **L-01** | **`useBackendHealth` polls `/health/live` only** (`frontend/src/hooks/useBackendHealth.ts:21-28`, `apiClient.ts:222-228`) | Admin UI badge shows `"ok"` even if Redis/OPA/DB is degraded (acceptable for basic liveness; `/health/ready` can be surfaced in Admin health summary). |

---

## 2. Approval-to-Outbox Integration & Safe Configuration Transition

- **Current `enqueue_only` Behavior**:
  - `ApprovalService.decide_approval` (`approval_service.py:232-459`) atomically inserts `ApprovalDecision` + `AccessProvisioningOutbox(status="pending")` in Tx 1 (`L388-434`).
  - Both Tx 1 and the `replayed=True` branch (`L267-345`) honor `enqueue_only=True` (skipping `AccessExecutionService` without creating duplicate decisions or outbox rows) and `enqueue_only=False` (executing synchronously and syncing `outbox.status = "completed"`).
- **Proposed Safe Transition**:
  - Change `decide_approval(..., *, enqueue_only: bool | None = None)` so:
    ```python
    effective_enqueue_only = (
        self._settings.provisioning_worker_enabled
        if enqueue_only is None
        else enqueue_only
    )
    ```
  - **Fail-Closed Guarantee**:
    - When `provisioning_worker_enabled=False` (default): `ProvisioningWorkerRunner` refuses startup (`WorkerDisabledError`), `decide_approval` executes synchronously (`effective_enqueue_only=False`) and syncs `outbox.status = "completed"`, preserving 100% existing API behavior.
    - When `provisioning_worker_enabled=True`: `decide_approval` automatically switches to `effective_enqueue_only=True` (zero synchronous external I/O in HTTP handlers), `reconcile_stuck_executions()` returns `{"reconciled": 0, "failed": 0}` (`approval_service.py:583-584`), and `ProvisioningWorkerRunner` processes the outbox asynchronously.
    - Explicit `enqueue_only=True`/`False` overrides remain supported for isolated tests.
- **Configuration Invariants (`Settings`)**:
  - `provisioning_lease_duration_seconds >= 60`
  - `provisioning_timeout_seconds <= 15.0`
  - `provisioning_lease_duration_seconds >= 3 * provisioning_timeout_seconds`
  - `provisioning_worker_shutdown_grace_seconds >= provisioning_timeout_seconds` and `< provisioning_lease_duration_seconds`

---

## 3. API Readiness (`/health/ready`) vs. Worker Readiness

| Endpoint | Mandatory Checks | Timeout / Failure Response | Security |
|---|---|---|---|
| **API `GET /api/v1/health/live`** (`main.py:62-65`) | Process/event loop alive only | `200 {"status": "ok", "service": ...}` | No DB/Redis/OPA calls. |
| **API `GET /api/v1/health/ready`** (Proposed) | 1. `not app.state.is_shutting_down`<br>2. PostgreSQL `SELECT 1` (`1.0s`)<br>3. Redis `PING` (`1.0s`, fail-closed rate limits)<br>4. OPA `GET /health` (`opa_timeout_ms` = `500ms`) | `200 {"status": "ready", "checks": {"database": "ok", "redis": "ok", "opa": "ok"}}` or `503 {"status": "not_ready", "checks": {...}}` with `"ok"` / `"unavailable"` only | Never expose DSNs, credentials, IPs, or exception strings. |
| **Worker Readiness** (`PHASE_7_2_0`) | 1. `not shutdown_event.is_set()`<br>2. PostgreSQL `SELECT 1` (`1.0s`)<br>3. OPA `GET /health` (`500ms`) | `200` or `503` on internal loopback only | Redis is **not** required by `ProvisioningWorkerService`. |

- In `main.py` `lifespan`: initialize `app_instance.state.is_shutting_down = False`; in `finally:`, set `app_instance.state.is_shutting_down = True` before closing checkpointer, Redis, and calling `await dispose_engine()`.

---

## 4. Frontend Behavior & Impact

- **Already Supported (`ApprovalStatusBadges.tsx:8-19`, `ApprovalDetailPanel.tsx:131-135, 190-209`)**:
  - Badges and detail views already handle `"approved"`, `"execution_pending"` (`"Execution Pending"`), `"executed"` (`"Executed"`), `"execution_failed"` (`"Execution Failed"`), `detail.grant === null`, and `MockGrantBadge` (`"Simulated by OfflineMockAccessProvisioner — no real external permissions were provisioned."`).
- **Recommended UI Enhancements (Phase 7.2.2.2)**:
  - In `ApprovalDetailPanel.tsx` (and `AccessRequestsPage` detail view), when `detail.status === "approved"` and `detail.access_request_status in ("approved", "execution_pending")` and `detail.grant === null`, display an informational banner (`"Approval recorded — queued for asynchronous provisioning"`) with a **Refresh Status** button (and optional bounded 3s–5s polling while open until `executed`/`execution_failed`).
  - When `detail.access_request_status === "execution_failed"`, display a clear failure notice advising IT Admin review/requeue.

---

## 5. Testing Strategy

1. **Worker disabled (`provisioning_worker_enabled=False`)**: `POST /api/v1/approvals/{id}/decision` returns `executed` + `grant` (`is_mock=True`) and `outbox.status == "completed"`.
2. **Async enabled (`provisioning_worker_enabled=True`)**: `POST /api/v1/approvals/{id}/decision` returns `200` with `access_request_status="approved"`, `grant=None`, `outbox.status="pending"`; `reconcile_stuck_executions()` returns `0`; `ProvisioningWorkerRunner` executes grant to `"executed"`.
3. **Duplicate approval replay**: Replay with `provisioning_worker_enabled=True` returns `replayed=True`, `grant=None`, zero duplicate `ApprovalDecision` / `AccessProvisioningOutbox` rows.
4. **Worker unavailable after approval**: Approved request stays safely in `outbox.status="pending"` / `access_request_status="approved"` until worker starts and drains it.
5. **API `/health/ready`**: Returns `200` when DB/Redis/OPA are healthy; returns `503` (with sanitized `"unavailable"` status) during DB outage, Redis outage, OPA outage, or `is_shutting_down=True`.
6. **Frontend tests**: Vitest/RTL tests for queued-provisioning banner, refresh/poll transition from `approved` → `executed`, and `execution_failed` state.

---

## 6. Ordered Implementation Milestones & Approval Requirements

1. **Phase 7.2.2.1 (Backend Integration & Readiness — Requires Approval)**:
   - Wire `effective_enqueue_only` in `ApprovalService.decide_approval`, add `GET /api/v1/health/ready` + `is_shutting_down` + `await dispose_engine()` in `main.py`, and add integration tests (keeping `provisioning_worker_enabled=False`).
2. **Phase 7.2.2.2 (Frontend Async Status UX — Requires Approval)**:
   - Add queued-provisioning banner + Refresh/bounded polling in `ApprovalDetailPanel.tsx` / `useApprovals.ts` + Vitest tests.
3. **Explicit Separate Approvals Required**:
   - Activating `PROVISIONING_WORKER_ENABLED=true` in any environment.
   - Production Dockerfiles / `docker-compose.prod.yml` (Phase 7.2.3).
