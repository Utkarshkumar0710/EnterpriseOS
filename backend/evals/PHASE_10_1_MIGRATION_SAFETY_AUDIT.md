# EnterpriseOS — Phase 10.1 Migration Safety Audit & Admin Module Gap Analysis

## 1. Current Database Revision

- **`enterpriseos_demo` (active demo target):** `0007_access_approvals`
  - Existing rows: `access_requests = 12`, `approval_decisions = 4`
  - `access_provisioning_outbox`: `None` (table does not exist)
- **`enterpriseos` (untouched baseline):** `0002_identity_org`
- **Least-privilege runtime role (`enterpriseos_runtime`):** Confirmed unable to read `alembic_version` (`permission denied for table alembic_version`).

---

## 2. Migration `0008_access_provisioning_outbox` Analysis

- **File:** `backend/migrations/versions/0008_access_provisioning_outbox.py`
- **Chain:** `0007_access_approvals` → `0008_access_provisioning_outbox` (head).
- **Schema Changes (`upgrade()`):**
  - Creates new table `access_provisioning_outbox` with UUID PK (`pk_access_provisioning_outbox`), `access_request_id` (`FK -> access_requests.id`, `ON DELETE RESTRICT`, `UNIQUE`), `approval_decision_id` (`FK -> approval_decisions.id`, `ON DELETE RESTRICT`, `UNIQUE`), `idempotency_key` (`UNIQUE`), `parameter_hash` (`char_length = 64`), `status` (`CHECK IN ('pending','processing','retry_wait','completed','dead_letter','cancelled')`, default `'pending'`), `attempt_count` (`>= 0`, default `0`), `max_attempts` (`>= 1`, default `8`), `available_at`, `lease_owner`, `lease_expires_at`, `fencing_token` (`BIGINT >= 0`, default `0`), `execution_deadline_at`, `last_error_code`, `created_at`, `updated_at`, `completed_at`.
  - Creates 3 partial indexes: `ix_access_provisioning_outbox_claimable`, `ix_access_provisioning_outbox_processing_lease`, `ix_access_provisioning_outbox_completed_at`.
  - Revokes `ALL` from `PUBLIC, enterpriseos_runtime` and grants only `SELECT, INSERT, UPDATE` (no `DELETE`, no DDL) to `enterpriseos_runtime`.
- **Compatibility with `enterpriseos_demo`:**
  - **Fully compatible.** `0008` is strictly additive (`CREATE TABLE` + `CREATE INDEX` + `GRANT`) and does not alter existing `access_requests` (`12` rows) or `approval_decisions` (`4` rows) or any existing tables.
  - Note: Existing `access_requests` / `approval_decisions` rows from `0007` are untouched; only *new* `ApprovalService.decide_approval` calls write to `access_provisioning_outbox`.
- **Idempotency:** Alembic tracks applied revisions in `alembic_version`; `op.create_table` is not `IF NOT EXISTS` and relies on Alembic revision gating (standard for Alembic).

---

## 3. Backup Verification

- **Backup Tooling:** `scripts/db_backup.py` (and `scripts/db_restore.py`) exist and were validated in Phase 7.4 controlled staging.
- **Existing Scratch Backups:**
  - `enterpriseos_demo_pre_0005.dump` (`83,909` bytes, `2026-12-18 21:29:24`)
  - `enterpriseos_demo_pre_0007.dump` (`110,252` bytes, `2026-12-18 23:46:46`)
- **Gap:** **No post-`0007` / pre-`0008` backup exists** (and `enterpriseos_demo` has since received Phase 9.2 employee password rotation + Phase 10 E2E data). A **fresh `enterpriseos_demo_pre_0008.dump`** verified with `pg_restore --list` is **mandatory** before executing `0008`.

---

## 4. Rollback Assessment

- **`downgrade()`:** Drops all 3 partial indexes (`ix_access_provisioning_outbox_completed_at`, `ix_access_provisioning_outbox_processing_lease`, `ix_access_provisioning_outbox_claimable`) and drops `access_provisioning_outbox`.
- **Reversibility & Data-Loss Risk:** Cleanly reversible back to `0007_access_approvals`. Dropping `access_provisioning_outbox` discards only outbox queue records created *after* `0008` (if any); all pre-existing `0007` tables (`access_requests`, `approval_decisions`, `access_grants`, `audit_logs`) remain intact. For full point-in-time recovery, restore from `enterpriseos_demo_pre_0008.dump`.

---

## 5. Migration Risks

1. **Pre-existing `0007` `approval_decisions` (`4` rows):** Not backfilled by `0008` (only needed if historical incomplete decisions existed, which is not the case here).
2. **Database Target Safety:** Running `alembic upgrade head` without explicitly verifying `MIGRATION_DATABASE_URL` targets `enterpriseos_demo` could accidentally migrate `enterpriseos` (currently at `0002_identity_org`). Always verify target DB name before running Alembic.
3. **Worker Disabled Default:** `provisioning_worker_enabled` remains `False` by default, so `0008` will not start background provisioning automatically.

---

## 6. Exact Commands for Later Execution (Do Not Execute Without Approval)

### Pre-Migration Checklist
- [ ] Confirm `enterpriseos-db` is healthy (`docker ps`).
- [ ] Confirm `MIGRATION_DATABASE_URL` targets **`enterpriseos_demo`** (and NOT `enterpriseos`).
- [ ] Confirm `provisioning_worker_enabled=False`.

### Backup & Verification Procedure
```powershell
# 1. Create fresh pre-0008 custom-format backup inside container/scratch without exposing credentials
docker exec enterpriseos-db pg_dump -U enterpriseos_app -d enterpriseos_demo -Fc -f /tmp/enterpriseos_demo_pre_0008.dump
docker cp enterpriseos-db:/tmp/enterpriseos_demo_pre_0008.dump "<SCRATCH_DIR>\enterpriseos_demo_pre_0008.dump"
docker exec enterpriseos-db rm -f /tmp/enterpriseos_demo_pre_0008.dump
docker run --rm -v "<SCRATCH_DIR>:/backups:ro" postgres:16 pg_restore --list /backups/enterpriseos_demo_pre_0008.dump
```

### Migration Execution Command (from `backend/`)
```powershell
# With process-scoped MIGRATION_DATABASE_URL targeting enterpriseos_demo:
.\.venv\Scripts\alembic.exe upgrade 0008_access_provisioning_outbox
```

### Post-Migration Validation Queries (read-only)
```sql
SELECT version_num FROM alembic_version; -- expect: 0008_access_provisioning_outbox
SELECT to_regclass('public.access_provisioning_outbox'); -- expect: access_provisioning_outbox
SELECT count(*) FROM access_requests; -- expect: >= 12 (preserved)
SELECT count(*) FROM approval_decisions; -- expect: >= 4 (preserved)
```

### Rollback Command
```powershell
.\.venv\Scripts\alembic.exe downgrade 0007_access_approvals
```
*(Or full restore from `enterpriseos_demo_pre_0008.dump` into `enterpriseos_demo` if needed.)*

---

## 7. Administrator Module Gap Analysis

| Admin Module | Nav Path | Frontend State | Backend API State | Gap & Consolidated Plan |
|---|---|---|---|---|
| **Employees** | `/admin/employees` | `PreviewSubpage` (`Phase 1.3.1 Shell`) | **Implemented:** `GET/POST /api/v1/users`, `GET/PATCH /users/{id}`, `POST /activate`, `/deactivate`, `PUT /roles`, `/departments` | Build `AdminEmployeesPage.tsx` + `usersApi.ts` reusing existing `/api/v1/users*`, `/roles`, `/departments` endpoints (Admin-only). |
| **Departments** | `/admin/departments` | `PreviewSubpage` (`Phase 1.3.1 Shell`) | **Partial:** `GET /api/v1/departments`, `GET /departments/{id}` exist; no `POST/PATCH` CRUD endpoints yet | Add Admin-only `POST/PATCH /api/v1/departments` (if CRUD desired) + `AdminDepartmentsPage.tsx` (or read-only org directory first). |
| **AI Agents** | `/admin/agents` | `PreviewSubpage` (`Phase 1.3.1 Shell`) | **No dedicated router** (registry/allowlists live in `app/tools/registry.py` & `app/agents/prompts.py`) | Add read-only Admin `GET /api/v1/admin/agents` metadata endpoint (agent names, allowed OPA tools, model/provider status) + `AdminAgentsPage.tsx`. |
| **Workflow Monitoring** | `/admin/workflows` | `PreviewSubpage` (`Phase 1.3.1 Shell`) | **Partial:** `GET /api/v1/assistant/workflows/{id}` is owner-scoped only; no Admin list endpoint | Add Admin-only `GET /api/v1/admin/workflows` (paginated `workflow_executions` + `tool_executions` summary, secret-redacted) + `AdminWorkflowsPage.tsx`. |
| **Audit Logs** | `/admin/audit` | `PreviewSubpage` (`Phase 1.3.1 Shell`) | **No HTTP endpoint** (`AuditLog` table & `AuditService` exist in DB/services) | Add Admin-only `GET /api/v1/audit-logs` (paginated, filterable by `category`/`action`/`outcome`, strict secret redaction) + `AdminAuditLogsPage.tsx`. |
| **System Settings** | `/admin/settings` | `PreviewSubpage` (`Phase 1.3.1 Shell`) | **No HTTP endpoint** (`system_settings` table & `Settings` config exist) | Add Admin-only `GET /api/v1/admin/settings` returning sanitized non-secret operational flags (`llm_provider`, `opa_timeout_ms`, `provisioning_worker_enabled`, `access_request_ttl_hours`) + `AdminSettingsPage.tsx`. |

---

## 8. OPA Timeout Recommendation

- **Observed Baseline:** `backend/app/core/config.py` sets `opa_timeout_ms: int = 500` (`0.5s`).
- **Observed Windows Docker Latency:** Live `POST http://127.0.0.1:8181/v1/data/enterpriseos/access/allow` measured **`1643.8 ms`**, causing legitimate requests (`POST /api/v1/access-requests`) to fail closed with HTTP `503` at `500 ms`.
- **Recommendation:**
  - Keep fail-closed semantics unchanged in `OPAClient._post_decision` (`TimeoutException` / `HTTPError` / non-200 / malformed JSON always raise `ServiceUnavailableError` `503`).
  - Raise the default/local configurable `opa_timeout_ms` from `500` to **`2500`** (`2.5s`, bounded `ge=100, le=10000` in `Settings`), or set `OPA_TIMEOUT_MS=2500`–`3000` in local `.env` / compose environment for Windows Docker Desktop while keeping tighter `1000`–`1500` ms values in co-located Linux container networks.

---

## 9. Final Readiness

**`READY WITH CONDITIONS`**

Conditions to proceed with `0008_access_provisioning_outbox` on `enterpriseos_demo`:
1. Owner explicit approval to run the migration on `enterpriseos_demo`.
2. Fresh `enterpriseos_demo_pre_0008.dump` backup created and `pg_restore --list` verified immediately before `alembic upgrade 0008_access_provisioning_outbox`.
3. `MIGRATION_DATABASE_URL` explicitly verified to target `enterpriseos_demo` (keeping `enterpriseos` untouched at `0002_identity_org`).
