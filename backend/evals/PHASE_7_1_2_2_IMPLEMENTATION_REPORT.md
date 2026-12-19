# EnterpriseOS Phase 7.1.2.2 — Secure Provisioning Worker Identity & OPA Authorization Implementation Report

**Date:** 2026-12-19  
**Status:** Complete & Verified

---

## 1. Implemented Components

### 1.1 Dedicated `provisioning_worker` Identity & Approval Provenance (`backend/app/security/context.py`)
- Added `PROVISIONING_WORKER_USER_ID = uuid.UUID("00000000-0000-7000-8000-000000000000")` and `build_provisioning_worker_actor()`, returning an `ActorContext` with `role_names=frozenset()`, `is_service_account=True`, `must_change_password=False`, and `session_id=None`.
- Added `ApprovalProvenance` frozen dataclass capturing server-verified `approval_decision_id`, `approval_request_id`, `access_request_id`, `approver_user_id`, `approver_is_human`, `approver_is_service_account`, `approver_is_active`, `decision`, `parameter_hash`, and `decided_at`.

### 1.2 Server-Side `OPAClient` Worker Authorization (`backend/app/security/opa_client.py`)
- Extended `evaluate_access` and `authorize_access` with optional `approval_provenance: dict[str, Any] | None = None` while preserving all existing user/service callers.
- Added `OPAClient.authorize_worker_execution(...)`, which fails closed locally (`AuthorizationError`) before any OPA call if:
  - `worker_actor` is not `PROVISIONING_WORKER_USER_ID`, `is_service_account=True`, and `role_names == frozenset()`;
  - `provenance` is missing, non-human, inactive, service-account, non-`"approved"`, or self-approved (`approver_user_id == requester_user_id`);
  - `is_expired`, `is_cancelled`, or `is_revoked` is true; `approval_status != "approved"`; `access_request_status not in ("approved", "execution_pending")`; or `provenance.parameter_hash != expected_parameter_hash`.
- OPA outages, timeouts, non-200 responses, and malformed JSON continue to fail closed with `ServiceUnavailableError` (`503`), and explicit OPA denials raise `AuthorizationError` (`403`).

### 1.3 Forged-Identity Protection (`backend/app/tools/gateway.py`)
- Extended `_FORBIDDEN_IDENTITY_KEYS` with `"actor_type"`, `"approval_provenance"`, `"execution_context"`, and `"initiated_by"` so clients and agents cannot inject worker identity or approval provenance through tool arguments.

### 1.4 OPA Rego Policy (`infrastructure/opa/access.rego`)
- Preserved all existing rules (`access.create`, `access.read`, `access.review`, `access.decide`, and `access.execute` for `approval_service`).
- Added `_is_provisioning_worker` (`actor_type == "worker"`, `is_service_account == true`, `must_change_password == false`, `count(roles) == 0`, `execution_context.initiated_by == "provisioning_worker"`) and `_has_valid_human_approval_provenance` (human, non-service, active approver, `decision == "approved"`, `approver_user_id != requester_user_id`, bound `approval_request_id` and `access_request_id`).
- Permitted `action == "access.execute"` for `_is_provisioning_worker` only when `_has_valid_human_approval_provenance`, `_not_expired`, `approval_status == "approved"`, `access_request_status in {"approved", "execution_pending"}`, `is_cancelled == false`, `is_revoked == false`, and `parameter_hash_matches == true`.
- Preserved explicit denial of `actor_type == "agent"` and all generic `is_service_account == true` actors.

---

## 2. Verification Results

| Check | Command | Result |
|---|---|---|
| OPA Policy Unit Tests | `docker exec enterpriseos-opa opa test /policies -v` | **21/21 PASS** (17 existing + 4 new worker/provenance/state test suites) |
| Ruff | `.\.venv\Scripts\ruff.exe check .` | **Passed** (0 errors) |
| Mypy | `.\.venv\Scripts\mypy.exe app evals` | **Passed** (`138` source files, 0 issues) |
| Import-linter | `.\.venv\Scripts\lint-imports.exe` | **Passed** (`3` contracts kept, 0 broken) |
| Backend Tests | `.\.venv\Scripts\pytest.exe -q tests/test_worker_authz.py tests/test_opa_client.py tests/test_approval_service.py` | **20 passed** (live OPA worker matrix, local fail-closed provenance/state checks, OPA 403/503/timeout/malformed JSON, `ToolGateway` forged worker/provenance rejection, existing `OPAClient` & `ApprovalService` suites) |

No database schemas, migrations, `.env`, or credentials were modified, and no worker loops or external provisioners were implemented in this milestone.
