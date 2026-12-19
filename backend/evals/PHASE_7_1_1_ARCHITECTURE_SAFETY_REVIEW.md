# EnterpriseOS Phase 7.1.1 — Durable Provisioning Architecture Safety Review

**Date:** 2026-12-19  
**Reviewed Document:** `backend/evals/PHASE_7_1_DURABLE_PROVISIONING_DESIGN.md`  
**Audit Mode:** Strictly Read-Only (no code, migrations, configs, or databases modified)  
**Final Verdict:** **APPROVED WITH CONDITIONS**

---

## Executive Summary

The Phase 7.1 durable provisioning design (atomic `ApprovalDecision` + `access_provisioning_outbox` in Tx 1, `FOR UPDATE SKIP LOCKED` claiming with monotonic `fence_token`, OPA + external provisioning with **zero DB locks held**, and Tx B `AccessGrant` persistence backed by `uq_access_grants_access_request_id` / `uq_access_grants_approval_decision_id`) is **architecturally sound** and eliminates the current `F-02` lock-held-during-I/O hazard in `AccessExecutionService` (`backend/app/services/access_execution_service.py:103-106, 217-222`).

No **BLOCKER**s were found, but **six `REQUIRED BEFORE IMPLEMENTATION` conditions** and **three `ACCEPTABLE WITH MITIGATION` items** must be satisfied before/during implementation—most notably around the exact `infrastructure/opa/access.rego` worker+provenance policy, strict timeout-to-lease ratios, non-idempotent external API safeguards, cancellation-during-execution handling, and aligning `expires_at` vs. `execution_deadline_at`.

---

## 1. OPA Worker Authorization Cross-Check

Cross-checked against `infrastructure/opa/access.rego:1-156` and `backend/app/security/opa_client.py:175-235`.

| Requirement | Current Code Status | Phase 7.1 Design & Required Guard |
|---|---|---|
| **Committed human `ApprovalDecision` required** | `access.rego:101-109` checks `approval_status == "approved"` and `initiated_by == "approval_service"` with `_is_human_active_actor`. | Worker must load `ApprovalDecision` in Tx A, verify `decision == "approved"`, and pass `approval_provenance` (`approval_decision_id`, `approver_user_id`, `approver_is_human`, `decided_at`) to OPA. |
| **Self-approval impossible** | Enforced in `ApprovalService.decide_approval` (`L309-310`), DB trigger `trg_approval_decisions_no_self` (`0007:192-253`), and `access.rego:28-30, 104`. | OPA `access.execute` must assert `input.approval_provenance.approver_user_id != input.resource.requester_user_id` (since `input.actor.user_id` will now be the worker service identity). |
| **Approval, request ID & `parameter_hash` bound** | `access_execution_service.py:170-199` checks `parameter_hash` across all 3 records; `access.rego:107` checks `parameter_hash_matches == true`. | Bind `access_request_id`, `approval_request_id`, `approval_decision_id`, and `parameter_hash_matches == true` in OPA `access.execute` input. |
| **Expired/rejected/revoked/cancelled blocked** | `access.rego:105-106` checks `_not_expired` and `approval_status == "approved"`. | **Gap**: `access.rego` does not check `access_request_status` or `is_cancelled`/`is_revoked`. Must add `input.resource.access_request_status in {"approved", "execution_pending"}` and `input.resource.is_cancelled == false`. |
| **Worker identity narrowly scoped** | `access.rego:111-113` denies all `is_service_account == true`. | **Gap**: Split `is_service_account == true` so `actor_type == "worker"` is permitted **only** for `input.action == "access.execute"` with `execution_context.initiated_by == "provisioning_worker"` and valid `approval_provenance`; all other service accounts remain denied. |
| **Agent identities explicitly denied** | `access.rego:24, 115-117` denies `actor_type == "agent"`. | Preserve explicit denial of `actor_type == "agent"` in `access.rego` and `tools.rego`; `access.execute` remains unreachable from `ToolGateway`. |
| **Clients cannot forge worker/provenance** | `OPAClient.evaluate_access` (`opa_client.py:182`) defaults `actor_type="user"`; routers never expose `actor_type` or `execution_context`. | Keep `actor_type` and `execution_context` strictly server-constructed; add unit test asserting HTTP routers only invoke `OPAClient` with `actor_type="user"`. |
| **OPA outage/malformed fail closed** | `OPAClient._post_decision` raises `ServiceUnavailableError` (`503`) on timeout, transport error, non-200, or invalid JSON. | Worker treats `ServiceUnavailableError` as transient retryable error and **never** calls `provisioner.provision()` without `decision.allow == True`. |

### Proposed Exact OPA `access.execute` Input & Policy Rule
```rego
_is_provisioning_worker if {
	input.actor.actor_type == "worker"
	input.actor.is_service_account == true
	input.execution_context.initiated_by == "provisioning_worker"
}

_has_valid_human_approval_provenance if {
	input.approval_provenance.approver_is_human == true
	input.approval_provenance.approver_is_service_account == false
	input.approval_provenance.approver_user_id != input.resource.requester_user_id
	input.approval_provenance.approval_decision_id != ""
}

allow if {
	input.action == "access.execute"
	_is_provisioning_worker
	_has_valid_human_approval_provenance
	_not_expired
	input.resource.approval_status == "approved"
	input.resource.access_request_status in {"approved", "execution_pending"}
	input.resource.is_cancelled == false
	input.resource.parameter_hash_matches == true
}
```
*(Update `policies_test.rego` so `test_access_service_account_and_agent_denied` continues passing for generic service accounts and agents, and add dedicated tests for `actor_type == "worker"` with valid vs. missing/self-approved provenance.)*

---

## 2. Lease & Fencing-Token Correctness Analysis

- **Concurrent claim by two workers**: `SELECT ... FROM access_provisioning_outbox WHERE ... FOR UPDATE SKIP LOCKED` in PostgreSQL `READ COMMITTED` ensures two concurrent workers cannot claim the same row simultaneously.
- **Monotonic `fence_token`**: Incrementing `fence_token = fence_token + 1` atomically inside Tx A's `UPDATE` guarantees every claim epoch has a strictly larger integer token.
- **Conditional finalization in Tx B**: `UPDATE access_provisioning_outbox SET status = 'completed', ... WHERE id = :id AND fence_token = :claimed_token AND status = 'in_progress' RETURNING id` rejects any stale worker whose lease was reclaimed (`rowcount == 0` → rollback Tx B).
- **Risk — Lease expiry while Worker 1 is still executing**:
  - If `provisioner.provision()` takes longer than `lease_duration_seconds` (`60s`), Worker 2 reclaims the row (`fence_token = 2`) and also calls `provisioner.provision()`. With idempotent external APIs, both receive the same `external_grant_id` and `uq_access_grants_access_request_id` + `fence_token` ensure only Worker 2 commits `AccessGrant`.
  - **Required mitigation**: Enforce a hard timeout invariant `provisioner_timeout_seconds <= 15` and `opa_timeout_ms <= 500` so `max_external_wait (15.5s) << lease_duration_seconds (60s)` (at least 3x safety margin), eliminating routine lease-expiry races without needing complex background lease-renewal timers.
- **Risk — Lock ordering in Tx B**:
  - **Required mitigation**: Tx B must acquire `FOR UPDATE` locks in strict canonical order: `access_provisioning_outbox` → `access_requests` → `approval_requests` (matching `ApprovalService` + `AccessExecutionService` order for the latter two) to prevent deadlocks with concurrent admin cancellation or `expire_stale_approvals`.
- **Worker crash before/after claim commit**:
  - Crash before Tx A commits: row remains `'pending'`, immediately claimable.
  - Crash after Tx A commits (`'in_progress'`): `lease_expires_at` elapses (`<= 60s`), another worker reclaims via `SKIP LOCKED`, increments `fence_token`, and executes.

---

## 3. External Provisioning Recovery Analysis

- **External success followed by DB failure**: `AccessGrant` is not committed. On retry, the worker calls `provision(idempotency_key=outbox.idempotency_key)` (or `lookup_existing_grant`), receives the existing `external_grant_id`, and commits `AccessGrant` in Tx B.
- **Timeout where external success is unknown**: Treated as transient failure with exponential backoff; the next attempt uses the **same** `idempotency_key`.
- **External API without native idempotency support**:
  - Exactly-once external side effects **cannot** be assumed if an external API lacks idempotency keys.
  - **Required mitigation**: Mandate that every `Provisioner` adapter either (1) supplies a deterministic `idempotency_key` to an idempotent external API, or (2) implements a pre-flight `lookup_existing_grant(idempotency_key, user_id, resource_identifier)` check before creating a new external grant.
- **Revocation or cancellation during execution**:
  - If `access_requests.status` becomes `'cancelled'` or `'execution_failed'` while Worker 1 is calling the external API, Tx B checks `access_requests.status` under lock before inserting `AccessGrant`. If cancelled, Tx B must **not** mark `executed`; instead it marks outbox `'cancelled'` and either invokes `provisioner.deprovision(external_grant_id)` or persists `AccessGrant(status='revoked')` + high-severity audit event for operator cleanup.
- **Dead-letter & admin requeue**:
  - After `max_attempts` (8) or permanent error, outbox transitions to `'dead_letter'` and `access_requests.status` to `'execution_failed'`.
  - Admin requeue (`POST /api/v1/admin/outbox/{id}/requeue`) must require active IT Admin auth, OPA authorization, non-self check, `reason`, and audit logging (`outbox.requeued`), resetting `status = 'pending'`, `attempt_count = 0`, `next_attempt_at = now()`.

---

## 4. Transaction & Schema Review

- **Atomic `ApprovalDecision` + Outbox Commit**: Verified feasible and safe in `ApprovalService.decide_approval` Tx 1 (`approval_service.py:379-434`).
- **Zero External I/O Under Locks**: Verified—Tx A and Tx B hold locks only for local PostgreSQL reads/writes.
- **Duplicate-Grant Prevention**: `uq_outbox_access_request_id`, `uq_outbox_approval_decision_id`, `uq_outbox_idempotency_key`, plus existing `uq_access_grants_access_request_id` and `uq_access_grants_approval_decision_id` (`0007_access_approvals.py:293-301`) enforce uniqueness at the DB layer.
- **Zero Secrets in Outbox**: Verified—only UUIDs, `idempotency_key`, and `parameter_hash` are stored.
- **Mock-Grant Compatibility**: Existing `AccessGrant(is_mock=True)` rows and `OfflineMockAccessProvisioner` remain fully compatible.
- **Schema Adjustments Needed**:
  - Extend `ck_access_requests_status_valid` (`0007:22-28`) if `'cancelled'` status is introduced.
  - Add a partial index on `completed_at` (`WHERE status IN ('completed', 'cancelled')`) or a 90-day outbox retention/cleanup policy.

---

## 5. Classified Findings & Recommended Changes

| Severity | ID | Finding & Recommended Design Change | Verification Test |
|---|---|---|---|
| **REQUIRED BEFORE IMPLEMENTATION** | **R-1** | **OPA `access.rego` worker + provenance rule**: Update `access.rego` & `OPAClient` to authorize `actor_type == "worker"` **only** for `access.execute` with `initiated_by == "provisioning_worker"`, `approval_provenance`, `access_request_status in {"approved", "execution_pending"}`, and `is_cancelled == false`, while denying `agent` and generic `is_service_account`. | `opa test /policies -v` covering worker allowed, worker+self-approval denied, worker+agent denied, worker+cancelled denied, and `access.decide` denied for worker. |
| **REQUIRED BEFORE IMPLEMENTATION** | **R-2** | **Strict timeout < lease invariant**: Enforce `provisioner_timeout_seconds <= 15` and `lease_duration_seconds >= 60` in `Settings` validation (`config.py`) so external calls never routinely outlive leases. | Unit test on `Settings` rejecting `lease_duration_seconds < 3 * provisioner_timeout_seconds`. |
| **REQUIRED BEFORE IMPLEMENTATION** | **R-3** | **Canonical Tx B lock order**: Lock `access_provisioning_outbox` → `access_requests` → `approval_requests` in Tx B to prevent deadlocks with `ApprovalService` / `expire_stale_approvals`. | Concurrent integration test running worker Tx B alongside `expire_stale_approvals` / cancellation without deadlocks. |
| **REQUIRED BEFORE IMPLEMENTATION** | **R-4** | **Non-idempotent external API contract**: Require `Provisioner` Protocol to support `idempotency_key` and `lookup_existing_grant(...)` (or `deprovision(...)` on cancellation-during-flight). | Crash-injection test simulating external success + DB failure before commit, verifying zero duplicate external grants on retry. |
| **REQUIRED BEFORE IMPLEMENTATION** | **R-5** | **Cancellation-during-execution handling**: In Tx B, if `access_requests.status` is cancelled/revoked after external `provision()` succeeded, do not mark `executed`; trigger `deprovision()` or mark `AccessGrant(status='revoked')` + audit alert. | Integration test cancelling request while mock provisioner is paused mid-flight. |
| **REQUIRED BEFORE IMPLEMENTATION** | **R-6** | **Align `expires_at` vs. `execution_deadline_at`**: Clarify in `0008` and `AccessExecutionService` that `approval_requests.expires_at` governs pending decision expiry, while `execution_deadline_at` (e.g. `decided_at + 24h`) governs queued outbox execution retries. | Integration test queuing an approved request 1s before `approval_requests.expires_at` and verifying retry succeeds after `expires_at` within `execution_deadline_at`. |
| **ACCEPTABLE WITH MITIGATION** | **M-1** | **`ck_access_requests_status_valid` for `'cancelled'`**: Extend CHECK constraint in `0008` if request cancellation is exposed in Phase 7.2. | Migration upgrade/downgrade test on disposable DB. |
| **ACCEPTABLE WITH MITIGATION** | **M-2** | **Outbox retention & indexing**: Add partial index on `completed_at` and schedule periodic cleanup of completed outbox rows >90 days old. | Query plan / index check + cleanup unit test. |
| **ACCEPTABLE WITH MITIGATION** | **M-3** | **Dedicated worker process**: Run `ProvisioningWorker` as a separate container/process (`python -m app.workers.provisioning`) rather than inside the FastAPI web process for clean lifecycle & scaling. | Docker compose worker smoke test + graceful SIGTERM shutdown test. |

---

## Final Decision

**APPROVED WITH CONDITIONS**

Phase 7.1's transactional outbox + lease + fencing-token architecture is approved to proceed to implementation **once conditions R-1 through R-6 are incorporated into the M1–M5 implementation plan**.
