# EnterpriseOS Phase 7.2.3.0 — Production Docker & Container Security Audit

**Date:** 2026-12-19  
**Phase:** 7.2.3.0 — Production Docker & Container Security Audit (Strictly Read-Only)  
**Scope:** Containerization, Compose architecture, worker safety, secrets management, and runtime hardening  
**Worker State:** `provisioning_worker_enabled=False` (unchanged)

---

## 1. Executive Summary & Current-State Assessment

EnterpriseOS currently runs only its backing infrastructure (`db`, `redis`, `opa`) in Docker via [docker-compose.yml](file:///c:/Users/utkarsh%20kumar/Desktop/ENTERPRISEOS/infrastructure/docker/docker-compose.yml), while the FastAPI backend, provisioning worker, and React/Vite frontend run directly on the host during local development.

### What Exists Today (Verified)
- **PostgreSQL + pgvector:** `pgvector/pgvector:0.8.0-pg16` with `init-db.sql` enabling `vector`, `citext`, and `pgcrypto` extensions (`infrastructure/docker/docker-compose.yml:7-28`, `infrastructure/docker/init-db.sql:1-6`).
- **Redis:** `redis:7.4-alpine` with AOF persistence (`--appendonly yes`) and `128mb` `allkeys-lru` (`infrastructure/docker/docker-compose.yml:30-54`).
- **OPA:** `openpolicyagent/opa:1.0.0` serving `/policies` mounted read-only from `../opa` (`infrastructure/docker/docker-compose.yml:56-72`).
- **Backend Runtime:** Python `>=3.12,<3.13` (`backend/pyproject.toml:9`), FastAPI + Uvicorn, asyncpg + psycopg3/LangGraph checkpointer, and dedicated worker entrypoint `python -m app.workers.provisioning` (`backend/app/workers/provisioning.py:3,257-270`).
- **Health & Readiness Endpoints:** `GET /api/v1/health/live` and `GET /api/v1/health/ready` (`backend/app/main.py:112-140`), checking shutdown draining, PostgreSQL (`SELECT 1`), Redis (`PING`), and OPA (`/health`).
- **Frontend Build:** React 18 + Vite 6 + TypeScript (`frontend/package.json:1-40`), outputting static assets to `frontend/dist/` and relying on `VITE_API_BASE_URL` defaulting to `/api/v1` (`frontend/src/lib/apiClient.ts:10-11`).
- **Git Exclusions:** `.gitignore` excludes `.env`, `.env.*`, `.local-demo-credentials.txt`, `.venv/`, `node_modules/`, `frontend/dist/`, `var/`, and `logs/` (`.gitignore:1-75`).

### What Is Missing or Unverified
- **No `Dockerfile` or `.dockerignore` files** exist anywhere in the repository (verified via workspace scan).
- **No production Compose file** (`docker-compose.prod.yml`) exists; `docker-compose.yml:2` explicitly notes it is local development only.
- **Unverified in this read-only audit:** Live Docker daemon state, host kernel/AppArmor/seccomp profiles, external TLS certificate provisioning, and production log-shipping targets (not inspected/executed under read-only constraints).

---

## 2. Audit Findings (Critical / High / Medium / Low)

| ID | Severity | Finding | Evidence / Reference | Impact & Remediation |
|---|---|---|---|---|
| **DOCK-01** | **Critical** | **No production Dockerfiles or `.dockerignore` exist** | Workspace scan (`Dockerfile*`, `.dockerignore` absent); `.gitignore:1-6` | Without `.dockerignore`, a build context can accidentally copy `.env`, `.local-demo-credentials.txt`, `.venv/`, `node_modules/`, and `backend/var/` into images, leaking secrets and bloating image size. Create strict `.dockerignore` and multi-stage Dockerfiles. |
| **DOCK-02** | **Critical** | **Redis unauthenticated & backing services exposed on host ports** | `infrastructure/docker/docker-compose.yml:15-16,34-43,66-67`; `.env.example:29` | `redis` runs without `--requirepass` or ACLs; `db`, `redis`, and `opa` bind `127.0.0.1` ports on a single flat bridge network `enterpriseos_net` (`:80-83`). In production, remove all host `ports:` from `db`, `redis`, `opa`, and `worker`, enforce Redis auth (`--requirepass` / ACLs), and isolate networks. |
| **DOCK-03** | **High** | **No container privilege/filesystem hardening** | `infrastructure/docker/docker-compose.yml:7-72` | Services lack `security_opt: ["no-new-privileges:true"]`, `cap_drop: ["ALL"]`, `read_only: true`, non-root `user:` directives (for app/OPA), and `pids_limit`. Compromised containers retain unnecessary capabilities and writable root filesystems. |
| **DOCK-04** | **High** | **`MIGRATION_DATABASE_URL` & `DB_RUNTIME_PASSWORD` exposure risk** | `backend/app/core/config.py:38-42,103-124`; `backend/migrations/env.py:22-24`; `.env.example:24-26` | Alembic requires privileged `enterpriseos_app`, while runtime API and worker must use least-privilege `enterpriseos_runtime`. Passing `.env` wholesale to API/worker containers exposes migration/superuser credentials. Separate runtime vs migration env/secrets and run migrations in an isolated one-off job. |
| **DOCK-05** | **High** | **OPA lacks healthcheck, readiness gating, and TLS/authz hardening** | `infrastructure/docker/docker-compose.yml:56-72` | Unlike `db` and `redis`, `opa` has no `healthcheck` block. Dependent services cannot wait on `service_healthy` for OPA, and unauthenticated HTTP `opa:8181` on a shared flat network increases lateral-movement risk. |
| **DOCK-06** | **Medium** | **Docker default `stop_grace_period` (10s) conflicts with worker 25s drain** | `backend/app/core/config.py:77,154-166`; `backend/app/workers/provisioning.py:114-137` | `ProvisioningWorkerRunner` drains in-flight batches for `provisioning_worker_shutdown_grace_seconds` (default `25.0s`, `< 60.0s` lease). Docker sends `SIGKILL` after `10s` by default, aborting clean drain. Set `stop_grace_period: 35s` on the worker service and `20s` on API. |
| **DOCK-07** | **Medium** | **Missing CPU, PID, and log-rotation limits** | `infrastructure/docker/docker-compose.yml:26,52,70` | Only `mem_limit` is set (`512m`/`256m`). `cpus`, `pids_limit`, and `logging` (`json-file` `max-size` / `max-file`) are unset, risking CPU starvation, fork bombs, and unbounded disk exhaustion from container logs. |
| **DOCK-08** | **Medium** | **Image tags are mutable (not digest-pinned)** | `infrastructure/docker/docker-compose.yml:8,31,57` | `pgvector/pgvector:0.8.0-pg16`, `redis:7.4-alpine`, and `openpolicyagent/opa:1.0.0` use mutable tags without `@sha256:...` digests, weakening supply-chain reproducibility. |
| **DOCK-09** | **Medium** | **`ROOT_ENV_FILE` path assumption & proxy/CORS production config** | `backend/app/core/config.py:11,51-54,176-210`; `backend/app/main.py:91-97` | `config.py:11` resolves `parents[3] / ".env"`, which fails when `app/` is installed in site-packages or `/app/app`. Also `trusted_proxy_cidrs` defaults to `[]` and `cors_allowed_origins` defaults to `localhost:5173`. Production must inject env/secrets directly and configure `TRUSTED_PROXY_CIDRS` / `CORS_ALLOWED_ORIGINS`. |
| **DOCK-10** | **Medium** | **Database connection pool multiplication across API + worker** | `backend/app/core/database.py:22-23`; `backend/app/workflows/checkpointer.py:35-36` | Each Python process creates a SQLAlchemy pool (`pool_size=5, max_overflow=10`, max 15) plus LangGraph `AsyncPostgresSaver` pool (`max_size=5`) in API processes. Scaling Uvicorn workers without bounding `max_connections` in PostgreSQL risks connection exhaustion. |
| **DOCK-11** | **Low** | **No automated backup/restore or writable-volume specification** | `backend/app/core/config.py:84-89`; `infrastructure/docker/docker-compose.yml:17-19` | `knowledge_storage_dir` (`var/knowledge_storage`) requires a persistent volume writable by the non-root API user when rootfs is `read_only: true`. No automated PostgreSQL backup/restore job or WAL strategy is defined in Compose. |

---

## 3. Proposed Production Container Architecture

### 3.1 Backend Multi-Stage Dockerfile (`infrastructure/docker/backend.Dockerfile`)
- **Builder stage (`python:3.12-slim-bookworm` pinned by `@sha256`):**
  - Install minimal build headers only if needed, create a virtual environment `/opt/venv`, and install `backend/` production dependencies (`pip install --no-cache-dir .` — **excluding** `[project.optional-dependencies] dev` such as `pytest`, `ruff`, `mypy`, `import-linter` in `backend/pyproject.toml:31-38`).
  - Note: `psycopg[binary,pool]` (`pyproject.toml:28`) and `asyncpg` provide prebuilt wheels on `linux/amd64` and `linux/arm64`, minimizing build-time compiler needs.
- **Runtime stage (`python:3.12-slim-bookworm` pinned by `@sha256`):**
  - Create dedicated non-root user & group (`uid=10001`, `gid=10001`, `enterpriseos`).
  - Copy `/opt/venv` and application source (`backend/app`, `backend/migrations`, `backend/alembic.ini`) owned by `root:root` with read/execute permissions (`chmod -R a-w /app`).
  - Create `/app/var/knowledge_storage` mount point owned by `10001:10001`.
  - Set `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, `PATH="/opt/venv/bin:$PATH"`.
  - `USER 10001:10001`.
  - **Same image powers both `backend` and `worker`** (and one-off `migrate` profile), overridden by `command`:
    - API: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips=<proxy_subnet>`
    - Worker: `python -m app.workers.provisioning` (refuses to start unless `PROVISIONING_WORKER_ENABLED=true`, per `backend/app/workers/provisioning.py:169-177`).
  - **Read-only filesystem compatibility:** Mount `read_only: true`, `tmpfs: ["/tmp:noexec,nosuid,size=64m"]`, and persistent volume `enterpriseos_knowledge_data:/app/var/knowledge_storage` (on API; worker does not need write access to `knowledge_storage` unless required, so omit or mount `:ro`).

### 3.2 Frontend Multi-Stage Dockerfile (`infrastructure/docker/frontend.Dockerfile`)
- **Builder stage (`node:22-alpine` pinned by `@sha256`):**
  - `npm ci` using `frontend/package-lock.json`, run `npm run build` (`tsc --noEmit && vite build`) with `VITE_API_BASE_URL=/api/v1`.
  - Zero `devDependencies` or source TypeScript files are copied to the runtime stage.
- **Runtime stage (`nginxinc/nginx-unprivileged:1.27-alpine` pinned by `@sha256`):**
  - Runs as non-root UID `101` (`nginx`) by default, listening on unprivileged port `8080` (mapped from TLS-terminating edge or `80`/`443` via reverse proxy).
  - Serves static bundle from `/usr/share/nginx/html` (`:ro`), proxies `/api/` to `http://backend:8000/api/` with `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Real-IP`, and falls back SPA routes to `/index.html`.
  - Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, CSP).
  - Compatible with `read_only: true` using `tmpfs` for `/var/cache/nginx`, `/var/run`, and `/tmp`.

### 3.3 Build Context Exclusion (`.dockerignore`)
Both root/service `.dockerignore` files MUST exclude:
- `.env`, `.env.*`, `!.env.example`, `.local-demo-credentials.txt`, `*.pem`, `*.key`, `*.crt`
- `.git/`, `.github/`, `.vscode/`, `.idea/`
- `**/.venv/`, `**/venv/`, `**/node_modules/`, `**/__pycache__/`, `**/*.pyc`
- `backend/var/`, `backend/tests/`, `backend/evals/`, `frontend/tests/`, `frontend/dist/`
- `**/*.md`, `docs/`, `scripts/`

---

## 4. Production Compose Architecture & Dependency Diagram

### 4.1 Service Dependency Diagram

```mermaid
flowchart LR
    Client["External Client / Browser"] -->|"HTTPS 443 / HTTP 80"| Proxy["frontend (Nginx Unprivileged)"]
    Proxy -->|"/api/* (frontend_edge)"| API["backend (FastAPI :8000)"]
    API -->|"backend_data"| DB["db (pgvector/pg16 :5432)"]
    API -->|"backend_data"| Redis["redis (7.4-alpine :6379)"]
    API -->|"backend_data"| OPA["opa (1.0.0 :8181)"]
    Worker["worker (app.workers.provisioning, profile: worker)"] -->|"backend_data"| DB
    Worker -->|"backend_data"| OPA
    Migrate["migrate (alembic upgrade head, profile: ops)"] -.->|"backend_data (one-off)"| DB
```

### 4.2 Port and Network Plan

| Network | Driver & Flags | Attached Services | Purpose |
|---|---|---|---|
| `frontend_edge` | `bridge` | `frontend`, `backend` | Routes `/api/*` from Nginx to FastAPI; only `frontend` publishes host ports (`80`/`443` or `127.0.0.1:8443` behind host LB). |
| `backend_data` | `bridge`, `internal: true` | `backend`, `worker`, `db`, `redis`, `opa`, `migrate` | Strictly internal; blocks external/internet egress and prevents host port exposure. |

**Port Exposure Rules:**
- `db` (`5432`), `redis` (`6379`), `opa` (`8181`), `backend` (`8000`), and `worker` (none) **publish zero host ports** (`ports:` omitted).
- Only `frontend` exposes `8080` (or `443:8443` if TLS terminates in Nginx/Caddy).

### 4.3 Service Startup, Health Checks & Shutdown Ordering

| Service | Health Check | `depends_on` Condition | `stop_grace_period` | Restart Policy |
|---|---|---|---|---|
| `db` | `pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB` | — | `30s` | `unless-stopped` |
| `redis` | `REDISCLI_AUTH=$$(cat /run/secrets/redis_password) redis-cli ping` | — | `10s` | `unless-stopped` |
| `opa` | `wget -qO- http://127.0.0.1:8181/health` (or OPA binary healthcheck) | — | `10s` | `unless-stopped` |
| `backend` | `python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready')"` | `db: service_healthy`, `redis: service_healthy`, `opa: service_healthy` | `20s` | `unless-stopped` |
| `worker` | Process/DB-ping check (disabled by default via `profiles: ["worker"]` AND `PROVISIONING_WORKER_ENABLED=false`) | `db: service_healthy`, `opa: service_healthy` | `35s` (`> 25s` drain) | `unless-stopped` |
| `frontend` | `wget -qO- http://127.0.0.1:8080/healthz` | `backend: service_healthy` | `10s` | `unless-stopped` |

---

## 5. Worker Safety Controls

1. **Disabled by Default (Defense in Depth):**
   - `Settings.provisioning_worker_enabled` defaults to `False` (`backend/app/core/config.py:74`).
   - `ProvisioningWorkerRunner.run()` refuses startup with `WorkerDisabledError` (exit code `1`) unless `PROVISIONING_WORKER_ENABLED=true` (`backend/app/workers/provisioning.py:169-177,265-266`).
   - Production Compose MUST keep `PROVISIONING_WORKER_ENABLED: "${PROVISIONING_WORKER_ENABLED:-false}"` AND isolate `worker` behind `profiles: ["worker"]` so `docker compose up -d` never starts it accidentally.
2. **Least-Privilege Database Role:**
   - `worker` receives only `DATABASE_URL` using `enterpriseos_runtime` (never `MIGRATION_DATABASE_URL` or `enterpriseos_app`).
3. **Shared OPA & Policy Consistency:**
   - `backend` and `worker` share the exact same `OPA_URL=http://opa:8181`, `OPA_TIMEOUT_MS=500`, and `/policies` bundle.
4. **No Real IAM Connectors & No Duplicate Processes:**
   - `ProvisioningWorkerRunner` uses `OfflineMockAccessProvisioner` (`backend/app/workers/provisioning.py:57`) and enforces an internal `asyncio.Lock` (`_batch_lock` at `:63,91-93`).
   - Compose MUST set `deploy.replicas: 1` (or omit scaling) and never run `worker` inside the API container.

---

## 6. Resource Limits & Runtime Hardening

Recommended baseline per container (tune under load testing):

| Service | `cpus` | `mem_limit` | `pids_limit` | Security Options | Writable Paths (`tmpfs` / Volume) |
|---|---|---|---|---|---|
| `db` | `2.0` | `1024m` | `256` | `no-new-privileges:true`, `cap_drop: [ALL]` (+ minimal Postgres `CHOWN/SETUID/SETGID/DAC_OVERRIDE` if required by entrypoint) | `enterpriseos_pgdata:/var/lib/postgresql/data`, `tmpfs: /tmp,/var/run/postgresql` |
| `redis` | `0.5` | `256m` | `64` | `no-new-privileges:true`, `cap_drop: [ALL]`, `read_only: true` | `enterpriseos_redisdata:/data`, `tmpfs: /tmp` |
| `opa` | `0.5` | `256m` | `64` | `no-new-privileges:true`, `cap_drop: [ALL]`, `read_only: true`, non-root user | `../opa:/policies:ro`, `tmpfs: /tmp` |
| `backend` | `1.5` | `768m` | `128` | `no-new-privileges:true`, `cap_drop: [ALL]`, `read_only: true`, `user: 10001:10001` | `enterpriseos_knowledge_data:/app/var/knowledge_storage`, `tmpfs: /tmp:noexec,nosuid,size=64m` |
| `worker` | `0.5` | `512m` | `64` | `no-new-privileges:true`, `cap_drop: [ALL]`, `read_only: true`, `user: 10001:10001` | `tmpfs: /tmp:noexec,nosuid,size=32m` |
| `frontend` | `0.5` | `128m` | `64` | `no-new-privileges:true`, `cap_drop: [ALL]`, `read_only: true`, `user: 101:101` | `tmpfs: /var/cache/nginx,/var/run,/tmp` |

**Logging:** Configure `logging: driver: json-file` with `options: { max-size: "10m", max-file: "5" }` on every service.

---

## 7. Environment Variables & Secrets Management

### 7.1 Required Variables & Secret Separation

| Variable | Services | Injection Method | Notes |
|---|---|---|---|
| `APP_ENV=production` | `backend`, `worker` | Env | Enables `validate_production_secrets` (`config.py:177`) and disables `/docs` & `/openapi.json` (`main.py:83-86`). |
| `JWT_SECRET_KEY` | `backend` | Secret (`/run/secrets/jwt_secret_key` or KMS/Vault env) | `>= 32` random chars; no `CHANGE_ME`. Worker does not sign/verify JWTs and does not need it. |
| `DATABASE_URL` | `backend`, `worker` | Secret | Uses `enterpriseos_runtime` role over internal network `@db:5432/enterpriseos`. |
| `MIGRATION_DATABASE_URL` | `migrate` (one-off only) | Secret | Uses `enterpriseos_app` role; **never** mounted into `backend` or `worker`. |
| `REDIS_URL` | `backend` | Secret | `redis://:<password>@redis:6379/0` (or `rediss://` if TLS enabled). Worker does not use Redis. |
| `OPA_URL`, `OPA_TIMEOUT_MS` | `backend`, `worker` | Env | `http://opa:8181`, `500`. |
| `CORS_ALLOWED_ORIGINS` | `backend` | Env | Explicit `https://...` origin(s); wildcards rejected (`config.py:137-140`). |
| `TRUSTED_PROXY_CIDRS` | `backend` | Env | CIDR of `frontend_edge` bridge so rate-limit IP extraction trusts only the Nginx proxy (`config.py:51,169-173`). |
| `PROVISIONING_WORKER_ENABLED` | `worker` | Env | Default `false`; set `true` only when deliberately activating the `worker` profile. |
| `LLM_PROVIDER`, `EMBEDDING_PROVIDER` | `backend` | Env | `mock` / `local` offline defaults; keep `LLM_API_KEY` empty unless an external provider is approved. |

### 7.2 Secret Injection Pattern
Because `pydantic-settings` (`backend/app/core/config.py:17-21`) does not currently configure `secrets_dir="/run/secrets"`, either:
1. Inject secrets at container runtime via Docker Compose `secrets:` + a minimal shell-free Python entrypoint wrapper or `secrets_dir="/run/secrets"` in `SettingsConfigDict` (in a future implementation milestone), **or**
2. Use a secret manager / orchestrator (Vault Agent, AWS ECS/Secrets Manager, Docker Swarm/Compose secret env-injection) without ever committing `.env.production` to git or baking secrets into image layers.

---

## 8. Backup, Restore & Connection Pool Sizing

- **PostgreSQL Backups:** Schedule off-container `pg_dump -Fc` (matching the `enterpriseos_demo_pre_0007.dump` pattern) to encrypted off-host storage, and test `pg_restore` into an isolated verification DB before production launch.
- **Connection Pool Budget:** With `pool_size=5, max_overflow=10` (`database.py:22-23`) + `checkpoint_pool_max_size=5` (`config.py:66`), 2 API workers + 1 provisioning worker can open up to `(15 + 5) * 2 + 15 = 55` connections, fitting within PostgreSQL's default `max_connections=100` if Uvicorn worker count stays bounded (`<= 3`). Make pool sizes configurable via `Settings` before scaling horizontally.

---

## 9. Recommended Implementation Milestones

1. **Phase 7.2.3.1 — Dockerfiles & `.dockerignore`:** Add `.dockerignore`, `backend.Dockerfile`, `frontend.Dockerfile`, and `nginx.conf`; verify non-root UID, `read_only` compatibility, and zero secrets/dev tools in image layers.
2. **Phase 7.2.3.2 — Production Compose & Secret Wiring:** Add `infrastructure/docker/docker-compose.prod.yml` with `frontend_edge` + `backend_data` (`internal: true`), Redis auth, OPA healthcheck, resource/log limits, `stop_grace_period: 35s`, and `profiles: ["worker"]` (default `PROVISIONING_WORKER_ENABLED=false`).
3. **Phase 7.2.3.3 — Image Build, Smoke Verification & Backup Runbook:** Build images locally, run `docker compose -f ... config` validation, test `backend` + `frontend` + `migrate` against an isolated test DB, and verify backup/restore procedures before any deployment.

---

## 10. Unresolved Production Requirements & Residual Risks

- **TLS Termination:** `nginx-unprivileged` needs TLS certificates (or an upstream ALB/Traefik/Caddy reverse proxy) before serving real traffic over HTTPS.
- **OPA Bundle Signing & Decision Logging:** Production OPA should enable signed bundles or mTLS/authz tokens if multi-tenant workloads are introduced.
- **Container Image Vulnerability Scanning:** Integrate Trivy/Grype and digest pinning (`@sha256:...`) into CI before production release.
- **Database Pool & `ROOT_ENV_FILE` Configurability:** `backend/app/core/config.py:11` (`ROOT_ENV_FILE`) and `backend/app/core/database.py:22-23` hardcoded pool sizes should be reviewed for containerized deployment cleanly.
