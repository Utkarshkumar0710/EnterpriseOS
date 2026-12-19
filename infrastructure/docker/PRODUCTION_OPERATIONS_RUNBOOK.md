# EnterpriseOS — Production Operations Runbook (Phase 7.3.1)

**Scope:** Database backups & recovery, TLS certificate management, structured logging & Prometheus observability, maintenance scheduling, and rate-limit operations.

---

## 1. Automated Database Backup & Recovery

### Creating & Verifying Backups
Use `scripts/db_backup.py`. Pass database credentials only via `PGPASSWORD` or `--password-file` (never via CLI arguments or logs):

```bash
python scripts/db_backup.py \
  --output-dir /var/backups/enterpriseos \
  --db "$POSTGRES_DB" \
  --user "$POSTGRES_USER" \
  --password-file /run/secrets/postgres_password \
  --container enterpriseos-prod-db-1 \
  --retention-days 14 \
  --min-keep 7
```

Each run:
1. Creates a custom-format dump (`enterpriseos_backup_<db>_<UTC_timestamp>.dump`).
2. Verifies archive integrity via `pg_restore --list`.
3. Writes a `.sha256` checksum sidecar.
4. Prunes expired backups older than `--retention-days` while preserving at least `--min-keep` newest archives.

### Restoring Safely
Use `scripts/db_restore.py` to restore into a clean target database. The script refuses `enterpriseos` and `enterpriseos_demo` unless `--allow-protected-db` is explicitly passed:

```bash
python scripts/db_restore.py \
  --dump-file /var/backups/enterpriseos/enterpriseos_backup_enterpriseos_20261219_120000.dump \
  --target-db enterpriseos_restore_verify \
  --user "$POSTGRES_USER" \
  --password-file /run/secrets/postgres_password \
  --container enterpriseos-prod-db-1
```

---

## 2. TLS Termination & Certificate Renewal

- **Configuration:** `infrastructure/docker/nginx-tls.conf` (enabled via `docker compose -f infrastructure/docker/docker-compose.prod.yml --profile tls up -d`).
- **Certificate Mounts:** Mount `${ENTERPRISEOS_CERTS_DIR}` read-only to `/etc/nginx/certs` containing `tls.crt` and `tls.key`.
- **Protocol & Headers:** Enforces TLS 1.2/1.3, HTTP-to-HTTPS `301` redirect on port `8080` (except `/healthz`), HSTS (`max-age=31536000; includeSubDomains`), CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy`.
- **Renewal Procedure:** Rotate `tls.crt` and `tls.key` in the external certificate directory (e.g., via Certbot/ACME or enterprise PKI) and reload Nginx cleanly:
  ```bash
  docker compose -f infrastructure/docker/docker-compose.prod.yml --profile tls exec frontend-tls nginx -s reload
  ```
- **Local Development:** Default `frontend` (`frontend/nginx.conf`) and Vite dev server remain usable over HTTP without public certificates.

---

## 3. Structured Logging & Prometheus Observability

- **JSON Logging (`backend/app/core/logging.py`):** All application and framework logs emit UTC JSON with `request_id` and `correlation_id` (`X-Request-ID` / `X-Correlation-ID` headers) and automatic redaction of secrets, passwords, tokens, Bearer headers, and connection-string credentials.
- **Prometheus Metrics (`GET http://backend:8000/metrics`):** Scraped internally on `backend_data` (not exposed through Nginx `/api/`). Exposes:
  - `enterpriseos_http_requests_total`, `enterpriseos_http_errors_total`, `enterpriseos_http_request_duration_seconds`
  - `enterpriseos_worker_batches_total`, `enterpriseos_worker_outbox_events_total` (`claimed`, `completed`, `retried`, `dead_lettered`, `cancelled`, `stale_fenced`, `lease_expired`)
  - `enterpriseos_maintenance_runs_total`
  - `enterpriseos_rate_limit_decisions_total`

---

## 4. Maintenance & Reconciliation Scheduling

Run bounded maintenance cycles via:
```bash
python -m app.workers.maintenance --once
```
or as a controlled periodic process (`--interval-seconds 300`).

- **Single-Run Locking:** Uses PostgreSQL `pg_try_advisory_lock(hashtext('enterpriseos_maintenance_runner'))` + an in-process `asyncio.Lock` to prevent overlapping runs.
- **Worker Safety:** `reconcile_stuck_executions` is automatically skipped whenever `PROVISIONING_WORKER_ENABLED=true` so maintenance never conflicts with the durable outbox worker.

---

## 5. Rate Limiting & Failure Modes

All mutating/sensitive endpoints enforce Redis-backed atomic sliding-window limits and fail closed with HTTP `503` if Redis is unavailable, or HTTP `429` + `Retry-After` when exceeded:
- Auth login (`/auth/login`) & refresh (`/auth/refresh`)
- Password change (`/auth/change-password`)
- Knowledge Base query (`/knowledge/query`) & upload (`/documents`)
- Assistant messages (`/assistant/messages`)
- Ticket creation & comments (`/tickets`, `/tickets/{id}/comments`)
- Approval decisions (`/approvals/{id}/decision`)
