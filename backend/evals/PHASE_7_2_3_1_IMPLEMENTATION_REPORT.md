# EnterpriseOS Phase 7.2.3.1 — Production Dockerfiles & Build Context Hardening Report

**Date:** 2026-12-19  
**Phase:** 7.2.3.1 — Backend & Frontend Production Dockerfiles and `.dockerignore`  
**Status:** Complete (Static validation passed; image builds deferred to Phase 7.2.3.3 per boundaries)  
**Worker State:** `provisioning_worker_enabled=False` (unchanged)

---

## 1. Files Created

- **`backend/.dockerignore`** — Excludes `.env`, `.env.*` (except `.env.example`), `.local-demo-credentials.txt`, keys/certs, `.git/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.import_linter_cache/`, `var/`, `evals/`, `tests/`, `logs/`, local DB dumps, and markdown docs while preserving `pyproject.toml`, `alembic.ini`, `app/`, and `migrations/`.
- **`frontend/.dockerignore`** — Excludes `.env`, `.env.*`, `.local-demo-credentials.txt`, keys/certs, `.git/`, `node_modules/`, `dist/`, `build/`, `.vite/`, `coverage/`, `tests/`, `eslint.config.js`, logs, and markdown docs while preserving `package.json`, `package-lock.json`, `index.html`, `tsconfig.json`, `vite.config.ts`, `tailwind.config.ts`, `postcss.config.js`, `src/`, and `nginx.conf`.
- **`backend/Dockerfile`** — Multi-stage Python 3.12 (`python:3.12-slim-bookworm`) Dockerfile supporting FastAPI (`uvicorn app.main:app --host 0.0.0.0 --port 8000`), dedicated provisioning worker (`python -m app.workers.provisioning`), and one-off Alembic migrations (`alembic upgrade head`).
- **`frontend/nginx.conf`** — Unprivileged Nginx site config listening on port `8080`, serving `/usr/share/nginx/html`, providing `/healthz`, proxying `/api/` to `http://backend:8000`, falling back SPA routes to `/index.html`, and setting security/cache headers.
- **`frontend/Dockerfile`** — Multi-stage Node 22 (`node:22-alpine`) + unprivileged Nginx (`nginxinc/nginx-unprivileged:1.27-alpine`) Dockerfile building the Vite bundle and serving static output as non-root UID `101:101`.

---

## 2. Security & Architectural Decisions

1. **Zero Secret Leakage & Minimal Build Contexts:**
   - Both `.dockerignore` files block `.env`, `.local-demo-credentials.txt`, private keys, and local `var/` / `evals/` / `tests/` artifacts.
   - Neither `Dockerfile` accepts secret `ARG`s or copies `.env` files. Only `VITE_API_BASE_URL=/api/v1` (non-secret public path prefix) is passed at frontend build time.
2. **Production-Only Dependencies:**
   - `backend/Dockerfile` runs `pip install --no-cache-dir .` in Stage 1 (`builder`), excluding `[project.optional-dependencies] dev` (`pytest`, `ruff`, `mypy`, `import-linter`).
   - `frontend/Dockerfile` copies only `/build/dist` from Stage 1 (`builder`) into `nginxinc/nginx-unprivileged:1.27-alpine`, excluding `node_modules/` and `devDependencies` from the final image.
3. **Non-Root Execution & Read-Only Filesystem Compatibility:**
   - `backend/Dockerfile` creates non-root user `enterpriseos` (`10001:10001`), sets `/app/app`, `/app/migrations`, and `/app/alembic.ini` read-only (`chmod -R a-w`), and restricts writable ownership to `/app/var/knowledge_storage` (for `knowledge_storage_dir`).
   - `frontend/Dockerfile` runs explicitly as `USER 101:101` (`nginx`).
   - In the upcoming Phase 7.2.3.2 production Compose configuration, both containers will run with `read_only: true`, `cap_drop: ["ALL"]`, `security_opt: ["no-new-privileges:true"]`, and bounded `tmpfs` mounts (`/tmp`, `/var/cache/nginx`, `/var/run`).
4. **Graceful Signal Handling:**
   - `backend/Dockerfile` uses exec-form `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]` and `STOPSIGNAL SIGTERM` so PID 1 receives `SIGTERM` directly (supporting both Uvicorn draining and `ProvisioningWorkerRunner` 25s graceful drain when overridden to `python -m app.workers.provisioning`).
   - `frontend/Dockerfile` uses exec-form `CMD ["nginx", "-g", "daemon off;"]` and `STOPSIGNAL SIGQUIT`.
5. **Configurable Image Versions & Digest Pinning:**
   - Base images are parameterized via `ARG PYTHON_IMAGE`, `ARG NODE_IMAGE`, and `ARG NGINX_IMAGE` with documented `@sha256:...` digest-pinning instructions for CI/CD production builds.
6. **Port & Network Boundaries:**
   - Neither backend (`EXPOSE 8000`) nor worker exposes public ports; `frontend/nginx.conf` proxies `/api/` internally to `http://backend:8000`.

---

## 3. Validation Results

- **Required `COPY` source verification (PowerShell static check):** **Passed** — all files/directories referenced by `COPY` in `backend/Dockerfile` (`pyproject.toml`, `alembic.ini`, `app`, `migrations`) and `frontend/Dockerfile` (`package.json`, `package-lock.json`, `index.html`, `tsconfig.json`, `vite.config.ts`, `tailwind.config.ts`, `postcss.config.js`, `src`, `nginx.conf`) exist.
- **Secret & exclusion review:** **Passed** — `.env`, `.local-demo-credentials.txt`, `.venv/`, `node_modules/`, `backend/var/`, `backend/evals/`, and test directories are excluded in `.dockerignore` and never referenced in `COPY`/`ARG`/`ENV`.
- **`hadolint` static linter:** **Not verified** (`hadolint_available=False` in the local environment; not installed per no-unnecessary-tools boundary).
- **Container image build (`docker build`):** **Not executed** (prohibited by Phase 7.2.3.1 strict boundaries; deferred to Phase 7.2.3.3).

---

## 4. Remaining Gaps (For Phase 7.2.3.2 & 7.2.3.3)

- **Production Compose (`docker-compose.prod.yml`):** Wire `frontend_edge` + `backend_data` (`internal: true`) networks, `cap_drop: ["ALL"]`, `security_opt: ["no-new-privileges:true"]`, `read_only: true`, `tmpfs`, `stop_grace_period: 35s` for the worker, Redis authentication, OPA healthcheck, and `profiles: ["worker"]` with `PROVISIONING_WORKER_ENABLED=false`.
- **Runtime `ROOT_ENV_FILE` / Secret Injection:** Ensure production runtime injects environment variables or Docker secrets cleanly without relying on `backend/app/core/config.py:11` (`ROOT_ENV_FILE`).
- **Digest Pinning & Runtime Build Verification:** Pin `@sha256:...` digests and run `docker build` + container smoke tests in Phase 7.2.3.3.
