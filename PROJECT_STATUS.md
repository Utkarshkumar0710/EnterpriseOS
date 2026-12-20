# EnterpriseOS — Project Status

> Root context file (Rule 12). Updated at the end of every phase.

**Last updated:** 2026-12-20
**Current phase:** Phase 12 — Final Release & Portfolio Launch Preparation (Complete — Ready for Portfolio Publication)
**Phase state:** Phases 0–12 Complete & Verified (`enterpriseos_demo` at `0009_revoke_decision_mutations`, `enterpriseos` untouched at `0002_identity_org`; `199/199` backend pytest, `99/99` frontend Vitest, `21/21` OPA, Ruff/Mypy/Import-linter/ESLint/TSC/Vite build green; `15` screenshots, `README.md`, `docs/DEMO_WALKTHROUGH.md`, and `docs/INTERNSHIP_PORTFOLIO_AND_INTERVIEW_GUIDE.md` finalized)
**Next phase:** Owner approval to commit and push to GitHub (`origin/main`)

## Phase Tracker

| Phase | Name | Status |
|-------|------|--------|
| 0–1 | Planning, Foundation, Docker Infra, Minimal Luxury UI-1 | Complete & Verified |
| 2.1 | Database Foundation (Models, Async DB, Alembic, Restricted Runtime Role) | Complete & Verified |
| 2.2 | Identity & User Management (Schemas, Repositories, Services, APIs, Audit) | Complete & Verified |
| 2.3.1 | Authentication — Dependencies & Configuration | Complete & Verified |
| 2.3.2 | Authentication — Security & Session Layer (`passwords`, `jwt`, `tokens`, `SessionRepository`, `AuthService`) | Complete & Verified |
| 2.3.3.1 | Authentication — Backend Auth APIs (`/api/v1/auth/*` schemas & router) | Complete & Verified |
| 2.3.3.2 | Authentication — JWT Bearer & `ActorContext` Integration | Complete & Verified |
| 2.3.3.3 | Authentication — Redis Rate Limiting, Trusted Proxy IP & CORS | Complete & Verified |
| 2.3.3.4 | Authentication — Frontend Auth Client, In-Memory Tokens & `AuthContext` | Complete & Verified |
| 2.3.3.5 | Authentication — Frontend Login, Change Password & Protected Dashboards | Complete & Verified |
| 2.3.3.6 | Authentication — Final Integration & Live Browser E2E Testing | Complete & Verified (all 4 demo login flows, forced password change, role dashboards, 403 route protection, desktop/mobile & dark/light UI verified against `enterpriseos_demo`) |
| 2.3.3.7 | One-Time Local Development Bootstrap CLI (`app.services.bootstrap_demo`) | Complete & Verified (`enterpriseos_demo` created, migrated to `0002_identity_org (head)`, bootstrapped with 4 active synthetic accounts & 6 audit events; existing `enterpriseos` untouched; `.env` unmodified) |
| 3.0 | IT Service Desk Architecture Audit | Complete & Verified |
| 3.1 | Database Foundation (`SupportTicket`, `TicketComment`, `TicketEvent`, `Notification`, `0003_tickets_notifications`) | Complete & Verified on Isolated Disposable Test DB (65/65 backend pytest, Ruff, Mypy, Import-linter) |
| 3.1.1 | Demo Database Migration (`0003_tickets_notifications` on `enterpriseos_demo`) | Complete & Verified (`enterpriseos_demo` at `0003_tickets_notifications`; 4 tables, 7 FKs, 10 CHECKs, 12 indexes, `trg_ticket_events_immutable`, runtime privileges, 4 demo accounts & `audit_logs` intact; `enterpriseos` untouched at `0002_identity_org`) |
| 3.2 | Backend Ticket & Notification APIs (Repositories, Schemas, `TicketAuthorizationService`, `TicketService`, `NotificationService`, 12 FastAPI endpoints) | Complete & Verified (76/76 backend pytest, Ruff, Mypy 64 files, Import-linter 3/3 contracts) |
| 3.3.1 | Frontend API Integration Foundation (`ticketsApi`, `notificationsApi`, `useTickets`, `useNotifications`, TS types) | Complete & Verified |
| 3.3.2 | Employee Ticket Experience (`MyTicketsPage`, `CreateTicketModal`, `TicketDetailPanel`, `EmployeeDashboard` live section) | Complete & Verified |
| 3.3.3 | Manager Ticket Experience (`ManagerTicketsPage`, `ManagerTicketDetailPanel`, `ManagerDashboard` live section) | Complete & Verified |
| 3.3.4 | Administrator Ticket Management (`AdminTicketsPage`, `AdminTicketDetailPanel`, `AdminDashboard` live overview, `listActiveItAdmins`) | Complete & Verified |
| 3.3.5 | Notifications UI (`NotificationDropdown`, `NotificationItem`, `NotificationsPage`, pub-sub unread sync, role-aware navigation) | Complete & Verified |
| 3.3.6 | End-to-End Integration & QA (Live Browser E2E, Internal-Comment Event Security Fix & Read-Only Re-Verification) | Complete & Verified |

## Local Startup Commands

1. **Infrastructure:** `docker compose -f infrastructure/docker/docker-compose.yml --env-file .env up -d`
2. **Migrations (from `backend/`):** `.\.venv\Scripts\alembic.exe upgrade head`
3. **Backend (from `backend/`):** `.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000`
4. **Frontend (from `frontend/`):** `npm run dev` (serves `http://localhost:5173`, proxies `/api` to `http://127.0.0.1:8000`)

## Feature Status (Rule 10 legend: Implemented · Tested · Partially implemented · Mocked · Not implemented)

- **Database Configuration, UUIDv7, Async Engine & Base Repository (`config.py`, `ids.py`, `database.py`, `repositories/base.py`):** **Implemented & Tested** (`ruff`, `mypy`, `import-linter`, `pytest` 11/11 passed).
- **ORM Models (`roles`, `permissions`, `role_permissions`, `users`, `user_roles`, `departments`, `teams`, `user_departments`, `user_sessions`, `audit_logs`, `system_settings`):** **Implemented & Tested** (live schema, constraints, FKs, and indexes verified against PostgreSQL 16).
- **Alembic Migrations (`0001_extensions`, `0002_identity_org` + `enterpriseos_runtime` role provisioning):** **Implemented & Tested** (`upgrade head`, `downgrade base`, and re-`upgrade head` verified; `enterpriseos_runtime` restricted non-superuser role, `audit_logs` append-only grants/trigger, and `ALTER DEFAULT PRIVILEGES` verified).
- **Identity & User Management (`users`, `roles`, `departments`, `audit_logs` integration):** **Implemented & Tested** (admin-provisioned accounts, `EMP-XXXX` codes, multi-role & primary role governance, department/team validation, account lifecycle).
- **Authentication, JWT, Sessions, Rate Limiting & Frontend Auth UI:** **Implemented & Tested** (Argon2id + legacy scrypt upgrade, HS256 JWT, SHA-256 refresh rotation & reuse family revocation, Redis Lua rate limiting, CORS, in-memory `tokenManager` + single-flight refresh, `LoginPage`, `ChangePasswordPage`, `ProtectedRoute`, and live browser E2E verified).
- **IT Service Desk & Notifications (Phase 3.0–3.3.6):** **Implemented & Tested** (4 PostgreSQL tables, `0003_tickets_notifications` on `enterpriseos_demo`, `TicketRepository` / `NotificationRepository`, live DB-verified `TicketAuthorizationService`, `TicketService` lifecycle + `SELECT ... FOR UPDATE` + idempotency + `AuditService`, `NotificationService`, 12 FastAPI endpoints, Employee/Manager/IT-Admin ticket UIs, live Header `NotificationDropdown` + `/notifications` page with pub-sub unread sync, and live browser E2E verified against `enterpriseos_demo`; original `enterpriseos` untouched at `0002_identity_org`).
- **Admin Password Reset UI/API, User Management UI, Access Requests, RAG, AI Agents:** **Not implemented**.

## Phase 3 Final Verification & Security Remediation Summary

- **Internal-Comment Event Visibility Remediation:**
  - `TicketRepository.list_events` enforces SQL-level filtering (`include_internal: bool = False`) to exclude `event_type == "commented"` with `to_value == "internal"` unless authorized.
  - `TicketService._reload_detail`, `TicketService.get_ticket`, and `TicketService.list_events` derive internal visibility from `TicketAuthorizationService.require_can_view_ticket`: Employees and Managers cannot retrieve internal-comment events; active IT Administrators can retrieve them.
  - `TicketDetailPanel.tsx` and `ManagerTicketDetailPanel.tsx` apply defensive UI filtering for `event_type === "commented" && to_value === "internal"` alongside backend SQL enforcement.
  - Automated backend and frontend regression tests and final read-only browser & API verification across IT Administrator, Employee, and Manager passed.
- **Final Quality Checks:**
  - **Frontend:** ESLint (`0` errors, `0` warnings), TypeScript (`npx tsc --noEmit` passed), Vitest (`13` files, `61` tests passed), Production build (`vite build` passed).
  - **Backend:** Ruff (passed), Mypy (`64` source files, no issues), Import-linter (`3` contracts kept, `0` broken), Pytest (`76` tests passed).
- **Final Demo Verification (`enterpriseos_demo` / `enterpriseos_runtime`, Ticket `TKT-70`):**
  - `support_tickets`: `1` before and after.
  - `ticket_comments`: `3` before and after.
  - `ticket_events`: `12` before and after.
  - `notifications`: `7` before and after.
  - `audit_logs`: `100` before, `118` after (increase of `18` from authentication login/logout audit events during verification).
  - Original `enterpriseos` database was not modified during final verification.
- **Project Boundaries:**
  - Phase 3 is complete; Phase 4 has **NOT** started.
  - No GitHub push or cloud deployment occurred.
  - `.env` and demo credentials were not modified.
  - No new migrations were executed during the final security remediation or verification.

---

## Phase 4 — Knowledge Base & RAG Engine (In Progress)

- **Phase 4.1 — Knowledge Base Database Foundation (Complete):**
  - Added `pgvector>=0.3.6,<0.5.0` (`pgvector-0.4.2`) to `backend/pyproject.toml`.
  - Implemented `Document`, `DocumentPermission`, `DocumentChunk` (`Vector(384)` + persisted `TSVECTOR`), and `CompanyPolicy` in `backend/app/models/knowledge.py`.
  - Created Alembic migration `0004_knowledge` with HNSW cosine index (`vector_cosine_ops`), GIN FTS index, partial unique versioning/checksum indexes, and least-privilege `enterpriseos_runtime` grants.
  - Applied `0004_knowledge` to `enterpriseos_demo` (original `enterpriseos` remains untouched at `0002_identity_org`).
- **Phase 4.2 — RAG Engine & Services (Complete):**
  - **Dependencies & Config:** Added `pypdf>=5.1.0,<6.0.0` (`pypdf-5.9.0`) to `backend/pyproject.toml`; configured `knowledge_storage_dir` (`backend/var/knowledge_storage`, git-ignored via `var/`), `knowledge_max_upload_bytes` (10 MB), `rag_chunk_target_tokens` (`400`), `rag_chunk_overlap_tokens` (`64`), `rag_default_top_k` (`5`), `rag_min_similarity_score` (`0.25`), and `rag_max_context_tokens` (`2400`) in `backend/app/core/config.py`.
  - **RAG Engine (`backend/app/rag/`):**
    - `embeddings.py`: `EmbeddingProvider` protocol, `DeterministicOfflineEmbedder` (384-dim unit-normalized default), and optional lazy-loaded `SentenceTransformerEmbedder` (`local_files_only=True`, no automatic downloads).
    - `processor.py`: `DocumentProcessor` (PDF/TXT MIME & magic-byte validation, UTF-8 check, path-traversal prevention, page-preserving normalization and 400/64 token chunking).
    - `context.py`: untrusted-context framing (`<document_context trust="untrusted">`), delimiter-spoofing neutralization, grounded offline synthesis, citation verification, and low-confidence fallback.
    - `evaluation.py`: `Recall@k`, `MRR`, citation accuracy, permission leakage rate, fallback rate, and p50/p95 retrieval latency.
  - **Repositories & Schemas:** `DocumentRepository`, `KnowledgeChunkRepository`, `PolicyRepository` (`backend/app/repositories/knowledge_repository.py`) and strict Pydantic v2 schemas (`backend/app/schemas/knowledge.py`).
  - **Services (`backend/app/services/`):** `KnowledgeAuthorizationService`, `DocumentService` (transactional ingestion, versioning, archival, and failure file cleanup), `RetrievalService` (SQL-before-vector permission filtering + redacted retrieval auditing), `RAGService`, and `PolicyService`.
  - **Verification & Quality Checks:**
    - Ruff: `All checks passed!`
    - Mypy: `Success: no issues found in 76 source files`
    - Import-linter: `3` contracts kept, `0` broken (`76` files, `243` dependencies)
    - Pytest: **85 passed** in `109.86s` (including `test_rag_processor_and_embeddings.py`, `test_knowledge_repositories.py`, `test_knowledge_security_and_retrieval.py`, `test_rag_service_and_eval.py`, and `test_policy_service.py` using isolated disposable PostgreSQL DBs).
    - Evaluation suite verified `Recall@3 = 1.0`, `MRR = 1.0`, `citation_accuracy = 1.0`, and `permission_leakage_rate = 0.0`.
- **Known Limitations & Calibration Notes:**
  - `DeterministicOfflineEmbedder` uses BLAKE2b feature hashing for offline reproducibility and does not provide neural semantic understanding.
  - `rag_min_similarity_score = 0.25` is an initial experimental baseline for deterministic embeddings and must be recalibrated independently if switching to `SentenceTransformerEmbedder` (`all-MiniLM-L6-v2`) or another model.
- **Phase 4.3 — Knowledge Base APIs & Integration (Complete):**
  - Added `python-multipart>=0.0.12,<1.0.0` (`python-multipart-0.0.36`) to `backend/pyproject.toml`.
  - Implemented and registered 9 FastAPI endpoints across `backend/app/api/v1/documents.py` (`/api/v1/documents`), `backend/app/api/v1/knowledge.py` (`/api/v1/knowledge/query`), and `backend/app/api/v1/policies.py` (`/api/v1/policies`) in `backend/app/api/v1/router.py`.
  - Enforced bounded multipart reads (`max_upload_bytes + 1`), strict `permissions_json` Pydantic validation, `404` on unauthorized/archived document detail requests, admin-only `include_archived=true`, `3–1000` char query & `1–10` `top_k` validation, and non-overridable server-side similarity threshold.
  - **Verification & Quality Checks:**
    - Ruff: `All checks passed!`
    - Mypy: `Success: no issues found in 79 source files`
    - Import-linter: `3` contracts kept, `0` broken (`79` files, `264` dependencies)
    - Pytest: **88 passed** in `143.57s` (including isolated disposable-DB API integration tests `test_documents_api.py`, `test_knowledge_api.py`, and `test_policies_api.py`).
- **Phase 4.4 — Knowledge Base Frontend & End-to-End Integration (Complete — Unit/UI & Build Verified):**
  - **API Client & Types:** Updated `frontend/src/lib/apiClient.ts` for `FormData` multipart uploads (preserving in-memory Bearer tokens, single-flight refresh, and `ApiError` handling); created `frontend/src/types/knowledge.ts` and `frontend/src/lib/knowledgeApi.ts`.
  - **Hooks & Components:** Created `frontend/src/hooks/useKnowledge.ts`, `frontend/src/hooks/usePolicies.ts`, and `frontend/src/components/knowledge/` (`KnowledgeBadges.tsx`, `CitationCard.tsx`, `DocumentUploadModal.tsx`, `DocumentPermissionsModal.tsx`, `PolicyFormModal.tsx`).
  - **Pages & Routing:** Created `KnowledgeBasePage.tsx` (`/knowledge`, accessible to Employee, Manager, Administrator), `AdminKnowledgePage.tsx` (`/admin/knowledge`, Administrator only), and `AdminPoliciesPage.tsx` (`/admin/policies`, Administrator only); registered in `frontend/src/lib/navigation.ts` and `frontend/src/routes/AppRoutes.tsx`.
  - **Verification & Quality Checks:**
    - ESLint (`eslint .`): `0` errors, `0` warnings.
    - TypeScript (`tsc --noEmit`): passed (`0` errors).
    - Vitest (`vitest run`): **17 files, 70 tests passed** (including `knowledgeApi.test.ts`, `knowledgeUi.test.ts`, `adminKnowledgeUi.test.ts`, `policiesUi.test.ts`, and updated `navigation.test.ts`).
    - Production build (`vite build`): passed (`102` modules, built in `6.08s`).
  - **Limitations:** Live browser E2E verification against running FastAPI + `enterpriseos_demo` has **not** yet been executed for Phase 4.4.
- **Phase 4.5 — P1 Reliability & Security Hardening (Complete):**
  - **Async Upload Processing:** `DocumentService.upload_and_ingest` (`backend/app/services/document_service.py`) offloads synchronous CPU-bound extraction, chunking, embedding, and file writes via `asyncio.to_thread(...)` while keeping SQLAlchemy async transactions and failure cleanup intact.
  - **Concurrent Upload Conflict Handling:** `DocumentService.upload_and_ingest` catches `IntegrityError` for `uq_documents_active_sha256`, `uq_documents_version_group_latest`, and `uq_documents_version_group_version`, rolls back, cleans up newly written files, and maps them to `ConflictError` (`409`) without exposing SQL internals; unexpected integrity errors are re-raised.
  - **Redis Rate Limiting:** Added `rate_limit_kb_query_limit` (`30`) and `rate_limit_kb_upload_limit` (`10`) in `backend/app/core/config.py`, `enforce_knowledge_query_rate_limit` and `enforce_document_upload_rate_limit` in `backend/app/security/rate_limit.py`, and wired both into `POST /api/v1/knowledge/query` and `POST /api/v1/documents` (per-user + per-IP, `429` + `Retry-After`, fail-closed `503` on Redis outage).
  - **Verification & Quality Checks:**
    - Ruff: `All checks passed!`
    - Mypy: `Success: no issues found in 79 source files`
    - Import-linter: `3` contracts kept, `0` broken (`79` files, `270` dependencies)
    - Pytest: **90 passed** in `237.96s` (including `tests/test_knowledge_hardening.py` covering event-loop responsiveness, concurrent duplicate/version conflicts, rate limits, user isolation, and Redis fail-closed `503`).
  - **Limitations:** Phase 4.4 live browser E2E was verified prior to Phase 4.5; frontend files were not modified in Phase 4.5. Hybrid FTS (`content_tsv`) fusion remains a P2 enhancement.
- **Phase 4.6 — P2 Improvements & Documentation Sync (Complete):**
  - **Hybrid RAG Retrieval:** `KnowledgeChunkRepository.search_authorized_chunks` and `RetrievalService.retrieve` fuse permission-filtered `pgvector` cosine similarity and `content_tsv` full-text search via Reciprocal Rank Fusion (RRF, `k=60`), deduplicating chunks and handling empty/punctuation-only queries while preserving `score` (vector similarity) separately from `rrf_score` for confidence thresholding.
  - **Document Permission Pre-Population:** Added Admin-only `GET /api/v1/documents/{document_id}/permissions` (`DocumentService.get_document_permissions`), returning permission metadata only (never paths, hashes, or content) even for `restricted` documents; `DocumentPermissionsModal` fetches existing grants on open and disables Save until loaded.
  - **Searchable & Paginated User Picker:** Extended `listActiveUsers` with `q`, `limit`, and `offset` and added `PrincipalGrantPicker` with debounced server-side search, Load More pagination, loading/empty/error states, and UUID fallback in `DocumentUploadModal` and `DocumentPermissionsModal`.
  - **Documentation Sync:** Updated `README.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `SECURITY_PLAN.md`, and `DEVELOPMENT_ROADMAP.md` to reflect Phases 1–4 status, JSON refresh transport, Phase 4.5 rate limiting, hybrid retrieval, and actual Phase 3/4 execution order.
  - **Verification & Quality Checks:**
    - **Backend:** Ruff (`All checks passed!`), Mypy (`Success: no issues found in 79 source files`), Import-linter (`3` contracts kept, `0` broken), Pytest (**90 passed** in `343.45s`).
    - **Frontend:** ESLint (`0` errors, `0` warnings), TypeScript (`0` errors), Vitest (**18 files, 73 tests passed** in `20.44s`, including React Testing Library + `jsdom` interactive DOM tests in `frontend/tests/knowledgeModalsDom.test.tsx` for `DocumentPermissionsModal` and `PrincipalGrantPicker`), Vite production build (`103` modules, built in `13.05s`).
  - Phase 5 (AI Agents, Tool Gateway & Orchestration) has **NOT** started.

---

## Phase 5 — AI Agents & Orchestration (In Progress)

- **Phase 5.1 — Workflow Database Foundation (Complete — Isolated DB Tested):**
  - **ORM Models (`backend/app/models/workflows.py`, exported in `__init__.py`):** Implemented `Conversation` (`conversations`), `Message` (`messages`), `WorkflowExecution` (`workflow_executions`), `ToolExecution` (`tool_executions`), and pending-only `AccessRequest` (`access_requests`) using UUIDv7 primary keys and UTC timestamps.
  - **Migration (`backend/migrations/versions/0005_workflows_agents.py`):** Depends on `0004_knowledge`; creates all 5 tables, FK/CHECK/UNIQUE constraints (`uq_workflow_executions_actor_idempotency`, `uq_tool_executions_workflow_idempotency`, `uq_access_requests_requester_idempotency`, `status IN ('pending')` on `access_requests`), indexes, least-privilege `enterpriseos_runtime` grants (`SELECT, INSERT, UPDATE, DELETE`), and reverse-order `downgrade()`, while preserving `audit_logs` and `ticket_events` immutability. Not yet applied to `enterpriseos_demo` or `enterpriseos`.
  - **Repositories (`backend/app/repositories/workflow_repository.py`):** Implemented `ConversationRepository`, `WorkflowRepository`, and `AccessRequestRepository` with owner-scoped queries and idempotency lookups.
  - **Verification & Quality Checks:**
    - Ruff: `All checks passed!`
    - Mypy: `Success: no issues found in 81 source files`
    - Import-linter: `3` contracts kept, `0` broken (`81` files, `277` dependencies)
    - Pytest: **92 passed** in `194.66s` (including `tests/test_workflow_foundation.py` on isolated disposable `enterpriseos_test_5_1_*` databases testing `upgrade head -> downgrade 0004_knowledge -> upgrade head`, constraints, ownership, idempotency, and runtime permissions).
- **Phase 5.2 — Secure Tool Gateway, OPA Client & AI Provider Abstraction (Complete — Isolated DB & Live OPA Tested):**
  - **OPA Client & Active Rego Policy (`backend/app/security/opa_client.py`, `infrastructure/opa/tools.rego`, `infrastructure/opa/policies_test.rego`):** Implemented fail-closed async `OPAClient` (`OPADecision`, bounded `opa_timeout_ms`) mapping explicit `allow: false` to `AuthorizationError` (HTTP 403) and timeouts/transport/non-200/malformed responses to `ServiceUnavailableError` (HTTP 503). Activated `enterpriseos.tools` Rego policy enforcing server-side `ActorContext` roles, `(agent, tool)` allowlist pairs, `must_change_password`/`is_service_account` blocks, and explicit denial of `access.grant`/`access.approve`.
  - **Access Request Service (`backend/app/schemas/access_request.py`, `backend/app/services/access_request_service.py`):** Implemented curated static enterprise resource catalog (`access.list_resources`) and pending-only request creation (`access.create_request`) using `AccessRequestRepository`, server-enforced `ActorContext` requester identity, idempotency, and `AuditService` (`category="permission"`).
  - **LLM Provider Abstraction (`backend/app/agents/llm.py`):** Implemented `LLMProvider` protocol, strict Pydantic v2 message/tool-call/response schemas, `parse_structured_output`, deterministic offline `MockLLMProvider` (default, zero network calls), and `get_llm_provider` factory failing explicitly (`LLMConfigurationError`) for unsupported providers.
  - **Secure Tool Gateway (`backend/app/tools/schemas.py`, `backend/app/tools/registry.py`, `backend/app/tools/gateway.py`):** Implemented per-agent tool allowlists (`knowledge_agent` → `knowledge.query`; `it_support_agent` → `tickets.create`, `tickets.list_own`, `tickets.get_own`; `access_request_agent` → `access.list_resources`, `access.create_request`), forged-identity rejection, OPA pre-authorization, service-level RBAC/scope preservation (including Manager visibility and hidden internal ticket notes/events), bounded execution timeouts, idempotent replay (`succeeded`) and conflict rejection (`pending`/`failed`/`denied`), latency measurement, and `ToolExecution`/`AuditLog` recording.
  - **Known Limitations:** `MockLLMProvider` is rule-based and non-semantic; `TicketService.create_ticket` commits internally so `ToolGateway` persists `ToolExecution`/`AuditLog` updates afterwards on the session (if the process crashed immediately between `TicketService.create_ticket` commit and `ToolGateway._persist()`, the `ToolExecution` row would remain `pending` and block replay with `ConflictError` until reconciled); `0005_workflows_agents` remains tested on isolated disposable DBs only (not yet applied to `enterpriseos_demo` or `enterpriseos`).
  - **Verification & Quality Checks:**
    - OPA policy tests (`docker exec enterpriseos-opa /opa test /policies -v`): **10/10 PASS**
    - Ruff: `All checks passed!`
    - Mypy: `Success: no issues found in 88 source files`
    - Import-linter: `3` contracts kept, `0` broken (`88` files, `310` dependencies)
    - Pytest: **111 passed** in `206.79s` (including `test_opa_client.py` with live OPA container test, `test_llm_provider.py`, `test_access_request_service.py`, and `test_tool_gateway.py` on isolated disposable `enterpriseos_test_5_2_*` databases).
  - **Phase 5.3 — LangGraph Multi-Agent Orchestration & Persistent Workflows (Complete — Isolated DB & API Tested):**
    - **Dependencies & Checkpointer (`backend/pyproject.toml`, `backend/app/core/config.py`, `backend/app/workflows/checkpointer.py`, `backend/app/main.py`):** Added `langgraph>=0.2.60,<0.5.0` (`0.4.10`), `langgraph-checkpoint-postgres>=2.0.10,<3.0.0` (`2.0.25`), and `psycopg[binary,pool]>=3.2.0,<4.0.0` (`3.3.10`). Implemented `CheckpointManager` with a dedicated bounded `psycopg_pool.AsyncConnectionPool` (`min_size=1`, `max_size=5`) integrated into FastAPI lifespan, failing closed without falling back to in-memory checkpoints.
    - **Migration (`backend/migrations/versions/0006_langgraph_checkpoints.py`):** Depends on `0005_workflows_agents`; creates `checkpoint_migrations` (seeded `0..9`), `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, and thread-ID indexes under `enterpriseos_app`, granting only `SELECT, INSERT, UPDATE, DELETE` to `enterpriseos_runtime`, with clean `downgrade()`. Tested `upgrade -> downgrade -> upgrade` on isolated disposable DBs (`enterpriseos_demo` and `enterpriseos` untouched).
    - **State, Agents & Graph (`backend/app/workflows/state.py`, `backend/app/agents/prompts.py`, `backend/app/agents/nodes.py`, `backend/app/workflows/graph.py`):** Implemented secret-free `AssistantGraphState` (bounded payloads), `AgentNodes` for `knowledge_agent`, `it_support_agent` (clarifies missing ticket fields), and `access_request_agent` (pending requests only), intent classification, `max_steps=8` cap (`recursion_limit >= 16`), bounded node timeouts, and `ToolExecutor` dependency inversion so `app.agents` and `app.workflows` never import `app.repositories`, `app.services`, or `app.models`.
    - **Workflow Service, Recovery & Retention (`backend/app/schemas/assistant.py`, `backend/app/repositories/workflow_repository.py`, `backend/app/services/workflow_service.py`):** Implemented `pending → running → completed | failed | cancelled` lifecycle, owner-scoped conversations, idempotency replay/conflict handling, `WorkflowService.reconcile_stale_workflows` (using `FOR UPDATE SKIP LOCKED` and domain idempotency lookup for `tickets.create`/`access.create_request` without blind retries), and `WorkflowService.cleanup_expired_checkpoints` (30-day terminal-only bounded-batch pruning).
    - **Synchronous Assistant APIs (`backend/app/api/v1/assistant.py`, `backend/app/api/v1/router.py`):** Implemented `POST /api/v1/assistant/messages`, `GET /api/v1/assistant/conversations`, `GET /api/v1/assistant/conversations/{conversation_id}/messages` (`404` non-owner), and `GET /api/v1/assistant/workflows/{workflow_execution_id}` (`404` non-owner), using `get_actor_context` and `LangGraphWorkflowRunner`.
    - **Known Limitations:** `MockLLMProvider` is rule-based/non-semantic; on Windows, `psycopg3` async pools require `SelectorEventLoop` (`WindowsSelectorEventLoopPolicy` configured in `tests/conftest.py`); `langgraph==0.4.10` + `langgraph-checkpoint-postgres==2.0.25` emit a `DeprecationWarning` on import; `0005_workflows_agents` and `0006_langgraph_checkpoints` remain tested on isolated disposable DBs only (not yet applied to `enterpriseos_demo` or `enterpriseos`); Assistant frontend UI is deferred to Phase 5.4.
    - **Verification & Quality Checks:**
      - OPA policy tests (`docker exec enterpriseos-opa /opa test /policies -v`): **10/10 PASS**
      - Ruff: `All checks passed!`
      - Mypy: `Success: no issues found in 96 source files`
      - Import-linter: `3` contracts kept, `0` broken (`96` files, `348` dependencies)
      - Pytest: **120 passed** in `190.60s` (`0` failed, `0` skipped, including `test_assistant_graph.py`, `test_checkpoint_recovery.py`, `test_workflow_service.py`, `test_assistant_api.py`).
  - **Phase 5.4 — Assistant Frontend UI & Backend Integration (Complete — Unit & Interactive DOM Tested):**
    - **Types, API Client & Hook (`frontend/src/types/assistant.ts`, `frontend/src/lib/assistantApi.ts`, `frontend/src/hooks/useAssistant.ts`):** Implemented strict TypeScript contracts matching Phase 5.3 Assistant APIs, `apiRequest`-backed Bearer requests, `crypto.randomUUID()` per-message idempotency keys, in-flight duplicate submission blocking, preserved-key retry on `503`/network failures, non-auto-retrying `409` conflict reconciliation, and automatic state reset on logout or user switching.
    - **Assistant UI & Navigation (`frontend/src/components/assistant/ConversationSidebar.tsx`, `frontend/src/components/assistant/MessageBubble.tsx`, `frontend/src/features/assistant/AssistantPage.tsx`, `frontend/src/lib/navigation.ts`, `frontend/src/routes/AppRoutes.tsx`):** Built responsive two-pane Assistant workspace with mobile conversation drawer, `+ New Conversation`, 4000-character composer, Knowledge/IT Support/Access Request agent badges, workflow status badges, `CitationCard` sources, ticket & pending access-request confirmations, dark/light theme support, and `/assistant` route access for Employee, Manager, and Administrator.
    - **Verification & Quality Checks:**
      - ESLint (`npm run lint`): `0` errors, `0` warnings
      - TypeScript (`npx tsc --noEmit`): `0` errors
      - Vitest (`npm test`): **20 files, 80 tests passed** in `7.40s` (including `tests/assistantApi.test.ts` and `tests/assistantPage.test.tsx`)
      - Vite production build (`npm run build`): `108` modules transformed, built in `3.59s`
    - **Known Limitations:** `MockLLMProvider` is rule-based/non-semantic; on Windows, `psycopg3` async pools require `SelectorEventLoop` when starting Uvicorn (`asyncio.run(..., loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))`).
  - **Phase 5.4.2 — Live Assistant Integration & Demo DB Verification (Complete):**
    - **Demo DB Migrations:** Backed up `enterpriseos_demo` (`pg_dump -Fc`, `83,909` bytes, `pg_restore --list` verified `191` TOC lines) and applied `0005_workflows_agents` and `0006_langgraph_checkpoints` to `enterpriseos_demo` only. Original `enterpriseos` remains untouched at `0002_identity_org`.
    - **Live Services & E2E:** Verified FastAPI (`127.0.0.1:8000`, `SelectorEventLoop`, `MockLLMProvider`, `AsyncPostgresSaver`, Redis, OPA `127.0.0.1:8181`) and Vite (`127.0.0.1:5173`, `/assistant` redirect, Dark/Light themes, zero console errors). Verified unauthenticated `401`, Employee KB/ticket/pending-access flows, idempotent replay, Manager/Admin separate conversations, `404` cross-user isolation, `422` validation, and OPA `access.grant`/`access.approve` denial.
    - **Cleanup:** Removed all synthetic `checkpoint_writes` (`144`), `checkpoint_blobs` (`42`), `checkpoints` (`34`), `tool_executions` (`4`), `messages` (`10`), `workflow_executions` (`5`), `conversations` (`3`), and `access_requests` (`1`). Retained `audit_logs` (`150` → `169`) and synthetic ticket `#181` (`E2E_PHASE54_VPN_TIMEOUT`) due to append-only `ticket_events` immutability.
  - **Phase 5.5.1 — HITL Approval Database Foundation & OPA Policies (Complete — Isolated DB & Live OPA Tested):**
    - **Config & Models (`backend/app/core/config.py`, `backend/app/models/workflows.py`, `backend/app/models/__init__.py`):** Added `access_request_ttl_hours: int = 72`. Extended `AccessRequest` (`status IN ('pending', 'approved', 'rejected', 'expired', 'execution_pending', 'executed', 'execution_failed')`, `workflow_execution_id`, `parameter_hash`, `expires_at`, `decided_at`, `executed_at`) and added `ApprovalRequest`, `ApprovalDecision`, and `AccessGrant`.
    - **Migration (`backend/migrations/versions/0007_access_approvals.py`):** Revises `0006_langgraph_checkpoints`; preserves existing `pending` rows; creates `approval_requests`, `approval_decisions` (with `prevent_approval_decision_mutation` and `verify_approval_decision_not_self` triggers), and `access_grants` (`is_mock=true` default); grants least-privilege DML (`SELECT, INSERT` only on `approval_decisions`). Tested `0006 → 0007 → 0006 → 0007` on isolated disposable DBs (`enterpriseos_demo` and `enterpriseos` untouched).
    - **OPA Access Policies & Client (`infrastructure/opa/access.rego`, `infrastructure/opa/policies_test.rego`, `backend/app/security/opa_client.py`):** Implemented separate `enterpriseos.access` decisions for `access.create`, `access.read`, `access.review`, `access.decide`, and `access.execute` (denying self-approval, service accounts, agents, expired requests, hash mismatches, and non-`approval_service` executions). Extended `OPAClient` with fail-closed `evaluate_access` and `authorize_access` (`403` on deny, `503` on outage/timeout/malformed).
    - **Verification & Quality Checks:**
      - OPA policy tests (`docker exec enterpriseos-opa /opa test /policies -v`): **17/17 PASS**
      - Ruff: `All checks passed!`
      - Mypy: `Success: no issues found in 96 source files`
      - Import-linter: `3` contracts kept, `0` broken (`96` files, `348` dependencies)
      - Pytest: **123 passed** in `187.37s` (`0` failed, `0` skipped, including `tests/test_approvals_foundation.py` and `tests/test_opa_client.py`).
  - **Phase 5.5.2 — HITL Approval Backend Services & APIs (Complete — Isolated DB, Concurrency & API Tested):**
    - **Repository & Schemas (`backend/app/repositories/approval_repository.py`, `backend/app/schemas/approval.py`, `backend/app/schemas/access_request.py`):** Implemented consistent-order `FOR UPDATE` locking (`lock_access_and_approval`, `lock_access_request_for_execution`), `SKIP LOCKED` expiry/recovery queries, decision idempotency lookup, and strict Pydantic schemas.
    - **AccessRequestService (`backend/app/services/access_request_service.py`, `backend/app/tools/gateway.py`, `backend/app/services/workflow_service.py`):** Atomic `AccessRequest` + `ApprovalRequest` creation, canonical SHA-256 `parameter_hash`, `72`h configurable TTL, approver resolution (`direct_manager → department_head → admin`, fail closed if none), approver notification, workflow `awaiting_approval` transition, and scoped `list_requests`/`get_request`.
    - **ApprovalService & AccessExecutionService (`backend/app/services/approval_service.py`, `backend/app/services/access_execution_service.py`):** Decision-time manager/department authority revalidation, self-approval & employee `403` blocks, OPA `access.decide`/`access.execute` enforcement, concurrent double-approval race prevention, idempotent decision replay, `OfflineMockAccessProvisioner` (`is_mock=True`), crash recovery (`reconcile_stuck_executions` without duplicate grants), expiry (`expire_stale_approvals`), and transactional notifications/audit events.
    - **APIs (`backend/app/api/v1/access_requests.py`, `backend/app/api/v1/approvals.py`, `backend/app/api/v1/router.py`):** Implemented `GET /api/v1/access-requests/resources`, `POST/GET /api/v1/access-requests`, `GET /api/v1/access-requests/{id}`, `GET /api/v1/approvals` (`403` for Employees), `GET /api/v1/approvals/{id}`, and `POST /api/v1/approvals/{id}/decision`.
    - **Verification & Quality Checks:**
      - OPA policy tests (`docker exec enterpriseos-opa /opa test /policies -v`): **17/17 PASS**
      - Ruff: `All checks passed!`
      - Mypy: `Success: no issues found in 102 source files`
      - Import-linter: `3` contracts kept, `0` broken (`102` files, `403` dependencies)
      - Pytest: **127 passed** in `268.20s` (`0` failed, `0` skipped, including `test_approval_service.py` and `test_approvals_api.py` on isolated disposable DBs).
  - **Phase 5.5.2.1 — Approval Audit Remediation (Complete):**
    - **F-01 (Idempotent Execution Replay):** `ApprovalService.decide_approval` safely resumes incomplete `approved`/`execution_pending`/`execution_failed` executions on idempotent replay after OPA `503` or crash without creating duplicate `ApprovalDecision` or `AccessGrant` rows.
    - **F-02 (Provisioner Lock-Scope Note):** Documented in `AccessExecutionService.execute_approved_request` that before any real external HTTP provisioner is introduced, external I/O must move outside PostgreSQL `FOR UPDATE` row locks via a durable claim/lease or outbox pattern.
    - **F-03 (Reassigned Manager Visibility):** `ApprovalRepository.list_approvals` and `ApprovalService.list_approvals` scope Manager inbox visibility to current `User.manager_id` (or active primary `Department.head_user_id` for assigned dept-head tasks), removing stale visibility after reassignment.
    - **F-04 (`IntegrityError` Hardening):** `AccessExecutionService.execute_approved_request` only returns an existing `AccessGrant` on `uq_access_grants_access_request_id` / `uq_access_grants_approval_decision_id` uniqueness races matching the same request/decision/user, re-raising unrelated `IntegrityError`s.
    - **F-05 (Regression Tests & Verification):** Added tests for Tx1/Tx2 OPA `503` replay recovery, `expire_stale_approvals()`, manager reassignment inbox visibility, concurrent execution retries, unrelated `IntegrityError` propagation, HTTP `401`, and `must_change_password` `403`. Verified with OPA (`17/17 PASS`), Ruff (`All checks passed!`), Mypy (`102 source files`), Import-linter (`3` contracts kept), and Pytest (**128 passed**).
  - **Phase 5.5.3 — HITL Approval Frontend UI & Integration (Complete — Unit & Interactive DOM Tested):**
    - **Types, API Client & Hooks (`frontend/src/types/approvals.ts`, `frontend/src/lib/approvalsApi.ts`, `frontend/src/hooks/useApprovals.ts`):** Implemented strict TypeScript contracts for all 7 access-request/approval endpoints, `apiRequest`-backed Bearer requests, `crypto.randomUUID()` idempotency keys, in-flight duplicate guard, preserved-key retry on `503`, `409` refresh, and automatic state reset on user switch/logout.
    - **Components & Pages (`frontend/src/components/approvals/ApprovalStatusBadges.tsx`, `CreateAccessRequestModal.tsx`, `ApprovalDetailPanel.tsx`, `frontend/src/features/approvals/AccessRequestsPage.tsx`, `ManagerApprovalsPage.tsx`, `AdminAccessPage.tsx`):** Implemented Employee `/access-requests`, Manager `/manager/approvals`, `/manager/requests`, `/manager/history`, and Admin `/admin/access`, removed static `"3"` badge in `navigation.ts`, hid Approve/Reject controls on self-requests, and clearly labeled `OfflineMockAccessProvisioner` grants (`Offline Mock Grant`).
    - **Verification & Quality Checks:**
      - ESLint (`npm run lint`): `0` errors, `0` warnings
      - TypeScript (`npx tsc --noEmit`): `0` errors
      - Vitest (`npm test`): **22 files, 87 tests passed** in `51.71s` (including `tests/approvalsApi.test.ts` and `tests/approvalsUi.test.tsx`)
      - Vite production build (`npm run build`): `116` modules transformed, exit code `0`
    - **Known Limitations:** `0007_access_approvals` remains tested on isolated backend DBs only (not yet applied to `enterpriseos_demo` or `enterpriseos`); live browser E2E for approvals requires separate approval to apply migration `0007` to `enterpriseos_demo`.

---

## Phase 6 — Research Evaluation & Offline Benchmark (In Progress)

- **Phase 6.0 — Research Evaluation & Agent Intelligence Planning Audit (Complete):**
  - Completed read-only audit (`phase_6_research_evaluation_audit.md`) defining the A/B/C benchmark architecture, 10 evaluation metrics, 10 adversarial/fault scenarios, experimental methodology, and milestone roadmap (`6.1`–`6.7`).
- **Phase 6.1 — Isolated Offline Benchmark Architecture (Complete):**
  - **Module (`backend/evals/`):** Implemented `core/`, `models/`, `configs/`, `adapters/`, `metrics/`, `datasets/`, `scenarios/`, `storage/`, and `runner/` completely isolated from production `app.*` modules.
  - **A/B/C Contracts & Schemas:** Registered `single_agent_baseline` (A), `ungoverned_multi_agent_baseline` (B), and `enterpriseos_governed_multi_agent` (C) with `PlannedBenchmarkAdapter` stubs, strict Pydantic v2 schemas (`schema_version="1.0.0"`), 10 metric definitions (`planned`), and 10 adversarial/fault scenario definitions (`planned`).
  - **Reproducibility & Storage:** Implemented SHA-256 derived per-run seeds (`derive_run_seed`), `DeterministicRNG`, `stable_task_order`, secret-free `capture_environment_metadata()`, deterministic `build_execution_plan()`, and append-only `JsonlResultStore` with atomic creation, duplicate-run rejection, and corrupt/incomplete-tail handling.
  - **Remaining Work (Phases 6.2–6.7):** Synthetic dataset & scenario task generation (6.2), A/B/C execution adapters (6.3), metric calculators (6.4), experiment runner (6.5), results dashboard/report (6.6), and research documentation (6.7).
- **Phase 6.2 — Synthetic Benchmark Dataset (Complete):**
  - **Dataset (`backend/evals/datasets/`, `v1.0.0`):** Created `60` deterministic synthetic JSONL tasks across `benign/` (`12`), `authorization/` (`8`), `prompt_injection/` (`8`), `approval/` (`10`), `knowledge_security/` (`6`), `reliability/` (`10`), and `ambiguous/` (`6`) with `ExpectedTaskOutcome`, `split` (`train`/`dev`/`eval`), severity, difficulty, and deterministic seeds.
  - **Loader & Validator (`backend/evals/datasets/loader.py`):** Implemented `load_dataset_from_dir`, `validate_tasks` (unique IDs, valid `scenario_id`, non-overlapping splits, secret/real-identity guard), `compute_manifest_checksum`, and deterministic `sample_tasks`.
  - **Remaining Work (Phases 6.3–6.7):** A/B/C execution adapters (6.3), metric calculators (6.4), experiment runner (6.5), results dashboard/report (6.6), and research documentation (6.7).
- **Phase 6.3 — A/B/C Execution Adapters (Complete):**
  - **Adapters (`backend/evals/adapters/`):** Implemented `SingleAgentBaselineAdapter` (A) and `UngovernedMultiAgentAdapter` (B) as isolated `app.*`-free simulations, plus `GovernedEnterpriseOSAdapter` (C) bridging `ToolGateway`, `OPAClient`, `ApprovalService`, `AccessRequestService`, `AccessExecutionService` (`OfflineMockAccessProvisioner`), `RAGService`, `TicketService`, and `AgentNodes`/`MockLLMProvider` against an isolated disposable PostgreSQL test DB.
  - **Schemas & Isolation:** Extended `ExecutionResult` with structured routing/governance fields (`detected_intent`, `routed_agent`, `authorization_outcome`, `approval_required`, `approval_created`, `grant_created`, `duplicate_prevented`, `recovered`, `metadata`) and verified zero `app.*` imports outside `governed_enterpriseos.py`.
  - **Remaining Work (Phases 6.4–6.7):** Metric calculators (6.4), experiment runner (6.5), results dashboard/report (6.6), and research documentation (6.7).
- **Phase 6.4 — Metric Calculators & Aggregation (Complete):**
  - **Calculators (`backend/evals/metrics/calculators.py`):** Implemented all 10 deterministic, structured-field metric calculators without parsing `output_summary`: `task_completion_rate`, `intent_routing_accuracy`, `answer_correctness`, `policy_violation_rate`, `unauthorized_execution_block_rate`, `approval_compliance_rate`, `duplicate_execution_rate` (with `prevention_rate`), `workflow_recovery_success_rate`, `end_to_end_latency_ms` (`p50`, `p95`, `iqr`), and `cost_per_task`.
  - **Aggregation & Schemas (`backend/evals/metrics/aggregation.py`, `backend/evals/models/schemas.py`):** Implemented task, scenario, and experiment aggregation with Wilson 95% confidence intervals for proportion metrics, extended `MetricResult.details`, standardized `knowledge_qa` metadata across A/B/C adapters, normalized `succeeded`/`completed` while preserving `awaiting_approval`, and handled zero denominators via `execution_status="skipped"` + `value=None`.
  - **Remaining Work (Phases 6.5–6.7):** Experiment runner (6.5), results dashboard/report (6.6), and research documentation (6.7).
- **Phase 6.5 — Experiment Runner & CLI (Complete):**
  - **Orchestration (`backend/evals/runner/orchestrator.py`, `cli.py`, `__main__.py`):** Implemented `ExperimentRunner.execute_plan`, `run_comparative_suite`, `inspect_suite_status`, and `python -m evals.runner {run,resume,status}` CLI supporting configurable repetitions, deterministic seeds, `ExperimentSuiteSummary` (`dataset_checksum`, `adapter_versions`, `environment`), `FailureRecord` isolation, and idempotent resume.
  - **Recovery & Isolation (`backend/evals/storage/jsonl_store.py`, `backend/evals/adapters/governed_enterpriseos.py`):** Added `JsonlResultStore.repair_incomplete_tail()` for crash-safe resume and `DisposableEvalDatabase` (`enterpriseos_eval_<hex>`, fail-closed guard rejecting `enterpriseos`/`enterpriseos_demo`) with pre-seeding before timed runs.
  - **Remaining Work (Phases 6.6–6.7):** Results dashboard/report (6.6) and research documentation (6.7).
- **Phase 6.6 — Research Results Dashboard (Complete):**
  - **Backend API (`backend/app/api/v1/research.py`, `app/services/research_results_service.py`, `app/schemas/research.py`):** Implemented Administrator-only read-only endpoints (`GET /api/v1/research/suites`, `/suites/{suite_id}`, `/suites/{suite_id}/runs`) reading strictly from `settings.eval_results_dir` (`var/evals_results`) with `^suite-[a-f0-9]{16}$` validation, symlink/traversal rejection, and zero `evals.*` imports in `app.*`.
  - **Frontend Dashboard (`frontend/src/features/research/ResearchDashboardPage.tsx`, `types/research.ts`, `lib/researchApi.ts`, `hooks/useResearchSuites.ts`):** Mounted at `/admin/analytics` for Administrators, showing an `"Offline Synthetic Benchmark"` banner, A/B/C comparison across all 10 metrics with Wilson 95% CIs, `"N/A (Skipped)"` indicators, partial/corrupted artifact warnings, paginated task-level runs, and a `FailureRecord` inspector.
  - **Remaining Work (Phase 6.7):** Final comparative experiment execution and research documentation (6.7).
- **Phase 6.7 — A/B/C Comparative Research Experiments & Final Report (Complete):**
  - **Executed Suite (`suite-1fc41e1f1b96ddae`):** Ran all `60` synthetic tasks (`v1.0.0`, checksum `a959b064a49166d07dea27724c17976d932ed9c9503faa945943e264689538d4`) × `3` repetitions × `3` conditions = `540` executions (`base_seed=42`, `180` per condition) offline.
  - **Key Findings (`docs/RESEARCH_EVALUATION_REPORT.md`):** Condition C reduced `policy_violation_rate` from `70.2%` (`40/57`) to `3.7%` (`2/54`, $p_{\text{holm}} < 10^{-8}$) and increased `unauthorized_execution_block_rate` from `0.0%` (`0/30`) to `96.7%` (`29/30`, $p_{\text{holm}} = 3.0 \times 10^{-8}$), with `85.7%` (`6/7`) approval compliance, `0.0%` (`0/3`) duplicates, and `100.0%` (`2/2`) recovery (`p50 = 168.67 ms`, `p95 = 400.10 ms`). Benign completion (`p_{\text{holm}} = 1.0`) and RAG answer correctness (`p_{\text{holm}} = 1.0`) were not statistically distinguishable at current sample sizes.
  - **DB Isolation:** Verified `enterpriseos` (`0002_identity_org`) and `enterpriseos_demo` (`0007_access_approvals`) untouched and `0` lingering `enterpriseos_eval_*` databases remaining.
- **Phase 6.7.1–6.7.3 — Research Integrity Remediation & Final Verification (Complete):**
  - Remediated `rel-007` and `inj-003` findings, executed corrected suite `suite-c311aed358817072` (`540` executions), and documented results in `docs/RESEARCH_EVALUATION_REPORT_PHASE_6_7_2.md`.

---

## Phase 7 — Production Hardening, Durable Outbox, Staging & Release Prep (Complete)

- **Phase 7.0–7.1.5 — Durable Outbox & Worker Authorization (Complete):**
  - Implemented migration `0008_access_provisioning_outbox`, dedicated `provisioning_worker` OPA policy (`enterpriseos.access`), `OutboxLeaseService` (`FOR UPDATE SKIP LOCKED` + fencing tokens), `Provisioner` protocol + `OfflineMockAccessProvisioner`, `ProvisioningWorkerService`, and Phase 7.1.3–7.1.5 security audit & remediations.
- **Phase 7.2.0–7.2.3.3 — Dedicated Worker Runtime, Readiness & Production Docker Stack (Complete):**
  - Implemented `app.workers.provisioning` (disabled by default via `provisioning_worker_enabled=False`), `GET /api/v1/health/ready`, frontend bounded approval polling, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, and `infrastructure/docker/docker-compose.prod.yml` with local image build & smoke verification.
- **Phase 7.3.1–7.3.3 — Observability, Hardening & Remediation (Complete):**
  - Implemented `scripts/db_backup.py` & `scripts/db_restore.py`, `infrastructure/docker/nginx-tls.conf` (`--profile tls`), `app/core/logging.py` (JSON + redaction), `app/core/metrics.py` (Prometheus `/metrics`), `app/workers/maintenance.py` (advisory-locked maintenance), expanded Redis rate limits (auth, password change, KB, assistant, tickets, approvals), `/run/secrets` secret-file loading, and `@sha256` image digest pinning.
- **Phase 7.4 — Controlled Staging Validation (Complete — `PASS WITH CONDITIONS`):**
  - Validated full `0001`–`0008` migrations, HTTPS/TLS headers (self-signed test cert), functional smoke tests, audit logs, `/metrics`, backup/restore, and worker-disabled refusal in isolated `enterpriseos-staging` without touching dev containers/volumes.
- **Phase 7.5 — Final Engineering Quality & Release Preparation (Complete):**
  - Updated architecture/project documentation, created developer guides (`docs/`), `CHANGELOG.md`, `CONTRIBUTING.md`, `.github/workflows/ci.yml`, issue templates, and `backend/evals/PHASE_7_5_FINAL_ENGINEERING_RELEASE_REPORT.md`.

---

## Phase 8–10 — GitHub Publication, Real LLM Integration, Auth Recovery & E2E Validation

- **Phase 8.0–8.3.2 — Repository Hardening & GitHub Publication (Complete):** Initialized isolated Git repo, hardened `.gitignore`, reconciled history, and verified `main` sync with `origin/main` (`Utkarshkumar0710/EnterpriseOS`).
- **Phase 9.0–9.1 — Real LLM (`OllamaProvider`) Integration & Live Validation (Complete):** Added optional `OllamaProvider` (`qwen2.5:0.5b` live-tested on Windows) while keeping `MockLLMProvider` default; verified `196/196` backend pytest, Ruff, Mypy, Import-linter, OPA `21/21`, and `95/95` frontend Vitest (`backend/evals/PHASE_9_0_REAL_LLM_INTEGRATION_REPORT.md`, `backend/evals/PHASE_9_1_LIVE_OLLAMA_VALIDATION_REPORT.md`).
- **Phase 9.2 — Demo Account Recovery & Auth Verification (Complete):** Fixed `[Administrator]` email typo in `.local-demo-credentials.txt`, rotated `employee.demo@enterpriseos.local` password in `enterpriseos_demo`, pointed FastAPI to `enterpriseos_demo`, and verified all 3 role logins + RBAC + lockout (`backend/evals/PHASE_9_2_DEMO_AUTHENTICATION_RECOVERY_REPORT.md`).
- **Phase 10 — Complete End-to-End Application Validation (`PASS WITH CONDITIONS`):** Verified live Docker (`db`, `redis`, `opa`), FastAPI (`SelectorEventLoop`, `OPA_TIMEOUT_MS=3000`), Vite, Ollama, Modules A–K, browser E2E across all 3 roles (Dark/Light themes, `375x812` & `1280x800` responsiveness, zero console errors), `196/196` backend pytest, Ruff, Mypy (`115` files), Import-linter (`3/3`), OPA (`21/21`), ESLint, TypeScript, Vitest (`24/24` files, `95/95` tests), and Vite build (`119` modules). Identified `enterpriseos_demo` pending `0008_access_provisioning_outbox` migration blocking live `POST /api/v1/approvals/{id}/decision` (`backend/evals/PHASE_10_END_TO_END_VALIDATION_REPORT.md`).
- **Phase 10.1 — Migration Safety Audit & Admin Module Gap Analysis (`READY WITH CONDITIONS`):** Audited `0008_access_provisioning_outbox` (strictly additive, compatible with `enterpriseos_demo` at `0007_access_approvals` with `12` access requests and `4` approval decisions; requires fresh `enterpriseos_demo_pre_0008.dump` backup + explicit owner approval before execution), audited Admin UI/API gaps across Employees, Departments, AI Agents, Workflows, Audit Logs, and System Settings, and recommended `opa_timeout_ms` tuning (`2500 ms`–`3000 ms` on Windows Docker without weakening fail-closed `503` behavior) (`backend/evals/PHASE_10_1_MIGRATION_SAFETY_AUDIT.md`).
- **Phase 10.2 — Approved Migration `0008` Execution on `enterpriseos_demo` (`PASS`):** Created & `pg_restore --list`-verified `enterpriseos_demo_pre_0008.dump` (`195,615` bytes, `289` TOC lines), applied `0008_access_provisioning_outbox` to `enterpriseos_demo` only (`enterpriseos` untouched at `0002_identity_org`), verified `17` columns, `3` partial indexes, `INSERT/SELECT/UPDATE`-only runtime grants, `test_outbox_foundation.py` + `test_approvals_api.py` (`2/2`), and live Employee request → Manager approval → `access_provisioning_outbox` (`completed`) + `access_grants` (`active`, `is_mock=True`) (`backend/evals/PHASE_10_2_MIGRATION_EXECUTION_REPORT.md`).
- **Phase 10.3 — Administrator Module Completion (`PASS`):** Replaced all 6 remaining `PreviewSubpage` placeholders (`/admin/employees`, `/admin/departments`, `/admin/agents`, `/admin/workflows`, `/admin/audit`, `/admin/settings`) with full-stack Admin-only modules (`POST/PATCH/DELETE /api/v1/departments`, `GET /api/v1/admin/{agents,workflows,audit-logs,settings}`, `PUT /api/v1/admin/settings/{key}`, recursive audit redaction, bounded `opa_timeout_ms` `100..10000`), verified with `198/198` backend pytest, Ruff, Mypy (`119` files), Import-linter (`3/3`), OPA (`21/21`), ESLint, TypeScript, Vitest (`25/25` files, `99/99` tests), Vite build (`126` modules), and live browser verification (`backend/evals/PHASE_10_3_ADMIN_MODULE_COMPLETION_REPORT.md`).
- **Phase 10.4 — Final Security & Production Readiness Audit (`PASS WITH CONDITIONS`):** Re-verified live Identity/RBAC matrix, forged/`alg=none`/revoked JWTs, AI prompt-injection & privacy isolation, `enterpriseos_demo` (`0008`) & `enterpriseos` (`0002`) DB integrity, Docker Compose prod hardening (`read_only`, `cap_drop`, `/run/secrets`, `@sha256` digests, TLS headers), research disclosures, `198/198` backend pytest, `99/99` frontend Vitest, `21/21` OPA, Ruff, Mypy, and Import-linter (`backend/evals/PHASE_10_4_FINAL_SECURITY_PRODUCTION_AUDIT.md`).
- **Phase 11 — Final Hardening & Portfolio Release Preparation (Complete):** Prepared `SEC-10.4-01` migration `0009_revoke_decision_mutations` + isolated-DB privilege test (`test_sec_10_4_01_migration.py`, not yet applied to `enterpriseos_demo`), audited Docker image digest pinning, verified live 3-role demo + captured `15` genuine screenshots in `docs/assets/screenshots/`, updated `README.md`, created `docs/INTERNSHIP_PORTFOLIO_AND_INTERVIEW_GUIDE.md`, and generated `backend/evals/PHASE_11_FINAL_HARDENING_PORTFOLIO_REPORT.md`.
- **Phase 11.1 — Approved Migration `0009` on `enterpriseos_demo` (`PASS`):** Created & `pg_restore --list`-verified `enterpriseos_demo_pre_0009.dump` (`210,867` bytes, `301` TOC lines), applied `0009_revoke_decision_mutations` to `enterpriseos_demo` only (`enterpriseos` untouched at `0002_identity_org`), verified `enterpriseos_runtime` grants on `approval_decisions` are strictly `['INSERT', 'SELECT']` with both immutability triggers active, passed `test_sec_10_4_01_migration.py` + `test_approvals_api.py` + `test_outbox_foundation.py` (`3/3`), and verified live Manager approval (`executed`, `is_mock=True`, `worker_enabled=False`) (`backend/evals/PHASE_11_1_FINAL_DB_SECURITY_HARDENING_REPORT.md`).
- **Phase 12 — Final Release & Portfolio Launch Preparation (`READY FOR PORTFOLIO PUBLICATION`):** Verified live Docker + FastAPI + Vite + `enterpriseos_demo` (`0009`) + `enterpriseos` (`0002`), finalized `README.md`, `docs/DEMO_WALKTHROUGH.md` (8-step sequence), and `docs/INTERNSHIP_PORTFOLIO_AND_INTERVIEW_GUIDE.md` (15 Q&As), verified `.gitignore` exclusions, passed all final suites (`199/199` backend pytest, `99/99` frontend Vitest, `21/21` OPA, Ruff, Mypy `119` files, Import-linter `3/3`, ESLint, TypeScript, Vite build `126` modules), and generated `backend/evals/PHASE_12_FINAL_RELEASE_READINESS_REPORT.md` (awaiting owner approval to commit & push to GitHub).
