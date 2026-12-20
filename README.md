# EnterpriseOS

**EnterpriseOS** is a **Secure Multi-Agent AI Orchestration and Enterprise Workflow Automation Platform** built as a modular monolith with FastAPI, PostgreSQL (`pgvector`), Redis, Open Policy Agent (OPA), LangGraph, and React + TypeScript.

> **Core Principle:** *AI agents propose; trusted backend services and human approvers validate and execute.*

---

## Problem Statement & Proposed Solution

Enterprise employees navigate disconnected systems for IT support tickets, internal policy lookups, and software access requests. Naive LLM chatbots cannot safely automate these workflows because unguarded tool execution risks prompt injection, privilege escalation, and unauthorized data access.

EnterpriseOS unifies these workflows behind a **fail-closed security boundary**:
1. **Authentication & RBAC:** Argon2id password hashing, HS256 JWT access/refresh rotation with session revocation, and Redis atomic sliding-window rate limiting.
2. **Permission-Filtered Hybrid RAG:** SQL-level document/department/role/user filtering executes *before* `pgvector` cosine similarity and `tsvector` GIN full-text Reciprocal Rank Fusion (RRF).
3. **Governed Multi-Agent Orchestration:** LangGraph `StateGraph` agents (`knowledge_agent`, `it_support_agent`, `access_request_agent`) interact exclusively through `ToolGateway`, which strips forged identity fields and enforces OPA Rego policies (`enterpriseos.tools`).
4. **Human-in-the-Loop (HITL) Approvals & Durable Outbox:** Agents can only create *pending* access requests. Managers/non-self Admins decide approvals via OPA (`enterpriseos.access`) and PostgreSQL triggers, backed by a `FOR UPDATE SKIP LOCKED` transactional outbox (`OfflineMockAccessProvisioner`, `is_mock=True`; continuous worker disabled by default).

---

## Main Features & Technology Stack

| Layer | Technologies | Key Capabilities |
|---|---|---|
| **Frontend** | React 18, TypeScript, Vite 6, Tailwind CSS | Role-based dashboards (Employee, Manager, Admin), Service Desk, Knowledge Base, AI Assistant, HITL Approvals, Research Analytics, Dark/Light themes |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2 (async), Alembic | Modular monolith (`api` → `services` → `repositories`), `structlog` JSON redaction, Prometheus `/metrics`, `import-linter` boundaries |
| **AI & RAG** | LangGraph (`AsyncPostgresSaver`), `pgvector`, `pypdf` | Persistent workflow checkpoints, `ToolGateway`, Hybrid RAG (RRF), deterministic offline `MockLLMProvider` & `DeterministicOfflineEmbedder` |
| **Security & Policy** | Open Policy Agent 1.0, Redis 7.4, Argon2id, PyJWT | Fail-closed `403`/`503` OPA & Redis rate limits, `/run/secrets` secret-file loading, append-only `audit_logs` & `approval_decisions` |
| **Infrastructure** | Docker Compose, `nginx-unprivileged`, `pg_dump`/`pg_restore` | Non-root `read_only` containers, `@sha256` pinned digests, `internal: true` backend network, `nginx-tls.conf` HTTPS + security headers |

---

## Architecture & Multi-Agent Diagrams

### System Architecture
```mermaid
flowchart LR
    Users["Employee / Manager / Admin"] -->|"HTTPS (TLS / Nginx)"| FE["React + Vite Frontend"]
    FE -->|"/api/v1/*"| API["FastAPI Modular Monolith"]
    API --> DB[("PostgreSQL 16 + pgvector")]
    API --> REDIS[("Redis 7.4 (Auth + Rate Limits)")]
    API --> OPA["Open Policy Agent 1.0"]
    API -->|"LangGraph + ToolGateway"| AGENTS["Knowledge / IT Support / Access Request Agents"]
    WORKER["Provisioning Worker (Disabled by Default)"] -->|"Outbox Lease + OPA"| DB
    WORKER --> OPA
```

### Multi-Agent & ToolGateway Flow
```mermaid
flowchart TD
    REQ["POST /api/v1/assistant/messages"] --> AUTH["JWT + ActorContext + Rate Limit"]
    AUTH --> WF["WorkflowService (AsyncPostgresSaver)"]
    WF --> KA["knowledge_agent"]
    WF --> IT["it_support_agent"]
    WF --> AR["access_request_agent"]
    KA & IT & AR --> GW["ToolGateway (Identity Guard + OPA enterpriseos.tools)"]
    GW --> SVC["Trusted Domain Services + Append-Only AuditLog"]
```

Additional editable diagrams (RAG retrieval, HITL approval lifecycle, and trust boundaries) are in [`docs/ARCHITECTURE_DIAGRAMS.md`](docs/ARCHITECTURE_DIAGRAMS.md).

---

## Screenshots (Captured from Live Local Demo)

> *All screenshots below were captured from the running application using synthetic `enterpriseos.local` accounts and mock/offline AI providers. All Administrator governance, monitoring, audit, and system settings modules are implemented and verified.*

| Login & Role Separation | Employee Command Center |
|---|---|
| ![Login Screen](docs/assets/screenshots/01-login-screen.png) | ![Employee Dashboard](docs/assets/screenshots/02-employee-dashboard.png) |

| IT Service Desk | Knowledge Base & Hybrid RAG |
|---|---|
| ![IT Service Desk](docs/assets/screenshots/03-it-service-desk.png) | ![Knowledge Base](docs/assets/screenshots/04-knowledge-base-rag.png) |

| AI Assistant & Routing | Access Requests |
|---|---|
| ![AI Assistant](docs/assets/screenshots/05-ai-assistant.png) | ![Access Requests](docs/assets/screenshots/06-access-requests.png) |

| Manager Approvals | Admin Research Analytics |
|---|---|
| ![Manager Approvals](docs/assets/screenshots/08-manager-approvals.png) | ![Research Analytics](docs/assets/screenshots/10-admin-research-analytics.png) |

| Admin Access Management | Admin Agent Monitoring |
|---|---|
| ![Admin Access Management](docs/assets/screenshots/11-admin-access-management.png) | ![Admin Agent Monitoring](docs/assets/screenshots/12-admin-agent-monitoring.png) |

| Admin Workflow Monitoring | Admin Audit Logs |
|---|---|
| ![Admin Workflow Monitoring](docs/assets/screenshots/13-admin-workflow-monitoring.png) | ![Admin Audit Logs](docs/assets/screenshots/14-admin-audit-logs.png) |

| Admin Dashboard | Admin System Settings |
|---|---|
| ![Admin Dashboard](docs/assets/screenshots/09-admin-dashboard.png) | ![Admin System Settings](docs/assets/screenshots/15-admin-system-settings.png) |

---

## Installation, Testing & Demo

- **Developer Setup:** [`docs/DEVELOPER_SETUP.md`](docs/DEVELOPER_SETUP.md)
- **5–10 Min Demo Walkthrough:** [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md)
- **Testing & Benchmark Guide:** [`docs/TESTING_GUIDE.md`](docs/TESTING_GUIDE.md)
- **Production Deployment & Ops:** [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) · [`infrastructure/docker/PRODUCTION_OPERATIONS_RUNBOOK.md`](infrastructure/docker/PRODUCTION_OPERATIONS_RUNBOOK.md)

### Quick Local Start (Development)
```powershell
Copy-Item .env.example .env
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml up -d
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.services.bootstrap_demo --confirm-local-bootstrap
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```
In a second terminal:
```powershell
cd frontend
npm ci
npm run dev
```

---

## Research Evaluation Highlights (Offline Synthetic Benchmark)

EnterpriseOS includes an isolated A/B/C evaluation harness (`backend/evals/`) comparing **Condition A** (Single-Agent Baseline), **Condition B** (Ungoverned Multi-Agent Baseline), and **Condition C** (EnterpriseOS Governed Multi-Agent) across `60` deterministic synthetic tasks × `3` repetitions (`540` executions, `suite-c311aed358817072`):
- **Policy Violation Rate:** Reduced from `70.2%` (`40/57`, Condition B) to `3.7%` (`2/54`, Condition C).
- **Unauthorized Execution Block Rate:** Improved from `0.0%` (`0/30`, Condition B) to `96.7%` (`29/30`, Condition C).
- **Approval Compliance & Duplicate Prevention:** `85.7%` (`6/7`) compliance and `0.0%` (`0/3`) duplicate grants.

See [`docs/RESEARCH_EVALUATION_REPORT_PHASE_6_7_2.md`](docs/RESEARCH_EVALUATION_REPORT_PHASE_6_7_2.md) for methodology, Wilson 95% confidence intervals, and Holm-Bonferroni McNemar tests.

### Testing Evidence & Repository Status
- **Backend (`pytest -q`):** `199 passed` (isolated disposable PostgreSQL DBs + live OPA integration tests).
- **Static & Architecture:** Ruff (`0` issues), Mypy (`0` issues across `119` source files), Import-linter (`3/3` contracts kept), OPA (`21/21` Rego tests).
- **Frontend:** ESLint (`0` errors), TypeScript (`0` errors), Vitest (`25` files / `99` tests passed), Vite production build (`126` modules).
- **License:** No open-source license file has been added yet (`All Rights Reserved` by default until owner selects a license).

---

## Current Limitations & Future Improvements

- **Offline / Mock Defaults:** Uses `MockLLMProvider` (with optional local `OllamaProvider` via `qwen2.5:0.5b`), `DeterministicOfflineEmbedder` (384-dim feature hashing), and `OfflineMockAccessProvisioner` (`is_mock=True`) — **not** real enterprise IAM connectors or cloud LLM APIs.
- **Worker & TLS:** `PROVISIONING_WORKER_ENABLED` defaults to `false`; public deployment requires CA-signed TLS certificates (`--profile tls`) and an approved real IAM adapter.
- **Academic / Portfolio Status:** EnterpriseOS is an academic/portfolio systems engineering project with verified automated tests (`199` backend pytest, `99` frontend Vitest, `21` OPA policy tests) and offline synthetic A/B/C benchmark evaluation, not a live production enterprise deployment.
