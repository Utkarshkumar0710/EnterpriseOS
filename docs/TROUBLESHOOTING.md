# EnterpriseOS — Troubleshooting Guide

## 1. `503 Service Unavailable` on Login, Knowledge, Assistant, or Approvals
- **Cause:** Redis or OPA is unreachable or unhealthy. EnterpriseOS fails closed on policy and rate-limit outages.
- **Fix:** Check `docker compose -f infrastructure/docker/docker-compose.yml ps` and inspect `GET /api/v1/health/ready`.

## 2. `429 Too Many Requests` During Local Testing
- **Cause:** Atomic Redis sliding-window rate limits (e.g., 10/min IP login limit) were exceeded.
- **Fix:** Wait for the `Retry-After` interval (in seconds), or in local dev only, flush the dev Redis instance (`docker exec enterpriseos-redis redis-cli FLUSHDB`).

## 3. `SettingsError` Parsing `CORS_ALLOWED_ORIGINS` or `TRUSTED_PROXY_CIDRS`
- **Cause:** `pydantic-settings` requires JSON array syntax for `list[str]` fields.
- **Fix:** Pass `["https://app.example.com"]` instead of a bare URL string.

## 4. Nginx `frontend-tls` Fails with `Permission denied` on `tls.key`
- **Cause:** `nginx-unprivileged` runs as UID `101:101`, which cannot read `0600` root-owned key files.
- **Fix:** Set mounted key ownership/permissions so UID `101` has read access (`0400` owned by `101:101` or `0440` group `101`).

## 5. Vitest Worker Timeout on Windows (`[vitest-pool-runner]: Timeout waiting for worker to respond`)
- **Cause:** Spawning 24 parallel fork workers saturates Windows process startup.
- **Fix:** Run `npx vitest run --maxWorkers=1 --no-file-parallelism` from `frontend/`.

## 6. Provisioning Worker Exits Immediately with Code `1`
- **Cause:** `PROVISIONING_WORKER_ENABLED` is `false` (the safe default).
- **Fix:** Expected behavior unless explicitly enabling the worker in a controlled environment.
