# EnterpriseOS — Testing Guide

## 1. Backend Quality & Test Suite
Ensure local Docker infrastructure (`db`, `redis`, `opa`) is running (`docker compose --env-file .env -f infrastructure/docker/docker-compose.yml up -d`).

From `backend/`:
```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe app
.\.venv\Scripts\lint-imports.exe
.\.venv\Scripts\pytest.exe -q
```
*Note: Integration tests that require PostgreSQL create isolated disposable databases (`enterpriseos_test_*` / `enterpriseos_eval_*`) and clean them up automatically.*

## 2. OPA Policy Tests
From the repository root:
```powershell
docker run --rm -v "${PWD}/infrastructure/opa:/policies:ro" openpolicyagent/opa:1.0.0@sha256:c0609fecc0924743f8648dc4a035d2f57ca163dc723ed1d13f3197ba5bd122b3 test /policies -v
```

## 3. Frontend Quality & Test Suite
From `frontend/`:
```powershell
npm run lint
npx tsc --noEmit
npx vitest run --maxWorkers=1 --no-file-parallelism
npm run build
```
*(On Windows, `--maxWorkers=1 --no-file-parallelism` prevents parallel fork-worker startup timeouts.)*

## 4. Docker Compose Validation
```powershell
docker compose --env-file NUL -f infrastructure/docker/docker-compose.prod.yml --profile worker --profile ops --profile tls config --quiet
```

## 5. Offline Research Benchmark Reproduction
From `backend/`:
```powershell
.\.venv\Scripts\python.exe -m evals.runner run --repetitions 3 --seed 42
```
See `docs/RESEARCH_EVALUATION_REPORT_PHASE_6_7_2.md` for full experimental methodology and statistical analysis.
