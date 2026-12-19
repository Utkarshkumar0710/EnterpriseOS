# EnterpriseOS Phase 7.2.1 — Dedicated Provisioning Worker Process Implementation Report

**Date:** 2026-12-19  
**Status:** Complete & Verified (`provisioning_worker_enabled=False` by default)

---

## 1. Worker Entrypoint & Lifecycle (`backend/app/workers/provisioning.py`)

Implemented `ProvisioningWorkerRunner` and CLI `main()` runnable via `python -m app.workers.provisioning`:
- **Disabled-by-Default Guard**: Refuses startup with `WorkerDisabledError` (exit code `1` from `main()`) whenever `Settings.provisioning_worker_enabled` is `False`; never silently overrides configuration.
- **Startup Verification**: Verifies PostgreSQL connectivity (`SELECT 1`) before entering the polling loop.
- **Non-Overlapping Single-Process Polling**: Guarded by `asyncio.Lock` (`_batch_lock`) and sequential `await` per cycle, delegating directly to `ProvisioningWorkerService.run_once(worker_id=..., batch_size=...)` with `OfflineMockAccessProvisioner`.
- **Graceful Shutdown (`SIGTERM` / `SIGINT`)**:
  - Signal handlers (POSIX `loop.add_signal_handler` with Windows `signal.signal` fallback) call `request_shutdown(...)`, setting `_shutdown_event`.
  - Immediately stops claiming new batches and wakes any polling/backoff sleep.
  - Waits up to `provisioning_worker_shutdown_grace_seconds` (`25.0s`) for any in-flight batch to finish cleanly.
  - If the grace window expires, cancels the local task without forcing unsafe finalization or releasing another worker's lease—allowing PostgreSQL lease expiry (`60s`) + `fencing_token` to recover safely.
- **Transient Error Backoff**: Catches transient DB/OPA/worker exceptions per cycle and backs off exponentially (`provisioning_worker_error_backoff_seconds * 2^(n-1)`, capped at `60.0s`) without crashing or tight-looping.
- **Resource Disposal**: `finally:` always invokes `await dispose_engine()` (or custom `dispose_fn`) on both normal shutdown and startup/disabled failures.

---

## 2. Configuration (`backend/app/core/config.py`)

Added worker settings with strict invariants:
- `provisioning_worker_enabled: bool = False`
- `provisioning_worker_poll_interval_seconds: float = Field(default=2.0, ge=0.5, le=60.0)`
- `provisioning_worker_batch_size: int = Field(default=10, ge=1, le=50)`
- `provisioning_worker_shutdown_grace_seconds: float = Field(default=25.0, ge=15.0, le=55.0)`
- `provisioning_worker_error_backoff_seconds: float = Field(default=5.0, ge=0.5, le=60.0)`
- Enforced `provisioning_worker_shutdown_grace_seconds >= provisioning_timeout_seconds` and `< provisioning_lease_duration_seconds`.

---

## 3. Verification Results

| Check | Command | Result |
|---|---|---|
| Ruff | `.\.venv\Scripts\ruff.exe check .` | **Passed** (0 errors) |
| Mypy | `.\.venv\Scripts\mypy.exe app evals` | **Passed** (`144` source files, 0 issues) |
| Import-linter | `.\.venv\Scripts\lint-imports.exe` | **Passed** (`111` files, 3 contracts kept, 0 broken) |
| Targeted Worker Tests | `.\.venv\Scripts\pytest.exe -q tests/test_worker_entrypoint.py tests/test_provisioning_worker.py` | **10 passed** |
| Full Backend Test Suite | `.\.venv\Scripts\pytest.exe -q` | **178 passed**, 0 failed, 0 skipped (2 LangGraph deprecation warnings) |

- **Database safety**: Zero `enterpriseos_eval_*` databases lingered; `enterpriseos` and `enterpriseos_demo` remain untouched.

---

## 4. Limitations (Deferred to Subsequent Milestones)

- Worker health/metrics HTTP endpoints (`/health/live`, `/health/ready`, `/metrics`), `ApprovalService` `enqueue_only = settings.provisioning_worker_enabled` API wiring, and API `/health/ready` + `dispose_engine()` belong to Phase 7.2.2.
- Production Dockerfiles and `docker-compose.prod.yml` belong to Phase 7.2.3.
- `OfflineMockAccessProvisioner` remains the only adapter (`is_mock=True`, process-local memory); real IAM connectors belong to a future phase.
