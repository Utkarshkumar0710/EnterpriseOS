# EnterpriseOS — Deployment Guide

For full production Compose specifications and operational procedures, see:
- `infrastructure/docker/PRODUCTION_DEPLOYMENT.md`
- `infrastructure/docker/PRODUCTION_OPERATIONS_RUNBOOK.md`

## 1. Production Stack Architecture
`infrastructure/docker/docker-compose.prod.yml` isolates services across two networks:
- `frontend_edge`: `frontend` / `frontend-tls` (`nginx-unprivileged`, UID `101`) ↔ `backend` (FastAPI, UID `10001`).
- `backend_data` (`internal: true`): `backend`, `worker` (`profiles: ["worker"]`), `migrate` (`profiles: ["ops"]`), `db` (`pgvector/pg16`), `redis` (`7.4-alpine`), and `opa` (`1.0.0`).

All base and service images are pinned to verified `@sha256:` digests.

## 2. Secrets & TLS Prerequisites
1. Prepare external secret files under `${ENTERPRISEOS_SECRETS_DIR}` (`postgres_password.txt`, `redis_password.txt`, `jwt_secret_key.txt`, `database_url.txt`, `redis_url.txt`).
2. Prepare CA-signed `tls.crt` and `tls.key` under `${ENTERPRISEOS_CERTS_DIR}` readable by UID `101` (`nginx`).
3. Set non-secret environment variables (`POSTGRES_DB`, `POSTGRES_USER`, `CORS_ALLOWED_ORIGINS` as JSON array, `TRUSTED_PROXY_CIDRS` as JSON array).

## 3. Controlled Rollout Sequence
```bash
# 1. Build images
docker compose -f infrastructure/docker/docker-compose.prod.yml build backend frontend

# 2. Start backing services & run one-off migrations
docker compose -f infrastructure/docker/docker-compose.prod.yml up -d --wait db redis opa
docker compose -f infrastructure/docker/docker-compose.prod.yml --profile ops run --rm migrate

# 3. Start API and HTTPS reverse proxy
docker compose -f infrastructure/docker/docker-compose.prod.yml --profile tls up -d --wait backend frontend-tls
```

## 4. Provisioning Worker & Maintenance
- `PROVISIONING_WORKER_ENABLED` defaults to `"false"`. Keep the worker disabled until a real IAM `Provisioner` adapter (beyond `OfflineMockAccessProvisioner`) is approved and soak-tested.
- Run bounded maintenance via `python -m app.workers.maintenance --once` (protected by PostgreSQL advisory locking).
