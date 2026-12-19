# EnterpriseOS Phase 7.1.2.3 — Durable Outbox Worker Claim & Lease Engine Implementation Report

**Date:** 2026-12-19  
**Status:** Complete & Verified

---

## 1. Implemented Components

### 1.1 Configuration Invariants (`backend/app/core/config.py`)
Added provisioning lease, timeout, and retry settings to `Settings`:
- `provisioning_lease_duration_seconds`: default `60`, enforced `>= 60` (`ge=60, le=3600`).
- `provisioning_timeout_seconds`: default `15.0`, enforced `<= 15.0` (`gt=0.0, le=15.0`).
- `provisioning_retry_base_seconds`: default `5.0`, `gt=0.0`.
- `provisioning_retry_max_seconds`: default `300.0`, enforced `>= provisioning_retry_base_seconds`.
- `provisioning_execution_deadline_hours`: default `24`, `ge=1, le=720`.
- Validator enforces `provisioning_lease_duration_seconds >= 3 * provisioning_timeout_seconds`.

### 1.2 Atomic Claim, Lease Renewal & Canonical Locking (`backend/app/repositories/outbox_repository.py`)
- `OutboxRepository` (exported in `backend/app/repositories/__init__.py`):
  - `claim_batch(...)`: Atomically claims `pending`/`retry_wait` rows (`available_at <= now`) or expired `processing` leases (`lease_expires_at <= now`) using PostgreSQL `FOR UPDATE SKIP LOCKED`, sets `status="processing"`, `lease_owner`, `lease_expires_at`, and increments `fencing_token` and `attempt_count`.
  - `renew_lease(...)`: Executes a conditional SQL `UPDATE ... WHERE id = :id AND status = 'processing' AND lease_owner = :worker_id AND fencing_token = :fencing_token RETURNING ...`, returning `None` if the fencing token or owner is stale.
  - `lock_for_finalization(...)`: Acquires `FOR UPDATE` row locks in canonical order: `access_provisioning_outbox` → `access_requests` → `approval_requests`, returning `None` immediately if the fencing token or lease owner is stale.

### 1.3 Lease Engine & Retry/Dead-Letter State Machine (`backend/app/services/outbox_lease_service.py`)
- `OutboxLeaseService`:
  - `claim_available_events(...)`: Claims batch and commits immediately so no DB row locks are held during external I/O, returning immutable `ClaimedOutboxLease` snapshots.
  - `renew_lease(...)`: Conditional lease extension; raises `ConflictError` on stale fencing token.
  - `complete_claimed_event(...)`: Validates `processing -> completed` under canonical lock order and fencing check, clears lease fields, sets `completed_at`, and commits.
  - `schedule_retry_or_dead_letter(...)`: Sanitizes `error_code` (`sanitize_error_code`, max 128 chars, secret-free), transitions to `retry_wait` with exponential backoff + jitter (`compute_retry_backoff_seconds`), or transitions to `dead_letter` (marking `AccessRequest.status = "execution_failed"` and logging `outbox.dead_lettered` audit event) when `attempt_count >= max_attempts` or `now >= execution_deadline_at`.
  - `cancel_event(...)`: Cancels non-terminal outbox items under canonical lock order.
- `validate_outbox_transition(...)`: Enforces valid transitions across `pending`, `retry_wait`, `processing`, `completed`, `dead_letter`, and `cancelled`.

---

## 2. Verification Results

| Check | Command | Result |
|---|---|---|
| Ruff | `.\.venv\Scripts\ruff.exe check .` | **Passed** (0 errors) |
| Mypy | `.\.venv\Scripts\mypy.exe app evals` | **Passed** (`140` source files, 0 issues) |
| Import-linter | `.\.venv\Scripts\lint-imports.exe` | **Passed** (`107` files, 3 contracts kept, 0 broken) |
| Pytest | `.\.venv\Scripts\pytest.exe -q tests/test_outbox_lease_engine.py tests/test_outbox_foundation.py tests/test_worker_authz.py tests/test_approval_service.py` | **11 passed** on isolated disposable `enterpriseos_eval_*` / `enterpriseos_test_5_5_2_*` databases |

Tests verified:
- Lease (`>= 60s`) and timeout (`<= 15s`) config invariants and state-transition validation.
- Concurrent `asyncio.gather` worker claims (`FOR UPDATE SKIP LOCKED`) with disjoint ownership.
- Expired-lease reclaim (`fencing_token` increment `1 -> 2`), stale fencing token rejection across `renew_lease`, `schedule_retry_or_dead_letter`, and `complete_claimed_event`, and active worker completion.
- Exponential backoff + jitter in `retry_wait`, `dead_letter` transition on `max_attempts` and `execution_deadline_at`, `AccessRequest.status = "execution_failed"`, and `outbox.dead_lettered` audit logging.

No migrations were run against `enterpriseos` or `enterpriseos_demo`, and no real external IAM providers were connected.
