# EnterpriseOS Phase 7.2.3.3 — Docker Image Build & Local Runtime Verification Report

**Date:** 2026-12-19  
**Phase:** 7.2.3.3 — Docker Image Build & Local Runtime Verification  
**Status:** Complete (All smoke-test targets passed; existing dev stack preserved)  
**Worker State:** `PROVISIONING_WORKER_ENABLED=false` (never activated)

---

## 1. Preflight & Isolation Summary

- **Existing Development Stack (Preserved):** `enterpriseos-db`, `enterpriseos-redis`, `enterpriseos-opa`, `enterpriseos_net`, `enterpriseos_pgdata`, and `enterpriseos_redisdata` remained running and untouched throughout testing.
- **Synthetic Smoke-Test Secrets:** Temporary synthetic secret files (`postgres_password.txt`, `redis_password.txt`) were placed outside the repository in the conversation scratch directory and referenced via `ENTERPRISEOS_SECRETS_DIR`. Existing `.env` and `.local-demo-credentials.txt` were never read, modified, or exposed.

---

## 2. Issues Found & Fixed During Verification

1. **Compose Interpolation on Inactive `ops` Profile (`infrastructure/docker/docker-compose.prod.yml`):**
   - `services.migrate.environment` initially used `:?` for `MIGRATION_DATABASE_URL` and `DB_RUNTIME_PASSWORD`, causing Compose to fail interpolation even when `--profile ops` was not active. Changed to `${MIGRATION_DATABASE_URL:-}` and `${DB_RUNTIME_PASSWORD:-}` (`config.py` still enforces non-empty values at runtime when `alembic` runs).
2. **`pydantic-settings` JSON Array Format for `TRUSTED_PROXY_CIDRS` (`infrastructure/docker/docker-compose.prod.yml`, `PRODUCTION_DEPLOYMENT.md`):**
   - `Settings.trusted_proxy_cidrs` (`list[str]`) requires JSON array syntax in environment variables. Updated default to `["172.16.0.0/12"]` and documented JSON array syntax for `CORS_ALLOWED_ORIGINS` and `TRUSTED_PROXY_CIDRS`.
3. **Worker `Settings` Validation in `APP_ENV=production` (`infrastructure/docker/docker-compose.prod.yml`):**
   - `services.worker` initially omitted `JWT_SECRET_KEY`, causing `Settings.validate_production_secrets()` to fail before reaching `ProvisioningWorkerRunner`'s `WorkerDisabledError` check. Added `JWT_SECRET_KEY: ${JWT_SECRET_KEY:?JWT_SECRET_KEY must be set}` to `services.worker.environment`.

---

## 3. Image Build Results & Inspection

| Image | Build Status | Size | Runtime User | Cleanliness Verification |
|---|---|---|---|---|
| `enterpriseos-backend:0.1.0` | Passed | `531MB` | `10001:10001` | `pytest=False`, `ruff=False`, `.env=False`, `evals=False`, `tests=False` |
| `enterpriseos-frontend:0.1.0` | Passed | `74.3MB` | `101:101` | `node_modules` absent, `.env` absent; only `index.html`, `assets/`, `50x.html` present |

---

## 4. Container Startup, Health & Integration Results

Started default-profile services only (`db`, `redis`, `opa`, `backend`, `frontend`); `worker` and `migrate` did **not** start.

- **PostgreSQL + pgvector (`enterpriseos-prod-db-1`):** `healthy`; extensions verified in `enterpriseos_smoke`: `citext 1.6`, `pgcrypto 1.3`, `vector 0.8.0`.
- **Redis (`enterpriseos-prod-redis-1`):** `healthy`; unauthenticated `redis-cli ping` rejected with `NOAUTH Authentication required.`, authenticated `PING` returned `PONG`.
- **OPA (`enterpriseos-prod-opa-1`):** `healthy`; `http://opa:8181/health` returned `200 {}` from inside `backend`.
- **Backend (`enterpriseos-prod-backend-1`):** `healthy`; `GET /api/v1/health/live` returned `200 {"status":"ok","service":"EnterpriseOS"}`; `GET /api/v1/health/ready` returned `200 {"status":"ready","checks":{"database":"ok","redis":"ok","opa":"ok"}}`.
- **Frontend (`enterpriseos-prod-frontend-1`):** `healthy`;
  - `GET http://127.0.0.1:8080/healthz` → `200 ok`
  - `GET http://127.0.0.1:8080/some-spa-route` → `200` with `<div id="root">` (SPA fallback verified)
  - `GET http://127.0.0.1:8080/api/v1/health/live` & `/api/v1/health/ready` → `200` proxied through Nginx to `backend:8000`.

---

## 5. Worker Safety Verification

- `docker compose ... ps -a` confirmed `worker` was not created or started by default.
- Running `docker compose --env-file NUL -f infrastructure/docker/docker-compose.prod.yml --profile worker run --rm --no-deps worker` with `PROVISIONING_WORKER_ENABLED=false` exited with code `1` and logged:
  `Provisioning worker disabled (provisioning_worker_enabled=False); refusing start`.

---

## 6. Network, Security, Shutdown & Persistence Verification

- **Network Isolation:** `enterpriseos_prod_backend_data` verified `Internal=true`. Only `frontend` exposed a host port (`127.0.0.1:8080->8080/tcp`); `db`, `redis`, `opa`, and `backend` had zero host port bindings.
- **Container Hardening (`docker inspect`):**
  - `CapDrop=[ALL]` and `SecurityOpt=[no-new-privileges:true]` verified on all 5 services.
  - `ReadonlyRootfs=true` verified on `redis`, `opa`, `backend`, and `frontend`; `touch` attempts on `/app/should_fail` and `/usr/share/nginx/html/should_fail` failed with `Read-only file system`.
  - Memory and PID limits verified (`db`: 1024MiB/256, `redis`: 256MiB/64, `opa`: 256MiB/64, `backend`: 768MiB/128, `frontend`: 128MiB/64).
- **Graceful Shutdown:** `docker compose ... stop frontend backend` exited cleanly with `exit=0` on both `enterpriseos-prod-frontend-1` and `enterpriseos-prod-backend-1`.
- **Database Persistence:** Inserted a temporary test row into `enterpriseos_smoke`, ran `up -d --force-recreate --no-deps --wait db`, verified the row persisted, and dropped the temporary table.
- **Non-Destructive Cleanup:** Ran `docker compose ... down` (without `-v`); all `enterpriseos-prod-*` containers and networks were removed while `enterpriseos-db`, `enterpriseos-redis`, `enterpriseos-opa`, and all volumes remained intact.

---

## 7. Untested Behavior & Remaining Production Risks

- **Untested in this phase (per strict boundaries):**
  - Active `worker` execution and `worker` `SIGTERM` 35s graceful shutdown (worker remained disabled).
  - `migrate` (`alembic upgrade head`) execution against the production Compose DB.
  - Upstream TLS termination and `hadolint` static linting.
- **Remaining Production Risks:**
  - Base and built images still use mutable tags until `@sha256:...` digest pinning is enforced in CI/CD.
  - `backend` and `worker` still receive `JWT_SECRET_KEY`/`DATABASE_URL`/`REDIS_URL` via environment variables rather than `/run/secrets/*` files until `config.py` adds `secrets_dir` support.
