# EnterpriseOS — Production Deployment & Operations Guide

**Compose File:** `infrastructure/docker/docker-compose.prod.yml`  
**Development Compose (unchanged):** `infrastructure/docker/docker-compose.yml`  

---

## 1. Architecture & Services

| Service | Image / Build | Purpose | Network(s) | Exposed Host Ports |
|---|---|---|---|---|
| `frontend` | `enterpriseos-frontend` (`frontend/Dockerfile`, `nginxinc/nginx-unprivileged:1.27-alpine`) | Serves React/Vite static bundle & proxies `/api/*` to `backend:8000` | `frontend_edge` | `${FRONTEND_BIND_IP:-127.0.0.1}:${FRONTEND_PORT:-8080}:8080` |
| `backend` | `enterpriseos-backend` (`backend/Dockerfile`, `python:3.12-slim-bookworm`) | FastAPI REST API (`uvicorn app.main:app --workers 2`) | `frontend_edge`, `backend_data` | None |
| `worker` | `enterpriseos-backend` (`profiles: ["worker"]`) | Dedicated provisioning worker (`python -m app.workers.provisioning`) | `backend_data` | None |
| `migrate` | `enterpriseos-backend` (`profiles: ["ops"]`) | One-off Alembic migration runner (`alembic upgrade head`) | `backend_data` | None |
| `db` | `pgvector/pgvector:0.8.0-pg16` | PostgreSQL 16 + `vector`, `citext`, `pgcrypto` extensions | `backend_data` | None |
| `redis` | `redis:7.4-alpine` | Authenticated Redis (`--requirepass`, AOF persistence) | `backend_data` | None |
| `opa` | `openpolicyagent/opa:1.0.0` | Open Policy Agent server (`/policies` mounted `:ro`) | `backend_data` | None |

---

## 2. Network Isolation & Security Hardening

- **`frontend_edge` (`bridge`):** Connects only `frontend` and `backend`. Only `frontend` binds a host port (default `127.0.0.1:8080`, intended to sit behind an external TLS-terminating reverse proxy / load balancer).
- **`backend_data` (`bridge`, `internal: true`):** Strictly internal network with no external egress and zero published host ports for `db`, `redis`, `opa`, `backend`, `worker`, or `migrate`.
- **Container Hardening:**
  - Non-root runtime users: `10001:10001` (`backend`, `worker`, `migrate`), `101:101` (`frontend`), `999:999` (`redis`), `65534:65534` (`opa`).
  - `read_only: true` on `redis`, `opa`, `backend`, `worker`, `migrate`, and `frontend`, paired with bounded `tmpfs` mounts (`/tmp`, `/var/cache/nginx`, `/var/run`).
  - `cap_drop: ["ALL"]` and `security_opt: ["no-new-privileges:true"]` on all services (`db` adds only the minimal capabilities required by PostgreSQL's `docker-entrypoint.sh`).
  - JSON log rotation (`max-size: "10m"`, `max-file: "5"`) on all services.

---

## 3. Resource Limits & Graceful Shutdown

| Service | `cpus` | `mem_limit` | `pids_limit` | `stop_grace_period` | Restart |
|---|---|---|---|---|---|
| `db` | `2.0` | `1024m` | `256` | `30s` | `unless-stopped` |
| `redis` | `0.5` | `256m` | `64` | `10s` | `unless-stopped` |
| `opa` | `0.5` | `256m` | `64` | `10s` | `unless-stopped` |
| `backend` | `1.5` | `768m` | `128` | `20s` | `unless-stopped` |
| `worker` | `0.5` | `512m` | `64` | `35s` | `unless-stopped` |
| `migrate` | `0.5` | `256m` | `64` | — | `no` |
| `frontend` | `0.5` | `128m` | `64` | `10s` | `unless-stopped` |

The worker `stop_grace_period: 35s` exceeds `provisioning_worker_shutdown_grace_seconds` (`25.0s` default) so in-flight provisioning batches drain cleanly on `SIGTERM` before Docker sends `SIGKILL`.

---

## 4. Secrets & Required Environment Variables

Never commit real secrets or pass the development `.env` file to production Compose.

### Docker Secret Files (`${ENTERPRISEOS_SECRETS_DIR:-./secrets}`)
- `postgres_password.txt`: Password for `POSTGRES_USER` (consumed by `db` via `POSTGRES_PASSWORD_FILE`).
- `redis_password.txt`: Password for Redis `--requirepass` and healthcheck.
- `jwt_secret_key.txt`: High-entropy JWT signing key (`>= 32` chars, consumed by `backend`/`worker` via `JWT_SECRET_KEY_FILE=/run/secrets/jwt_secret_key`).
- `database_url.txt`: Async SQLAlchemy URL using `enterpriseos_runtime` (consumed by `backend`/`worker`/`migrate` via `DATABASE_URL_FILE=/run/secrets/database_url`).
- `redis_url.txt`: Authenticated Redis URL (`redis://:<password>@redis:6379/0`, consumed by `backend` via `REDIS_URL_FILE=/run/secrets/redis_url`).

### Required Non-Secret Environment Variables
- `POSTGRES_DB`, `POSTGRES_USER`: PostgreSQL database name and admin/migration role (`enterpriseos_app`).
- `CORS_ALLOWED_ORIGINS`: JSON array of explicit `https://...` origin(s), e.g. `["https://app.example.com"]` (wildcards rejected).
- `TRUSTED_PROXY_CIDRS`: JSON array of proxy CIDR(s), e.g. `["172.16.0.0/12"]`.
- `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`: Optional SQLAlchemy pool bounds (defaults `5` / `10`).
- **Migration-only (`ops` profile):** `MIGRATION_DATABASE_URL` (`enterpriseos_app`) and `DB_RUNTIME_PASSWORD` (`enterpriseos_runtime`). Never provide these to `backend` or `worker`.

---

## 5. Worker Safety Controls

1. `PROVISIONING_WORKER_ENABLED` defaults to `"false"` in both `Settings` and `docker-compose.prod.yml`.
2. `worker` is gated behind `profiles: ["worker"]`, so standard `docker compose -f infrastructure/docker/docker-compose.prod.yml up -d` never starts it.
3. `worker` uses only `DATABASE_URL` (`enterpriseos_runtime`) and `OPA_URL=http://opa:8181`, with `deploy.replicas: 1`.
4. To intentionally activate the worker after verifying readiness, set `PROVISIONING_WORKER_ENABLED=true` and run with `--profile worker`.

---

## 6. Controlled Migrations, Backup & Restore

### Controlled Migration Execution
1. Take a pre-migration PostgreSQL backup (see below).
2. Run the one-off migration container using the `ops` profile:
   ```bash
   docker compose -f infrastructure/docker/docker-compose.prod.yml --profile ops run --rm migrate
   ```
3. Verify `alembic current` and inspect `backend` `/api/v1/health/ready` (`200 OK`).

### Backup & Restore (Non-Destructive)
- **Backup PostgreSQL (custom format):**
  ```bash
  docker compose -f infrastructure/docker/docker-compose.prod.yml exec -T db \
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "enterpriseos_backup_$(date +%Y%m%d_%H%M%S).dump"
  ```
- **Verify backup archive before relying on it:**
  ```bash
  pg_restore --list enterpriseos_backup_YYYYMMDD_HHMMSS.dump | head -n 20
  ```
- **Restore into a clean target database:** Create/select the target database and run `pg_restore --no-owner --role="$POSTGRES_USER" -d <target_db> <dump_file>`. Never run `docker compose down -v` in production.

---

## 7. Updating Pinned Image Digests (`PROD-02`)

All production images in `backend/Dockerfile`, `frontend/Dockerfile`, and `infrastructure/docker/docker-compose.prod.yml` are pinned to immutable `@sha256:...` digests. To update an image safely:
1. Pull the target tag and inspect its verified digest:
   ```bash
   docker pull <image>:<tag>
   docker image inspect <image>:<tag> --format '{{index .RepoDigests 0}}'
   ```
2. Update the digest in `docker-compose.prod.yml` / `Dockerfile` and re-run `docker compose -f infrastructure/docker/docker-compose.prod.yml --profile worker --profile ops --profile tls config --quiet`.
3. Rebuild and run smoke checks before promoting.

## 8. Remaining Production Requirements

- Terminate TLS 1.2+ using external CA-signed certificates (`--profile tls`, `nginx-tls.conf`).
- Replace `OfflineMockAccessProvisioner` with a verified real IAM `Provisioner` adapter before activating automated provisioning.
- Configure off-host log shipping and automated encrypted backup retention.
