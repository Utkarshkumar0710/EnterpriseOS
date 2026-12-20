# EnterpriseOS — Development Roadmap

> Phase 0 deliverable (root context file, Rule 12). Aligned to the Master Specification 13-phase structure (Phases 0–12).
> Each phase ends with an **approval checkpoint** (Rule 2): what was built, files changed, decisions, tests run with actual results, remaining issues, verification steps → **STOP until the owner approves**.

## Overview

```mermaid
flowchart LR
    P0["P0 Planning"] --> P1["P1 Env & Foundations"] --> P2["P2 DB, Auth & Identity"] --> P3["P3 Dashboard & Users"] --> P4["P4 IT Service Desk"]
    P4 --> P5["P5 Knowledge & RAG"] --> P6["P6 AI Agents & Orch"] --> P7["P7 Access & Approvals"] --> P8["P8 Security Hardening"]
    P8 --> P9["P9 Monitoring & Analytics"] --> P10["P10 Integration & E2E"] --> P11["P11 Research & Perf"] --> P12["P12 Docs & Deployment"]
```

### Milestones

| Milestone | After phase | Outcome |
|-----------|-------------|---------|
| M0 Plan approved | 0 | Requirements, architecture, DB, security baseline agreed |
| M1 Core platform | 3 | Running Docker stack, DB schema, Auth/RBAC, dashboard shell, user management |
| M2 Operations & RAG | 5 | IT Service Desk + permission-filtered Knowledge Base / RAG working end-to-end |
| M3 Agentic HITL | 7 | Multi-agent orchestration + Access Requests + Human Approvals working end-to-end |
| M4 Governed & observable | 9 | Security hardening + audit/analytics on real DB metrics |
| M5 Verified, evaluated & deployed | 12 | Full E2E suite, reproducible research evaluation, cloud deployment & final report |

Security work is **continuous**: each phase implements controls for its module (SECURITY_PLAN §9); Phase 8 consolidates, hardens and runs the full adversarial suite.

---

## Phase 0 — Planning, Research, Architecture and Security Validation ✅ (awaiting approval)
- **Deliverables:** `MASTER_SPECIFICATION.md`, `PROJECT_PLAN.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `SECURITY_PLAN.md`, `DEVELOPMENT_ROADMAP.md`, `MODULE_DEPENDENCIES.md`, `PROJECT_STATUS.md`.
- **Exit criteria:** owner approves Phase 0 deliverables (Docker Engine and Compose verified ready; EnterpriseOS stack creation/testing begins in Phase 1).

## Phase 1 — Development Environment, Repository Structure and Backend/Frontend Foundations
- **Tasks:** folder structure (ARCHITECTURE §8); `git init` (local only — no GitHub remote/push yet), `.gitignore`, `.gitattributes`, `.editorconfig`; backend `pyproject.toml` (uv, Python 3.12), FastAPI skeleton with `pydantic-settings`, RFC 9457 error handling, request ID middleware, structured logging; frontend Vite + React + TS + Tailwind + shadcn/ui init; `docker-compose.yml` (api, web, db, redis, opa; observability profile); `.env.example`; Ruff, mypy, pytest, import-linter, ESLint, Prettier, Vitest; pre-commit hooks; GitHub Actions CI skeleton; `/health/live` and `/health/ready`; README.
- **Tests:** health/readiness tests against compose services; frontend smoke test; lint/format/type checks pass; `docker compose up` all services healthy.
- **Exit criteria:** one-command local start, CI green locally.

## Phase 2 — Database, Authentication and Identity Management
- **Tasks:** async SQLAlchemy 2.0 + Alembic (async); migrations `0001_extensions` and `0002_identity_org` (roles, permissions, role_permissions, users with `must_change_password`, `user_roles` multi-role table, departments, teams, user_departments, user_sessions, append-only `audit_logs`, `system_settings`); Argon2id hashing; login/refresh/logout/me (no public self-registration); forced password change; JWT issue/verify; refresh rotation + reuse detection; lockout + login rate limiting (Redis); `require_permission` + resource-ownership helpers; audit events for auth; synthetic seed (200 users, 8 departments, demo accounts).
- **Tests:** migration up/down/up; AuthN & AuthZ security tests (tampered/expired JWT, `alg=none`, refresh reuse, lockout, deactivated user, route-inventory test asserting INV-5); seed determinism.
- **Exit criteria:** DB schema and authentication/RBAC verified with zero unprotected routes.

## Phase 3 — Core Enterprise Dashboard and User Management
- **Tasks:** frontend design tokens (light/dark), layout shell (sidebar + top bar, responsive mobile drawer), shadcn component set, status badge system; API client + OpenAPI types + TanStack Query; auth flows (login, forced password change, logout, silent refresh); role-specific navigation and dashboard shells (pages without backend yet show explicit "Available in Phase N" state — never fake data); profile page; Admin User Management (provision account, temporary password, reset password, role/department/manager assignment, deactivate), Departments & Teams CRUD.
- **Tests:** Vitest component tests; MSW auth tests; Playwright: login per role, admin user provisioning & deactivation, responsive viewports, unauthorized route redirect.
- **Exit criteria:** core dashboards and user/org management work end-to-end.

## Phase 4 — IT Service Desk and Ticket Management
> *Execution order note: In actual delivery, the IT Service Desk (original Phase 4) was completed in **Phase 3**, and the Knowledge Base & RAG Engine (original Phase 5) was brought forward and completed in **Phase 4** (including Phase 4.5 hardening and Phase 4.6 P2 improvements). Historical roadmap numbering below is preserved for traceability.*
- **Tasks:** migration `0003_tickets` (`support_tickets`, `ticket_comments`, `ticket_events`, `notifications`); `TicketService` + strict state machine (`open → assigned → in_progress ⇄ waiting_for_employee → resolved → closed`), assignment (IT dept admins only), public & internal comments, history timeline, filters/search/pagination; `NotificationService` (in-app + MockEmail adapter); Employee `My Tickets` & `Notifications` UI; Manager `Team Tickets` visibility (no internal notes); Admin `IT Service Desk` UI.
- **Tests:** state-machine unit tests; IDOR tests (employee cannot read others' tickets or internal notes; non-IT user cannot manage tickets); notification delivery tests; Playwright ticket lifecycle E2E.
- **Exit criteria:** IT Service Desk functions end-to-end without AI.

## Phase 5 — Knowledge Base and RAG Engine
- **Tasks:** migration `0004_knowledge` (`documents`, `document_permissions`, `document_chunks` with HNSW, `company_policies`); upload API + magic-byte/size validation; local storage volume; PDF/TXT extraction, normalization, chunking; `EmbeddingProvider` (local MiniLM + deterministic test embedder); retrieval service with **SQL-level permission predicate** (`role_id = ANY(:actor_role_ids)`); RAG answer service with citations and low-confidence "not found" fallback; audit logging for `document.accessed` / `retrieval.executed`; Employee `Knowledge Base` UI; Admin `Policy Management` & document admin UI; synthetic policy corpus.
- **Tests:** ingestion pipeline tests; permission leakage tests across role fixtures and direct document-ID guessing (INV-4); retrieval quality evaluation (Recall@k, MRR).
- **Exit criteria:** grounded answers with sources; zero unauthorized document leakage.

## Phase 6 — AI Agents and Orchestration
> *Execution order note: In actual delivery, Phases 5.1 (Workflow Database Foundation), 5.2 (Secure Tool Gateway, `OPAClient`, active `enterpriseos.tools`, `AccessRequestService`, `MockLLMProvider`), and 5.3 (LangGraph `StateGraph` orchestration, `0006_langgraph_checkpoints` with `AsyncPostgresSaver`, `WorkflowService` crash reconciliation & 30-day retention, and synchronous `/api/v1/assistant/*` APIs) are complete and isolated-DB tested. Frontend `AI Assistant` UI remains planned.*
- **Tasks:** `LLMProvider` abstraction (`MockLLMProvider` default, `OllamaProvider`, cloud API interface), token/cost accounting, budget guard; Tool Gateway (registry, per-agent allowlists, strict Pydantic schemas, server-injected actor, RBAC, idempotency, recording); Knowledge Agent, IT Support Agent, and Access Request Agent (draft/policy-check stubbed until Phase 7) built and tested individually; migration `0005_assistant_workflow` (`conversations`, `messages`, `workflow_executions`, `agent_executions`, `tool_executions`); LangGraph `StateGraph` orchestrator + Postgres checkpointer; Assistant API (SSE) + `AI Assistant` UI + AI-assisted ticket troubleshooting.
- **Tests:** import-linter asserting agents cannot access DB directly; gateway unit tests; deterministic mock-LLM agent & orchestrator tests (classification, clarification, IT ticket creation, KB Q&A, "never claims success without backend confirmation").
- **Exit criteria:** Knowledge & IT Support agents orchestrated end-to-end via Tool Gateway.

## Phase 7 — Access Requests and Human Approval Workflows
> *Execution order note: Phases 5.5.1 (Database migration `0007_access_approvals`, ORM models, `enterpriseos.access` OPA policies, `OPAClient.evaluate_access`) and 5.5.2 (`ApprovalRepository`, `ApprovalService`, `AccessExecutionService` with `OfflineMockAccessProvisioner`, `/api/v1/access-requests/*` & `/api/v1/approvals/*` APIs) are complete and isolated-DB tested. Phase 5.5.3 (Frontend Approval UI) remains planned.*
- **Tasks:** migration `0006_access_approvals` (`integration_configurations`, `resources`, `access_requests`, `access_grants`, `approval_requests`, `approval_decisions` + immutability trigger); OPA (`enterpriseos.access` & `enterpriseos.tools` Rego policies, fail-closed client); `AccessRequestService` (11-step workflow, duplicate detection, approver resolution: manager → dept head → admin); `ApprovalService` (queue, approve/reject with mandatory reason, timeout sweeper, no self-approval/service-account approval); compare-and-set execution + `MockGitHubAdapter`; LangGraph `interrupt()` for `await_approval` and resume from `ApprovalService` with pre-execution DB revalidation; UI for Employee `Access Requests`, Manager `Pending Approvals` / `Team Requests` / `Approval History`, Admin `Access Management`.
- **Tests:** `opa test` unit tests; approval bypass suite (execute before approval, self-approval, expired approval, concurrent double-approve race, service account approval, OPA down ⇒ deny); LangGraph interrupt/resume across process restart; E2E employee request → manager approve → mock grant → notification.
- **Exit criteria:** complete governed access-request + HITL approval workflow verified (INV-1, INV-2).

## Phase 8 — Security Hardening and Governance
- **Tasks:** prompt guard (input/output screening, ingestion injection screening); full Redis rate limiting across endpoints; token budget enforcement; security headers/CSP; audit coverage review & redaction tests; agent tool kill switch; verify OWASP Agentic ASI01–ASI10 alignment; CI `pip-audit`, `npm audit`, `gitleaks`.
- **Tests:** full adversarial security test suite (direct & indirect prompt injection, tool-argument smuggling, privilege escalation, IDOR, rate limiting, redaction).
- **Exit criteria:** all invariants `INV-1…INV-8` covered by passing automated tests.

## Phase 9 — Monitoring, Audit and Analytics
- **Tasks:** `AnalyticsService` (SQL aggregates + time series, zero hardcoded metrics); Admin `System Overview`, `Analytics`, `AI Agents`, `Workflow Monitoring` (timeline of nodes/tools/approvals), `Audit Logs` (filters + CSV export), `System Settings` UIs; Manager `Department Activity` UI; OpenTelemetry spans + optional Jaeger compose profile.
- **Tests:** analytics queries verified against fixture data with known expected counts; UI filter/export tests; audit completeness & redaction checks.
- **Exit criteria:** every dashboard metric traceable to live database queries.

## Phase 10 — Integration and End-to-End Testing
- **Tasks:** cross-module integration tests; full Playwright E2E suite across Employee, Manager, Admin roles and desktop/tablet/mobile viewports; regression verification of all interactive UI elements (buttons, forms, filters, pagination, themes); coverage audit (target ≥ 80% on backend services/security).
- **Exit criteria:** full CI test suite green with documented coverage report.

## Phase 11 — Research Evaluation and Performance Testing
- **Tasks:** evaluation harness (`evaluation/`): versioned YAML scenarios across all 9 categories, configurations A (single agent), B (multi-agent without governance), C (EnterpriseOS full) in an isolated evaluation DB; automated metrics (task completion, routing accuracy, answer correctness, policy violation rate, approval compliance, unauthorized execution attempts, workflow failure rate, latency, cost per task); report generator tagging **measured** / **simulated** / **expected**; performance benchmarking (API & pgvector p95); literature review & research gap validation.
- **Exit criteria:** reproducible evaluation reports generated from a single command; academic results drafted from actual data.

## Phase 12 — Documentation, Final Deployment and Demonstration
- **Tasks:** query/index optimization & frontend code-splitting; production Docker Compose (Nginx, non-root, healthchecks, restart policies); production `.env` validation; PostgreSQL backup/restore scripts + tested restore; cloud deployment to owner-selected target; GitHub documentation (README, CONTRIBUTING, API docs, ADRs) and repository push (once owner approves & authenticates); demonstration scenarios; final academic report.
- **Exit criteria:** deployed instance verified; backup restore tested; all 20 final deliverables accounted for.

> **Roadmap Execution Note (Phase 12):** Phases 0–12 are complete (`READY FOR PORTFOLIO PUBLICATION` in `backend/evals/PHASE_12_FINAL_RELEASE_READINESS_REPORT.md`): Phases 1–3 (Foundation, Auth, Service Desk), Phase 4 (Knowledge Base & Hybrid RAG), Phase 5 (LangGraph Multi-Agent Orchestration, ToolGateway, OPA, HITL Approvals), Phase 6 (Offline A/B/C Research Benchmark & Analytics Dashboard), Phase 7 (Durable Outbox `0008`, Worker Runtime, Production Docker/TLS, Observability, Controlled Staging Validation, Release Prep), Phase 8 (GitHub Publication), Phase 9 (Optional `OllamaProvider` + Demo Auth Recovery), Phase 10–10.4 (Live Multi-Role E2E, Migration `0008` on `enterpriseos_demo`, All 6 Admin Modules, Final Security Audit), Phase 11–11.1 (15 Genuine Screenshots, Portfolio & Interview Guide, `0009_revoke_decision_mutations` Applied to `enterpriseos_demo`), and Phase 12 (Final Release & Portfolio Launch Preparation). GitHub push, public cloud deployment, worker activation, and real IAM connectors remain gated on owner approval.
