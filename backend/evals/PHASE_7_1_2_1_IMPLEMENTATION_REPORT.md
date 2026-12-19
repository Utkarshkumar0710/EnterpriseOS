# EnterpriseOS Phase 7.1.2.1 — Transactional Outbox Database Foundation Implementation Report

**Date:** 2026-12-19  
**Migration ID:** `0008_access_provisioning_outbox` (revises `0007_access_approvals`)  
**Status:** Complete & Verified (Schema + Repository Foundation Only)

---

## 1. Migration & Database Schema (`0008_access_provisioning_outbox.py`)

Created `backend/migrations/versions/0008_access_provisioning_outbox.py` and ORM model `AccessProvisioningOutbox` (`backend/app/models/workflows.py`, exported in `backend/app/models/__init__.py`).

### Table: `access_provisioning_outbox`
- **Primary Key**: `id` (`UUID`, `pk_access_provisioning_outbox`)
- **Foreign Keys** (`ON DELETE RESTRICT`):
  - `access_request_id` → `access_requests.id` (`fk_outbox_access_request_id`, `UNIQUE uq_access_provisioning_outbox_access_request_id`)
  - `approval_decision_id` → `approval_decisions.id` (`fk_outbox_approval_decision_id`, `UNIQUE uq_access_provisioning_outbox_approval_decision_id`)
- **Idempotency & Parameter Binding**:
  - `idempotency_key` (`Text`, `NOT NULL`, `UNIQUE uq_access_provisioning_outbox_idempotency_key`, `CHECK char_length(btrim(idempotency_key)) >= 1`)
  - `parameter_hash` (`Text`, `NOT NULL`, `CHECK char_length(parameter_hash) = 64`)
- **State, Retry & Lease Fields**:
  - `status` (`Text`, `NOT NULL`, default `'pending'`, `CHECK status IN ('pending', 'processing', 'retry_wait', 'completed', 'dead_letter', 'cancelled')`)
  - `attempt_count` (`Integer`, `NOT NULL`, default `0`, `CHECK attempt_count >= 0`)
  - `max_attempts` (`Integer`, `NOT NULL`, default `8`, `CHECK max_attempts >= 1`)
  - `available_at` (`DateTime(timezone=True)`, `NOT NULL`, default `now()`)
  - `lease_owner` (`Text`, nullable, `CHECK lease_owner IS NULL OR char_length(btrim(lease_owner)) >= 1`)
  - `lease_expires_at` (`DateTime(timezone=True)`, nullable)
  - `fencing_token` (`BigInteger`, `NOT NULL`, default `0`, `CHECK fencing_token >= 0`)
  - `execution_deadline_at` (`DateTime(timezone=True)`, `NOT NULL`)
  - `last_error_code` (`Text`, nullable, `CHECK last_error_code IS NULL OR (char_length(btrim(last_error_code)) >= 1 AND char_length(last_error_code) <= 128)`)
  - `created_at`, `updated_at`, `completed_at` (`DateTime(timezone=True)`)
- **Partial Indexes**:
  - `ix_access_provisioning_outbox_claimable` on `(status, available_at)` `WHERE status IN ('pending', 'retry_wait')`
  - `ix_access_provisioning_outbox_processing_lease` on `(lease_expires_at)` `WHERE status = 'processing'`
  - `ix_access_provisioning_outbox_completed_at` on `(completed_at)` `WHERE status IN ('completed', 'cancelled')`
- **Least-Privilege Runtime Grants**:
  - Explicitly runs `REVOKE ALL ON TABLE access_provisioning_outbox FROM PUBLIC, enterpriseos_runtime;` (necessary to override `0002_identity_org`'s default `DELETE` table privilege) followed by `GRANT SELECT, INSERT, UPDATE ON TABLE access_provisioning_outbox TO enterpriseos_runtime;`. DDL remains restricted to `enterpriseos_app`.
- **Rollback Safety**: `downgrade()` drops the three partial indexes and `access_provisioning_outbox` cleanly without modifying `access_requests`, `approval_requests`, `approval_decisions`, or `access_grants` (preserving all existing records and mock grants).

---

## 2. Atomic Enqueue Repository Behavior (`backend/app/repositories/approval_repository.py`)

Added to `ApprovalRepository`:
- `enqueue_outbox_event(outbox)`: stages and flushes an `AccessProvisioningOutbox` row in the caller's active transaction.
- `create_decision_with_outbox(decision=..., outbox=...)`: stages and flushes `ApprovalDecision` and optional `AccessProvisioningOutbox` together in the same database transaction, ensuring atomic commit or atomic rollback on any constraint failure.
- `get_outbox_by_request(access_request_id)` and `get_outbox_by_idempotency_key(idempotency_key)`.

The existing `ApprovalService` / `AccessExecutionService` synchronous execution flow was **not** modified in this milestone.

---

## 3. Verification Results

- **Ruff (`ruff check .`)**: Passed (0 errors).
- **Mypy (`mypy app evals`)**: Passed (138 source files, 0 issues).
- **Import-linter (`lint-imports`)**: Passed (3 contracts kept, 0 broken).
- **Pytest (`pytest -q tests/test_outbox_foundation.py tests/test_approval_service.py`)**: **5 passed** (isolated disposable `enterpriseos_eval_*` / `enterpriseos_test_5_5_2_*` databases):
  - `test_outbox_atomic_enqueue_constraints_and_transitions` verified atomic commit, atomic rollback on outbox `CHECK` failure, unique `idempotency_key`, invalid status `CHECK`, FK restrictions, valid status transitions (`pending` → `processing` → `retry_wait` → `processing` → `completed` / `dead_letter` / `cancelled`), runtime least-privilege permissions (`SELECT`/`INSERT`/`UPDATE` allowed; `DELETE` and `ALTER TABLE` denied with `ProgrammingError`), and `alembic downgrade 0007_access_approvals` + `upgrade head`.
  - All 4 existing `test_approval_service.py` tests passed with migration `0008` active.
- **Database Safety**: Zero `enterpriseos_eval_*` databases lingered; `enterpriseos` (`0002_identity_org`) and `enterpriseos_demo` (`0007_access_approvals`) remain untouched.

---

## 4. Remaining Work (Subsequent Phase 7.1.2.x Milestones)

1. Update `infrastructure/opa/access.rego` and `OPAClient` for `actor_type == "worker"` + `approval_provenance` (`R-1` from Phase 7.1.1).
2. Implement `OutboxRepository` claiming (`FOR UPDATE SKIP LOCKED`), fencing-token verification, backoff scheduling, and `ProvisioningWorker` (`R-2`–`R-6`).
3. Wire `ApprovalService.decide_approval` to enqueue via `create_decision_with_outbox` and remove in-request synchronous provisioning under `FOR UPDATE` locks.
4. Add concurrency, crash-injection, dead-letter, and admin requeue tests.
