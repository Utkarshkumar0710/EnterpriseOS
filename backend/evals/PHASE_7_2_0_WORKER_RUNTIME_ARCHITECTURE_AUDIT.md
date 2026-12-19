# EnterpriseOS Phase 7.2.0 — Worker Runtime Architecture & Operational Readiness Audit

**Date:** 2026-12-19  
**Audit Mode:** Strictly Read-Only (no files, configs, migrations, services, or databases modified)  
**Target Component:** Dedicated Durable Provisioning Worker Runtime (`python -m app.workers.provisioning`)

---

## 1. Current-State Assessment & Classified Findings

`ProvisioningWorkerService` (`backend/app/services/provisioning_worker_service.py`) provides a verified, single-batch `run_once(...)` execution engine backed by `OutboxLeaseService`, `OutboxRepository`, `OPAClient.authorize_worker_execution`, and `OfflineMockAccessProvisioner`. However, **no worker process, entrypoint, graceful shutdown, health/metrics server, or production container configuration exists yet**.

| Severity | ID | Finding & Evidence | Impact |
|---|---|---|---|
| **Critical** | **C-01** | **No persistent production IAM adapter** (`backend/app/services/provisioner.py:149-162`) | `OfflineMockAccessProvisioner` stores state in process-local memory (`_grants_by_key`, `_deprovisioned_refs`) and sets `is_mock=True`; cannot provision real enterprise IAM/cloud systems or survive worker restarts. |
| **High** | **H-01** | **No worker entrypoint or polling loop** (`backend/app/workers/` does not exist; `ProvisioningWorkerService` only has `run_once`) | Approved outbox events remain `'pending'` when `enqueue_only=True` unless invoked manually. |
| **High** | **H-02** | **No Dockerfiles or production Compose** (`infrastructure/docker/docker-compose.yml:1-83` only defines local `db`, `redis`, `opa`) | No reproducible non-root container image, `read_only` rootfs, `cap_drop`, CPU limits, or `opa` healthcheck. |
| **High** | **H-03** | **No readiness probe** (`backend/app/main.py:62-65` only exposes `/api/v1/health/live`) | Orchestrators cannot distinguish a starting/draining/DB-disconnected process from a healthy one. |
| **High** | **H-04** | **No worker metrics or centralized structured logging** (mixed `structlog` / stdlib `logging`; no Prometheus `/metrics`) | Operators cannot alert on dead-letter spikes, OPA 503 retries, lease expirations, or claim latency. |
| **Medium** | **M-01** | **`dispose_engine()` not called on shutdown** (`backend/app/main.py:21-29` omits `database.py:56-62` `dispose_engine()`) | DB connections are not cleanly closed on FastAPI shutdown; worker must explicitly call `await dispose_engine()`. |
| **Medium** | **M-02** | **No `SIGTERM`/`SIGINT` graceful drain** (no signal handling or bounded in-flight completion) | Hard kills during external I/O force 60s lease-expiry waits before reclaim. |
| **Medium** | **M-03** | **`decide_approval` defaults `enqueue_only=False`** (`approval_service.py:237`) | HTTP API still executes provisioning synchronously unless wired to `settings.provisioning_worker_enabled`. |
| **Medium** | **M-04** | **Unscheduled maintenance jobs** (`expire_stale_approvals` in `approval_service.py:505`; `cleanup_expired_checkpoints` in `workflow_service.py:495-532`) | Expired pending approvals and >30d LangGraph checkpoints are not swept automatically. |
| **Low** | **L-01** | **Missing DB `pool_timeout` / `command_timeout`** (`backend/app/core/database.py:16-24`) | Hung queries can tie up the 5+10 connection pool indefinitely. |

---

## 2. Proposed Architecture & Process Lifecycle

Run the durable provisioning worker as a **separate OS process / container** (`python -m app.workers.provisioning`), completely decoupled from the FastAPI/Uvicorn web process:

```mermaid
stateDiagram-v2
    [*] --> Starting: Load Settings, check provisioning_worker_enabled
    Starting --> DisabledExit: enabled == False (log & exit 0 cleanly)
    Starting --> Ready: DB SELECT 1 + OPA reachable + signal handlers
    Ready --> Claiming: Poll every poll_interval_seconds
    Claiming --> Processing: Claimed batch (>0) [locks committed & released]
    Claiming --> Sleeping: Empty batch (0)
    Sleeping --> Claiming: Timer elapsed & not shutting down
    Processing --> Claiming: Batch finished & not shutting down
    Ready --> Draining: SIGTERM / SIGINT received
    Claiming --> Draining: SIGTERM / SIGINT received
    Processing --> Draining: SIGTERM / SIGINT (stop new claims; await in-flight <= grace_s)
    Sleeping --> Draining: SIGTERM / SIGINT (wake immediately)
    Draining --> Stopped: In-flight done or grace timeout -> dispose_engine() & close HTTP
    Stopped --> [*]
```

### Startup, Polling, Shutdown & Recovery Flows
1. **Startup**:
   - Load `Settings` (`backend/app/core/config.py`). If `not settings.provisioning_worker_enabled`, log `"Provisioning worker disabled by configuration"` and exit `0` cleanly (never run an accidental loop).
   - Validate `provisioning_lease_duration_seconds >= 60`, `provisioning_timeout_seconds <= 15.0`, and `lease >= 3 * timeout`.
   - Register `SIGTERM` and `SIGINT` handlers setting `shutdown_event: asyncio.Event`.
   - Verify PostgreSQL connectivity (`SELECT 1`) and initialize the internal health/metrics server (bound to `127.0.0.1` or internal container IP only).
2. **Polling & Processing**:
   - While `not shutdown_event.is_set()`:
     - Run `ProvisioningWorkerService(session, opa_client=..., provisioner=...).run_once(worker_id=worker_id, batch_size=settings.provisioning_worker_batch_size)`.
     - **Important**: Process each claimed lease in `asyncio.wait_for(..., timeout=...)` or check `shutdown_event.is_set()` between items so shutdown stops claiming immediately.
     - On `0` claimed items, wait on `asyncio.wait_for(shutdown_event.wait(), timeout=settings.provisioning_worker_poll_interval_seconds)` so `SIGTERM` wakes the sleeper instantaneously.
3. **Graceful Shutdown**:
   - `shutdown_event.set()` stops all new claims.
   - Wait up to `provisioning_worker_shutdown_grace_seconds` (`25.0s`, strictly `> 15.0s` max provisioner timeout and `< 60s` lease) for the active in-flight item to finalize Tx B cleanly.
   - If the grace timeout expires while an external call is hung, cancel the task; its `60s` PostgreSQL lease expires safely and another worker reclaims it via `FOR UPDATE SKIP LOCKED` + `fencing_token += 1` + `lookup_existing_grant`.
   - Call `await dispose_engine()`, close shared `OPAClient` / health server, and exit `0`.

---

## 3. Health, Metrics & Structured Logging Design

- **Health Endpoints (Internal Loopback/Private Network Only — Never Public)**:
  - `GET /health/live`: Returns `200 {"status": "ok", "worker_id": ...}` while event loop is responsive.
  - `GET /health/ready`: Returns `200` **only** when (a) `not shutdown_event.is_set()`, (b) PostgreSQL `SELECT 1` succeeds within `1s`, and (c) OPA `/health` responds `200` within `500ms`; otherwise returns `503`. (Redis is not required by `ProvisioningWorkerService`, though API `/health/ready` must check DB, Redis, and OPA.)
- **Prometheus Metrics**:
  - Counters: `enterpriseos_worker_claims_total`, `enterpriseos_worker_completed_total`, `enterpriseos_worker_retries_total{error_code}`, `enterpriseos_worker_dead_letters_total{error_code}`, `enterpriseos_worker_cancelled_total`, `enterpriseos_worker_stale_fenced_total`, `enterpriseos_worker_lease_reclaims_total`.
  - Histogram: `enterpriseos_worker_item_duration_seconds`.
  - Gauge: `enterpriseos_worker_ready` (`1` or `0`), `enterpriseos_worker_in_flight`.
- **Structured Logging**:
  - Emit JSON logs (`structlog`) with `worker_id`, `outbox_id`, `access_request_id`, `fencing_token`, `attempt_count`, `status`, and `duration_ms`. Never log `password`, `token`, `secret`, `authorization`, or raw external exception bodies.

---

## 4. Docker & Runtime Security Recommendations

Keep `infrastructure/docker/docker-compose.yml` for local development only. For production (`docker-compose.prod.yml`):
- **Dedicated `provisioning-worker` service**: Separate container from `api` (`command: ["python", "-m", "app.workers.provisioning"]`), **zero** `ports:` exposed publicly.
- **Least-Privilege Container Hardening**:
  - Non-root user (`user: "10001:10001"` in multi-stage `Dockerfile`).
  - `read_only: true` with `tmpfs: ["/tmp:noexec,nosuid,size=64m"]`.
  - `cap_drop: ["ALL"]`, `security_opt: ["no-new-privileges:true"]`.
  - Explicit resource limits (`mem_limit: 512m`, `cpus: "0.5"`).
  - Container `healthcheck` probing internal `http://127.0.0.1:8090/health/live` (or process heartbeat file).
  - `restart: unless-stopped` with `stop_grace_period: 35s` (`> 25s` worker drain grace).
- **Database Role**: Worker connects strictly via `DATABASE_URL` (`enterpriseos_runtime`: `SELECT, INSERT, UPDATE` on `access_provisioning_outbox`, zero `DELETE`, zero DDL).

---

## 5. Required Configuration

Add to `Settings` (`backend/app/core/config.py`):
- `provisioning_worker_enabled: bool = False` (already added in Phase 7.1.4; keep `False` by default)
- `provisioning_worker_poll_interval_seconds: float = Field(default=2.0, ge=0.5, le=60.0)`
- `provisioning_worker_batch_size: int = Field(default=10, ge=1, le=50)`
- `provisioning_worker_shutdown_grace_seconds: float = Field(default=25.0, ge=15.0, le=55.0)` (enforced `>= provisioning_timeout_seconds` and `< provisioning_lease_duration_seconds`)
- `provisioning_worker_health_host: str = "127.0.0.1"`
- `provisioning_worker_health_port: int = Field(default=8090, ge=1024, le=65535)`

---

## 6. Testing Strategy & Operational Runbook

- **Automated Tests (Isolated Disposable DBs)**:
  1. Multi-worker concurrency (`2` worker loops racing on `N` queued events → zero duplicate grants).
  2. Lease expiry & reclaim after simulated worker crash (`SIGKILL` / aborted task).
  3. `SIGTERM` / `shutdown_event` mid-flight: stops claiming new items, finishes active item within grace window, disposes engine.
  4. `SIGTERM` when external call exceeds grace window: aborts cleanly without corrupting DB; second worker reclaims after lease expiry.
  5. DB/OPA outage during polling: readiness flips to `503`, loop backs off without crashing, recovers when dependencies return.
- **Operational Runbook**:
  - **Dead-letter triage**: Query `access_provisioning_outbox WHERE status = 'dead_letter'`, inspect sanitized `last_error_code` and `audit_logs`, fix root cause (e.g. OPA/target policy), and trigger audited admin requeue.
  - **Stuck leases**: If a worker dies without graceful shutdown, leases auto-expire in `<= 60s` and are reclaimed by healthy workers.

---

## 7. Production Boundary & Items Requiring Separate Approval

- **Mock Boundary**: `OfflineMockAccessProvisioner` remains the **only** available adapter (`is_mock=True`, process-local memory). **It is NOT production-ready for real enterprise IAM.**
- **Real IAM Adapter Prerequisites (Future Phase 7.3+)**: Persistent target-system API client with remote `idempotency_key` support, `lookup_existing_grant` against live IAM state, `<= 15s` HTTP timeouts, vault/secrets-manager credential injection, and idempotent `deprovision`.
- **Items Requiring Separate Explicit Approval Before Implementation**:
  1. **Phase 7.2.1**: Implement `backend/app/workers/provisioning.py` entrypoint, signal handling, graceful drain, internal health/metrics server, and worker lifecycle tests (keeping `provisioning_worker_enabled=False` by default).
  2. **Phase 7.2.2**: Wire `ApprovalService.decide_approval` (`enqueue_only = settings.provisioning_worker_enabled`) in `backend/app/api/v1/approvals.py` and add API `/health/ready` + `dispose_engine()` in `main.py`.
  3. **Phase 7.2.3**: Create production `Dockerfile`s and `docker-compose.prod.yml` (separate from local dev).
  4. **Explicit Activation Approval**: Setting `PROVISIONING_WORKER_ENABLED=true` in any staging/production environment.
  5. **Future Real IAM Connector**: Implementing any non-mock `Provisioner` adapter.
