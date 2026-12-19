# EnterpriseOS Phase 7.1 — Durable Access Provisioning Design Audit

**Date:** 2026-12-19  
**Audit Mode:** Strictly Read-Only Design Audit (no code, migrations, or databases modified)  
**Target Architecture:** Transactional Outbox + Lease-Based Worker for Durable Access Provisioning

---

## 1. Current-State Architecture

### 1.1 Exact Lifecycle: Request → Approval → Decision → Provisioning → Grant → Audit

1. **Request Creation (`AccessRequestService.create_pending_request`, `backend/app/services/access_request_service.py:241-378`)**:
   - Validates human active actor (`_ensure_eligible_actor`), enforces OPA `access.create` (`L252-253`), validates resource against `_CATALOG_BY_ID`, and checks `(requester_user_id, idempotency_key)` uniqueness.
   - Resolves approver (`direct_manager` → `department_head` → `admin`), computes canonical `parameter_hash` (`L89-105`), inserts `AccessRequest(status="pending")` and `ApprovalRequest(status="pending")`, stages notification (`notify_user`) and audit events (`access_request.created`, `approval.assigned`), and commits.
2. **Approval Decision — Transaction 1 (`ApprovalService.decide_approval`, `backend/app/services/approval_service.py:232-459`)**:
   - Replays idempotent requests (`get_decision_by_idempotency`, `L245-302`); if `decision == "approved"` and `grant is None` with status in `("approved", "execution_pending", "execution_failed")`, re-invokes `execute_approved_request` (F-01).
   - Acquires `FOR UPDATE` row locks in order `access_requests` → `approval_requests` (`lock_access_and_approval`, `approval_repository.py:58-93`).
   - Validates non-self-approval, live manager/admin authority, non-expiry, `pending` status, canonical `parameter_hash`, and OPA `access.decide`.
   - Inserts append-only `ApprovalDecision` (`trg_approval_decisions_no_mutation` & `trg_approval_decisions_no_self`, `0007_access_approvals.py:192-253`), updates `ApprovalRequest.status`, updates `AccessRequest.status` (`"approved"` or `"rejected"`), logs `approval.decided`, and **commits Tx 1** (`L434`).
3. **Provisioning & Grant — Transaction 2 (`AccessExecutionService.execute_approved_request`, `backend/app/services/access_execution_service.py:95-334`)**:
   - Immediately called in-process after Tx 1 commit (`approval_service.py:436-445`).
   - Acquires `FOR UPDATE` row locks (`lock_access_request_for_execution`, `approval_repository.py:95-127`).
   - Reconciles if `AccessGrant` already exists (`get_grant_by_request`); revalidates `approved` state, non-expiry, active requester, `parameter_hash`, and OPA `access.execute` (`execution_context={"initiated_by": "approval_service"}`).
   - Sets `access_requests.status = "execution_pending"` (`flush()`), then calls `await self._provisioner.provision(...)` (`L217-222`) **while holding PostgreSQL `FOR UPDATE` locks**.
   - On success, inserts `AccessGrant` (handling `IntegrityError` on `uq_access_grants_access_request_id` / `uq_access_grants_approval_decision_id`), sets `access_requests.status = "executed"`, completes linked `WorkflowExecution`, notifies requester, logs `access_grant.created`, and **commits Tx 2** (`L333`).
   - On provisioner failure, marks `access_requests.status = "execution_failed"`, fails `WorkflowExecution`, notifies requester & approver, logs `access_grant.execution_failed`, commits, and raises `ServiceUnavailableError` (`503`).

```mermaid
sequenceDiagram
    participant UI as Approver UI
    participant API as POST /approvals/{id}/decision
    participant AS as ApprovalService (Tx 1)
    participant ES as AccessExecutionService (Tx 2)
    participant DB as PostgreSQL
    participant OPA as OPA
    participant PROV as MockAccessProvisioner

    UI->>API: Decide (approved, idempotency_key)
    API->>AS: decide_approval()
    AS->>DB: SELECT ... FOR UPDATE (access_requests, approval_requests)
    AS->>OPA: access.decide
    AS->>DB: INSERT approval_decisions, UPDATE status='approved', INSERT audit_logs
    AS->>DB: COMMIT Tx 1
    AS->>ES: execute_approved_request() [in-process]
    ES->>DB: SELECT ... FOR UPDATE (access_requests, approval_requests)
    ES->>OPA: access.execute (initiated_by=approval_service)
    ES->>DB: UPDATE status='execution_pending' (FLUSH, LOCK HELD)
    ES->>PROV: provision() [EXTERNAL I/O UNDER LOCK]
    PROV-->>ES: external_grant_id
    ES->>DB: INSERT access_grants, UPDATE status='executed', INSERT notifications & audit_logs
    ES->>DB: COMMIT Tx 2
    API-->>UI: 200 ApprovalDecisionResultResponse
```

### 1.2 Identified Failure Points & Bottlenecks
- **Long-held `FOR UPDATE` locks across external I/O** (`access_execution_service.py:103-106, 217-222`): Real IdP/cloud API latency or hangs hold row locks and DB pool connections (`pool_size=5, max_overflow=10`), risking pool exhaustion.
- **No durable async retry queue**: If Tx 2 fails transiently (IdP 503, OPA 503, process crash), recovery relies on manual client retry with the same `idempotency_key` or manual invocation of `ApprovalService.reconcile_stuck_executions()`, which is not wired to any scheduler/worker.
- **In-request timeout coupling**: `POST /api/v1/approvals/{approval_id}/decision` blocks the HTTP request until external provisioning completes.

---

## 2. Durable Outbox & Lease Architecture

### 2.1 Core Principles
- **Delivery vs. Effects**: Outbox delivery is **at-least-once**; **effects are idempotent (effectively once)** via deterministic `idempotency_key` + `external_operation_id` + DB unique constraints (`uq_access_grants_access_request_id`, `uq_access_grants_approval_decision_id`) + idempotent external provider APIs.
- **Zero External I/O Under DB Locks**: `FOR UPDATE` locks are held only for fast local PostgreSQL state transitions (`< 10 ms`), **never** during OPA HTTP calls or external provisioning HTTP calls.
- **Fencing & Lease Ownership**: Each worker claim increments a monotonic `fence_token` (`BIGINT`) and sets `lease_owner` + `lease_expires_at`. Result persistence checks `WHERE id = :outbox_id AND fence_token = :fence_token AND status = 'in_progress'` so a stalled worker whose lease expired cannot overwrite a newer worker's state.

```mermaid
sequenceDiagram
    participant UI as Approver UI
    participant AS as ApprovalService (Tx 1)
    participant DB as PostgreSQL
    participant W as ProvisioningWorker
    participant OPA as OPA
    participant IDP as External Provisioner

    UI->>AS: POST /approvals/{id}/decision (approved)
    AS->>DB: Lock access_requests + approval_requests
    AS->>OPA: access.decide
    AS->>DB: INSERT approval_decisions, UPDATE status='approved'
    AS->>DB: INSERT access_provisioning_outbox (status='pending', payload_ref_only)
    AS->>DB: COMMIT Tx 1
    AS-->>UI: 200 ApprovalDecisionResultResponse (status='approved', grant=null)

    loop Poll / LISTEN-NOTIFY
        W->>DB: Tx A: SELECT ... FOR UPDATE SKIP LOCKED (pending or expired lease)
        W->>DB: UPDATE outbox SET status='in_progress', lease_owner, lease_expires_at, fence_token+=1
        W->>DB: UPDATE access_requests SET status='execution_pending' (if approved)
        W->>DB: COMMIT Tx A (LOCKS RELEASED)
        W->>OPA: access.execute (worker + approver provenance)
        W->>IDP: provision(idempotency_key=outbox.idempotency_key) [NO DB LOCK]
        IDP-->>W: external_grant_id
        W->>DB: Tx B: Check fence_token, INSERT access_grants, UPDATE status='executed', outbox='completed', audit & notify
        W->>DB: COMMIT Tx B
    end
```

### 2.2 Transactional Outbox & Lease Mechanics
- **Atomic Enqueue in Tx 1**: `ApprovalService.decide_approval` inserts `access_provisioning_outbox` **in the same transaction** as `ApprovalDecision` and `AccessRequest.status = "approved"`. An approved request can never exist without an outbox entry (and vice versa).
- **Worker Claiming (`SKIP LOCKED`)**: Workers poll every `1–2s` (optionally accelerated by PostgreSQL `LISTEN/NOTIFY`) and claim up to `batch_size` items where `(status = 'pending' AND next_attempt_at <= now()) OR (status = 'in_progress' AND lease_expires_at <= now())` using `FOR UPDATE SKIP LOCKED`.
- **Lease Expiry & Reclaim**: Default `lease_duration_seconds = 60` (configurable; strictly greater than `provisioner_timeout_seconds`, e.g., `15s`). If a worker crashes, `lease_expires_at` passes and another worker reclaims the row, incrementing `attempt_count` and `fence_token`.
- **Retry Policy & Dead-Letter Handling**:
  - Transient errors (OPA `503`, provisioner timeout/429/5xx, DB serialization error): schedule retry with exponential backoff + jitter: `min(base * 2^attempt + jitter, max_backoff)` (e.g. `5s, 10s, 20s, 40s, 80s`, `max_attempts = 8`), setting outbox `status = 'pending'`, `next_attempt_at`, and `last_error_code`.
  - Permanent errors (parameter hash mismatch, inactive requester, cancelled/revoked request, `attempt_count >= max_attempts`): transition outbox to `status = 'dead_letter'` (`AccessRequest.status = 'execution_failed'`), mark `WorkflowExecution` `failed`, notify requester + assigned approver + IT admins, and write `access_grant.execution_failed` audit event.
- **Audit & Notification Consistency**: `access_grant.created` and user notifications are written atomically inside **Tx B** alongside `AccessGrant` insertion and `outbox.status = 'completed'`.

---

## 3. Security Design

- **Backend as Authorization Authority**: Workers never trust outbox payloads alone. Before external provisioning, Tx A / pre-execution revalidates live `AccessRequest`, `ApprovalRequest`, `ApprovalDecision`, active non-service `requester_user_id`, active `approver` provenance, and canonical `parameter_hash`.
- **OPA `access.execute` Enforcement**:
  - Currently `infrastructure/opa/access.rego:101-109` requires `_is_human_active_actor` (`not input.actor.is_service_account`) and `execution_context.initiated_by == "approval_service"`.
  - **Required Update**: Support a dedicated least-privilege worker identity (`actor_type == "worker"`, `is_service_account == true`, `execution_context.initiated_by == "provisioning_worker"`) **paired** with `approval_provenance` (`approver_is_human == true`, `approver_user_id != requester_user_id`, `approval_status == "approved"`, `parameter_hash_matches == true`), while keeping `actor_type == "agent"` unconditionally denied.
- **Zero Secrets in Outbox Payloads**: `access_provisioning_outbox` stores **only** non-secret relational references (`access_request_id`, `approval_request_id`, `approval_decision_id`, `idempotency_key`, `parameter_hash`). External IdP tokens/credentials are injected only at runtime in the worker's provisioner adapter from environment/secrets config.
- **Revocation & Cancellation**: If an `AccessRequest` or `AccessGrant` is cancelled/revoked while queued, Tx A/Tx B observes the non-executable status, transitions the outbox item to `'cancelled'`, and does not provision; if external provisioning already occurred, a compensating `deprovision(external_grant_id)` / `status = 'revoked'` path is triggered.

---

## 4. Reliability & Failure Scenario Analysis

| Scenario | System Behavior & Recovery |
|---|---|
| **1. Worker crash before execution** | Lease expires (`lease_expires_at <= now()`); another worker reclaims via `SKIP LOCKED`, increments `fence_token`, and executes. |
| **2. Worker crash during external API call** | Lease expires; reclaiming worker calls `provision(idempotency_key)` with the **same** deterministic `idempotency_key`. External provider deduplicates or returns the existing `external_grant_id`; Tx B persists `AccessGrant`. |
| **3. External success, DB update failure** | `external_operation_id` / `external_grant_id` was not persisted; retry re-invokes idempotent `provision(idempotency_key)` (or `lookup_by_idempotency_key`), retrieves the same `external_grant_id`, and commits `AccessGrant` in Tx B. |
| **4. Duplicate delivery / racing workers** | `SKIP LOCKED` prevents simultaneous claims; even if lease expiry causes overlap, `fence_token` check in Tx B rejects the stale worker and `uq_access_grants_access_request_id` prevents duplicate `AccessGrant` rows. |
| **5. Expired lease & competing workers** | Worker 1's `UPDATE ... WHERE fence_token = 1` affects `0` rows because Worker 2 incremented `fence_token = 2`; Worker 1 logs stale-fence warning and aborts Tx B cleanly. |
| **6. OPA unavailable (`503`)** | Worker fails closed before calling external provisioner; releases lock, increments `attempt_count`, sets `next_attempt_at` with backoff, and retries when OPA recovers. |
| **7. External API timeout or 429 rate limit** | HTTP client enforces strict timeout (`15s`); no DB lock is held during wait. Timeout/429 triggers exponential backoff + jitter (respecting `Retry-After` if present) until `max_attempts` → `dead_letter`. |
| **8. Approval expiry or revocation while queued** | **Design rule**: Distinguish `approval_requests.expires_at` (deadline to *decide* while `pending`) from an optional `execution_deadline_at`. Once an approval is legitimately decided before `expires_at`, transient IdP retries should complete unless `execution_deadline_at` passes or the request is explicitly cancelled/revoked. |
| **9. Permanent failure & manual recovery** | Outbox moves to `'dead_letter'`, `AccessRequest.status = 'execution_failed'`, alerts/notifications sent. Admin/operator inspects `last_error_code` and triggers an audited `POST /api/v1/admin/outbox/{id}/requeue` endpoint (resets `attempt_count = 0`, `status = 'pending'`). |

---

## 5. Schema Proposal & State Machine

### 5.1 Proposed Table: `access_provisioning_outbox`
- **Columns**:
  - `id` (`UUID`, PK)
  - `access_request_id` (`UUID`, FK `access_requests.id` `ON DELETE RESTRICT`, `NOT NULL`, `UNIQUE uq_outbox_access_request_id`)
  - `approval_request_id` (`UUID`, FK `approval_requests.id` `ON DELETE RESTRICT`, `NOT NULL`)
  - `approval_decision_id` (`UUID`, FK `approval_decisions.id` `ON DELETE RESTRICT`, `NOT NULL`, `UNIQUE uq_outbox_approval_decision_id`)
  - `idempotency_key` (`Text`, `NOT NULL`, `UNIQUE uq_outbox_idempotency_key`)
  - `parameter_hash` (`Text`, `NOT NULL`, `CHECK char_length(parameter_hash) = 64`)
  - `status` (`Text`, `NOT NULL`, `CHECK status IN ('pending', 'in_progress', 'completed', 'dead_letter', 'cancelled')`)
  - `attempt_count` (`Integer`, `NOT NULL`, `server_default=0`)
  - `max_attempts` (`Integer`, `NOT NULL`, `server_default=8`)
  - `fence_token` (`BigInteger`, `NOT NULL`, `server_default=0`)
  - `lease_owner` (`Text`, nullable)
  - `lease_expires_at` (`DateTime(timezone=True)`, nullable)
  - `next_attempt_at` (`DateTime(timezone=True)`, `NOT NULL`, `server_default=now()`)
  - `external_operation_id` (`Text`, nullable)
  - `last_error_code` (`Text`, nullable), `last_error_message` (`Text`, nullable, truncated/sanitized)
  - `created_at`, `updated_at`, `completed_at` (`DateTime(timezone=True)`)
- **Indexes**:
  - `ix_outbox_claimable` (`status`, `next_attempt_at`) `WHERE status = 'pending'`
  - `ix_outbox_expired_leases` (`lease_expires_at`) `WHERE status = 'in_progress'`
- **Runtime Grants**: `SELECT, INSERT, UPDATE` (no `DELETE`) for `enterpriseos_runtime`.

### 5.2 State Machine

```mermaid
stateDiagram-v2
    [*] --> pending: Tx 1 (approval_decisions='approved')
    pending --> in_progress: Worker claims (SKIP LOCKED, fence_token+=1)
    pending --> cancelled: Request cancelled/revoked
    in_progress --> completed: Tx B (AccessGrant created, fence_token matches)
    in_progress --> pending: Transient error / lease expired (attempt < max)
    in_progress --> dead_letter: Permanent error or attempt >= max
    in_progress --> cancelled: Cancelled/revoked before grant
    dead_letter --> pending: Admin audited requeue
```

---

## 6. Migration, Compatibility & Implementation Plan

- **API & UI Compatibility**:
  - `POST /api/v1/approvals/{approval_id}/decision` continues returning `ApprovalDecisionResultResponse` (`status="approved"`, `access_request_status="approved"` or `"execution_pending"`, `grant=null` while queued).
  - As verified in `frontend/src/components/approvals/ApprovalStatusBadges.tsx:8-19` and `ApprovalDetailPanel.tsx:190-209`, the frontend **already supports** `approved`, `execution_pending`, `executed`, and `execution_failed` without requiring an immediate `grant`. Adding lightweight polling or manual refresh on `execution_pending` is an optional UX enhancement.
- **Backward Compatibility with Mock Grants**: Existing `AccessGrant(is_mock=True)` rows and `OfflineMockAccessProvisioner` remain supported as the default `Provisioner` implementation behind the outbox worker (`Provisioner` Protocol returning `ProvisionResult(external_grant_id, external_operation_id, is_mock)`).
- **Migration & Rollback Safety (`0008_access_provisioning_outbox`)**:
  - Additive table creation only (zero destructive alterations to `access_requests`, `approval_requests`, `approval_decisions`, or `access_grants`).
  - Backfill rule in migration (if any `access_requests` are stuck in `'approved'`/`'execution_pending'`/`'execution_failed'` without an `AccessGrant`): optionally enqueue outbox rows or leave to `reconcile_stuck_executions`.
  - Clean `downgrade()` drops `access_provisioning_outbox` and its indexes.
- **Milestones**:
  1. **M1**: Alembic `0008_access_provisioning_outbox` + `ProvisioningOutbox` SQLAlchemy model + `OutboxRepository` (`SKIP LOCKED` + fence check).
  2. **M2**: Update `OPA` `access.rego` + `OPAClient` for worker+approver provenance; unit-test OPA rules (`opa test`).
  3. **M3**: Update `ApprovalService.decide_approval` to enqueue outbox atomically in Tx 1 (removing synchronous Tx 2 call from the HTTP request path, or keeping optional `inline_execute_for_tests=False` flag during transition).
  4. **M4**: Implement `ProvisioningWorker` (claim → OPA → provisioner outside lock → Tx B grant/audit/notify, backoff, dead-letter) + admin dead-letter requeue API + scheduled `expire_stale_approvals` / `cleanup_expired_checkpoints`.
  5. **M5**: Concurrency & crash-injection test suite (2 competing workers, stale fence token rejection, crash before/during/after external call, OPA 503 retry, dead-letter & requeue).

---

## 7. Acceptance Criteria, Risks & Unresolved Design Decisions

### Acceptance Criteria
- `ApprovalService.decide_approval` commits `ApprovalDecision` and `access_provisioning_outbox` atomically with zero external I/O in Tx 1.
- Zero `FOR UPDATE` database locks are held during OPA or external provisioner calls.
- Two competing workers claiming the same/expired item produce at most one `AccessGrant` and zero duplicate external calls (verified via idempotency key + fence token).
- OPA `access.execute` denies `actor_type="agent"` and unapproved/expired/hash-mismatched requests while permitting the authenticated provisioning worker with valid `ApprovalDecision` provenance.

### Risks & Unresolved Design Decisions
1. **Execution Deadline vs. Approval Expiry**: Decide whether `approval_requests.expires_at` applies only until `decided_at` (recommended) with a separate `execution_deadline_at` (e.g. `decided_at + 24h`) for queued outbox retries.
2. **Worker Topology**: Dedicated worker container (`python -m app.workers.provisioning`) vs. in-process FastAPI background task (dedicated worker process is strongly recommended for production isolation and graceful shutdown).
3. **External IdP Compensation**: For future real IdP connectors that lack native idempotency keys, define whether a pre-flight `lookup_existing_grant()` or compensating `revoke()` is required before dead-lettering.
