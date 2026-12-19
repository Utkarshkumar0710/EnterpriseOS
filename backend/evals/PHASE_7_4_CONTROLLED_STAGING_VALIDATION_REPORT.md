# EnterpriseOS Phase 7.4 — Controlled Staging Validation Report

**Date:** 2026-12-19  
**Phase:** 7.4 — Controlled Staging Validation  
**Status / Verdict:** **`PASS WITH CONDITIONS`**  
**Worker State:** `PROVISIONING_WORKER_ENABLED=false` (never activated; startup refusal verified)

---

## 1. Executive Verdict

**Verdict: `PASS WITH CONDITIONS`**

The isolated production Docker Compose stack (`infrastructure/docker/docker-compose.prod.yml`) passed full controlled staging validation: `/run/secrets` secret-file loading, Alembic migrations `0001`–`0008`, HTTPS + HTTP-to-HTTPS redirect + security headers via `frontend-tls`, end-to-end functional smoke tests (auth, RBAC, tickets, RAG, assistant routing, HITL approval + mock provisioning, audit logs), Prometheus `/metrics`, graceful shutdown, and staging backup/restore all succeeded without affecting any development containers, volumes, or databases.

**Conditions before public production launch:**
1. Replace the self-signed staging test certificate with a publicly trusted CA-signed TLS certificate (and ensure key permissions are readable by non-root UID `101` / `nginx`).
2. Complete an active-worker soak test and real IAM `Provisioner` integration before enabling `PROVISIONING_WORKER_ENABLED=true`.

---

## 2. Staging Environment Architecture

- **Project Isolation:** Deployed under `-p enterpriseos-staging` with dedicated volumes (`enterpriseos_staging_pgdata`, `enterpriseos_staging_redisdata`, `enterpriseos_staging_knowledge_data`) and networks (`enterpriseos_staging_frontend_edge`, `enterpriseos_staging_backend_data` with `internal: true`).
- **Secrets & Certs:** Disposable staging-only secrets mounted via `/run/secrets` (`postgres_password`, `redis_password`, `jwt_secret_key`, `database_url`, `redis_url`) and a 1-day **self-signed test certificate** (`CN=localhost`, SAN `DNS:localhost,IP:127.0.0.1`) mounted read-only into `frontend-tls`.
- **Development Stack Preservation:** Existing `enterpriseos-db`, `enterpriseos-redis`, `enterpriseos-opa`, `enterpriseos_pgdata`, and `enterpriseos_redisdata` remained untouched and healthy throughout.

---

## 3. Migration & TLS Validation Results

### 3.1 Production Migration Container (`--profile ops`)
- **Failure Handling:** Running `migrate` with an invalid `MIGRATION_DATABASE_URL` password failed cleanly with `OperationalError: password authentication failed for user "enterpriseos_app"` (`exit=1`) without creating partial schema state.
- **Full Migration (`0001`–`0008`):** `alembic upgrade head` completed cleanly (`exit=0`) from `0001_extensions` through `0008_access_provisioning_outbox`.
- **Final Schema Verification:** `alembic_version = 0008_access_provisioning_outbox`, `33` public tables, extensions `citext 1.6`, `pgcrypto 1.3`, `vector 0.8.0`.
- **Fix Applied During Validation:** Added `JWT_SECRET_KEY_FILE: /run/secrets/jwt_secret_key` + `secrets: [jwt_secret_key]` to `services.migrate` in `infrastructure/docker/docker-compose.prod.yml` so `Settings.validate_production_secrets()` passes when `migrations/env.py` invokes `get_settings()` under `APP_ENV=production`.

### 3.2 HTTPS & TLS Validation (`--profile tls`)
- **Certificate Type:** **Self-signed test certificate only** (NOT a publicly trusted CA-signed certificate; TLS verification was explicitly disabled in the Python test client).
- **Non-Root Key Permission Finding:** `nginx-unprivileged` (UID `101`) initially failed with `Permission denied` on `tls.key` when owned by root with `0600`; updating permissions so UID `101` can read the mounted key resolved startup cleanly.
- **HTTP-to-HTTPS Redirect:** `GET http://127.0.0.1:18080/login` → `301` → `https://127.0.0.1/login`.
- **HTTPS Frontend & Security Headers (`GET https://127.0.0.1:18443/`):** `200 OK` with `<div id="root">` and all 6 headers present:
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains`
  - `Content-Security-Policy: default-src 'self'; ...`
  - `X-Frame-Options: DENY`
  - `X-Content-Type-Options: nosniff`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(), microphone=(), geolocation=()`

---

## 4. Functional Smoke-Test Results (Over HTTPS)

Executed using 3 synthetic staging accounts (`employee.staging@example.invalid`, `manager.staging@example.invalid`, `admin.staging@example.invalid`):

1. **Health Endpoints & Correlation ID:** `GET /api/v1/health/live` (`200`, echoed `X-Request-ID: staging-trace-001`) and `GET /api/v1/health/ready` (`200`, `{"status":"ready","checks":{"database":"ok","redis":"ok","opa":"ok"}}`).
2. **Authentication & RBAC:** All 3 synthetic logins succeeded (`200`); Employee `GET /api/v1/approvals` rejected with `403`. Rate limiter also verified live (`429 Too many requests` after exceeding IP login threshold).
3. **IT Ticket Workflow:** Employee `POST /api/v1/tickets` (`201`, ID `01a28f02-71d9-798f-9577-0270c9153848`) and comment (`201`).
4. **Knowledge/RAG Query:** `POST /api/v1/knowledge/query` (`200`).
5. **Assistant Multi-Agent Routing:** `POST /api/v1/assistant/messages` (`200`, `selected_agent=access_request_agent`).
6. **Access Request → Manager Approval → Mock Grant:** `POST /api/v1/access-requests` (`201`) → Manager `POST /api/v1/approvals/{id}/decision` (`200`, `grant.is_mock=True`).
7. **Audit Logging:** `audit_logs` in `enterpriseos_staging` recorded `61` entries.

---

## 5. Security & Reliability Verification

- **Container Hardening (`docker inspect`):**
  - `CapDrop=[ALL]` and `SecurityOpt=[no-new-privileges:true]` on all 5 running services.
  - `ReadonlyRootfs=true` on `redis` (`999:999`), `opa` (`65534:65534`), `backend` (`10001:10001`), and `frontend-tls` (`101:101`).
  - Zero host ports exposed on `db`, `redis`, `opa`, or `backend`; only `frontend-tls` bound `127.0.0.1:18080` and `127.0.0.1:18443`.
- **Log Secret Scan:** `secret_leaked_in_logs=False` across `enterpriseos-staging-backend-1` logs.
- **Metrics Endpoint:** Internal `GET http://127.0.0.1:8000/metrics` returned Prometheus counters (`enterpriseos_http_requests_total`, `enterpriseos_rate_limit_decisions_total`) with sanitized route templates (`/approvals/{approval_id}/decision`).
- **Worker Refusal:** `--profile worker run --rm --no-deps worker` exited with code `1` (`Provisioning worker disabled (provisioning_worker_enabled=False); refusing start`).
- **Graceful Shutdown:** `stop frontend-tls backend` exited cleanly with `exit=0` on both containers.
- **Backup & Restore:** `scripts/db_backup.py` created a verified dump (`135864` bytes, `sha256:7f08da26b68f620d9e70b88156f881bf06a69ac1328fbbb868e013948b290304`, `verified=True`), and `scripts/db_restore.py` restored it into disposable `enterpriseos_staging_restore_check` (`restored_audit_count=61`, `restored_users=3`).
- **Staging Cleanup:** Removed all `enterpriseos-staging` containers, networks, staging-only volumes, and scratch files; development stack (`enterpriseos-db`, `enterpriseos-redis`, `enterpriseos-opa`, `enterpriseos_pgdata`, `enterpriseos_redisdata`) verified intact.

---

## 6. Remaining Blockers & Next Milestone Recommendation

1. **Public CA-Signed TLS Certificate:** Mount a valid CA-signed `tls.crt`/`tls.key` readable by UID `101` before any public deployment.
2. **Active Worker & Real IAM Adapter:** `OfflineMockAccessProvisioner` remains active for mock-only validation; keep `PROVISIONING_WORKER_ENABLED=false` until a real IAM `Provisioner` and active-worker soak test are completed.
3. **Recommended Next Milestone:** Target environment provisioning (CA-signed TLS + KMS/Vault secret injection) and optional real IAM `Provisioner` adapter design/implementation.
