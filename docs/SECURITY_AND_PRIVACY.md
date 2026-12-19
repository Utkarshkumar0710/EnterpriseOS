# EnterpriseOS — Security & Privacy Guide

## 1. Core Security Invariants
- **Backend Authority:** JWT verification, RBAC, department scoping, OPA decisions, and state transitions occur strictly in backend services.
- **Fail-Closed Dependencies:** OPA outages/malformed responses (`503`), Redis rate-limit outages (`503`), and checkpointer failures fail closed.
- **Least-Privilege Database Roles:** Runtime API and worker use `enterpriseos_runtime` (no DDL, no `UPDATE`/`DELETE` on `audit_logs`, `ticket_events`, or `approval_decisions`); Alembic migrations use `enterpriseos_app`.
- **Agent Isolation:** LangGraph agents have no direct DB/service imports (enforced by `import-linter`). All tool calls pass through `ToolGateway`, which strips/rejects forged identity keys and evaluates `enterpriseos.tools` in OPA.
- **Human-in-the-Loop Approvals:** Requesters, agents, and service accounts cannot approve requests (`enterpriseos.access` Rego + PostgreSQL triggers). Dedicated `provisioning_worker` identity requires verified human approval provenance and matching `parameter_hash`.

## 2. Secret & PII Handling
- **File-Based Production Secrets:** `Settings` loads `JWT_SECRET_KEY`, `DATABASE_URL`, and `REDIS_URL` from `/run/secrets/*` or `*_FILE` in production (`backend/app/core/config.py`).
- **Log Redaction:** `backend/app/core/logging.py` recursively redacts keys containing `password`, `secret`, `token`, `authorization`, `jwt`, `dsn`, `email`, `phone`, `ssn`, and scrubs Bearer tokens and URL passwords from strings.
- **Metrics Sanitization:** `backend/app/core/metrics.py` normalizes UUIDs and numeric IDs to `/{id}` before recording Prometheus labels.
- **Frontend Token Hygiene:** Access and refresh tokens live strictly in memory (`frontend/src/lib/tokenManager.ts`), never in `localStorage`, `sessionStorage`, or URLs.

## 3. Synthetic Data & Privacy
All demonstration accounts (`enterpriseos.local`), benchmark datasets (`backend/evals/datasets/`), and staging seeds use 100% synthetic data. Never store real employee PII or production credentials in the repository.
