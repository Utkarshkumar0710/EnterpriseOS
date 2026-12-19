# EnterpriseOS Phase 7.0 — Production Readiness & System Hardening Audit

**Date:** 2026-12-19  
**Audit Scope:** Full-stack read-only inspection of `backend/`, `frontend/`, `infrastructure/`, `docs/`, and root configuration  
**Overall Verdict:** **NOT READY** (for production deployment)

---

## Executive Summary

EnterpriseOS has a **strong security, authorization, and governance core**—including Argon2id password hashing, HS256 JWTs with atomic refresh-token rotation and reuse-family revocation, restricted non-superuser PostgreSQL runtime roles (`enterpriseos_runtime`), append-only PostgreSQL triggers (`audit_logs`, `ticket_events`, `approval_decisions`), SQL-level document permission filtering before pgvector/FTS ranking, fail-closed OPA tool and approval authorization, and deterministic offline benchmark validation (`suite-c311aed358817072`).

However, the system is **NOT READY for production deployment** due to critical gaps across deployment infrastructure, AI/provisioning productionization, background lifecycle execution, observability, API rate-limit coverage, and frontend resilience:

1. **No production runtime packaging, TLS, or reverse proxy**: No `Dockerfile`s, `docker-compose.prod.yml`, reverse proxy (`nginx`/`traefik`/`caddy`), HTTPS enforcement, or HTTP security headers middleware exist.
2. **Mock-only AI & In-Process Provisioning**: `get_llm_provider()` only supports `MockLLMProvider` (Ollama/real LLM is not implemented), `AgentNodes` discards LLM intent output in favor of deterministic heuristics, and `AccessExecutionService` executes `OfflineMockAccessProvisioner` synchronously inside a PostgreSQL `FOR UPDATE` transaction without an outbox or lease pattern.
3. **Unwired Lifecycle Reconciliation & Cleanup**: `ApprovalService.reconcile_stuck_executions()`, `ApprovalService.expire_stale_approvals()`, `WorkflowService.reconcile_stale_workflows()`, and `WorkflowService.cleanup_expired_checkpoints()` exist in code but are **never invoked** by any worker, cron job, lifespan task, or API endpoint.
4. **No Automated Backups, Readiness Probes, or Observability**: `scripts/` is empty (`.gitkeep`), no `pg_dump`/WAL-archiving exists, `/api/v1/health/live` is liveness-only (no `/health/ready`), `dispose_engine()` is not called on shutdown, and no Prometheus/OpenTelemetry/Sentry/centralized structured logging is configured.
5. **Security & UX Gaps**: `/assistant/*`, `/tickets/*`, and `/auth/change-password` lack rate limiting; `audit_logs.prev_hash`/`row_hash` hash-chaining columns are unpopulated; frontend lacks `ErrorBoundary`, `React.lazy` code splitting, proactive session-expiry handling, and mobile (`< 640px`) Sign Out / Change Password controls; and all three role dashboards still display synthetic `mockData.ts` widgets alongside a `"Workspace Preview"` demo banner.

---

## 1. Architecture & Application Readiness

- **Backend Architecture (`backend/app/`)**: Clean modular monolith enforced by `import-linter` (3 contracts kept across 105 files: routers do not import repositories/models directly; agents/workflows do not bypass `ToolGateway`; services do not import routers/agents).
- **API Consistency & Error Handling (`backend/app/main.py:49-60`)**: `domain_error_handler` maps `DomainError` subclasses cleanly to `{detail, code}` and sets `Retry-After` on `RateLimitError`. Swagger/OpenAPI is disabled when `app_env == "production"` (`main.py:34-37`). **Gap**: No global catch-all `Exception` handler is registered in `main.py` to guarantee sanitized JSON 500 responses.
- **Auth, JWT & Sessions (`backend/app/security/jwt.py`, `auth_service.py`)**:
  - `HS256` enforced with 10s leeway, strict `alg` header check, `typ == "access"`, 15-min default TTL, and `iss`/`aud` validation.
  - Refresh tokens (`secrets.token_urlsafe(32)`, SHA-256 hashed) use `SELECT ... FOR UPDATE` atomic rotation and revoke the entire `family_id` on token reuse (`auth_service.py:213-230`).
  - `resolve_actor_from_access_token` (`auth_service.py:378-406`) re-validates live user & session status on every request, and `get_actor_context` (`dependencies.py:33-41`) blocks `must_change_password=True` outside `/auth/me`, `/auth/logout`, `/auth/change-password`.
- **Database Schema, Pooling & Roles (`backend/app/core/database.py`, `backend/migrations/`)**:
  - 7 sequential Alembic migrations (`0001_extensions` through `0007_access_approvals`) with `upgrade()` and `downgrade()`.
  - `enterpriseos_runtime` is provisioned with `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION`, `CREATE` revoked on `public`, and `SELECT, INSERT` only on `audit_logs`, `ticket_events`, and `approval_decisions`.
  - **Gap**: `create_db_engine` (`database.py:16-24`) sets `pool_size=5, max_overflow=10, pool_pre_ping=True` without explicit `pool_timeout` or asyncpg `command_timeout`.
- **Audit Logging & Notifications**:
  - `AuditService.log_event` (`audit_service.py`) stages transactional audit rows with `_REDACTED_KEYS` filtering, backed by PostgreSQL `trg_audit_logs_immutable`. **Gap**: `prev_hash`/`row_hash` columns in `models/audit.py:76-77` are not populated.
  - `NotificationService.notify_user` (`notification_service.py`) writes in-DB notifications only; no email/webhook/push transport or async delivery retry exists.

---

## 2. AI & RAG Readiness

- **LLM Provider Abstraction (`backend/app/agents/llm.py`)**:
  - `LLMProvider` Protocol exists, but `get_llm_provider` (`llm.py:234-242`) **only** supports `"mock"` (`MockLLMProvider`) and raises `LLMConfigurationError` for anything else. Ollama is **not implemented**.
  - `AgentNodes.classify_intent` (`nodes.py:123-148`) invokes `self._llm.generate(...)` and discards the result, routing via `_classify_intent_deterministic`; `generate_response_node` (`nodes.py:342-454`) formats deterministic templates rather than LLM output.
- **Embedding Provider & Retrieval Quality (`backend/app/rag/embeddings.py`)**:
  - Default `"local"` uses `DeterministicOfflineEmbedder` (384-dim `blake2b` feature hashing over n-grams)—no neural semantic understanding or synonymy.
  - `SentenceTransformerEmbedder` (`sentence-transformers/all-MiniLM-L6-v2`, `local_files_only=True`) is implemented in `embeddings.py:112-173`, but `sentence-transformers` is not installed in `pyproject.toml` and no model weights are bundled.
  - `KnowledgeChunkRepository.search_authorized_chunks` (`knowledge_repository.py:255-342`) fuses pgvector cosine similarity with PostgreSQL `plainto_tsquery` FTS via Reciprocal Rank Fusion (RRF), mitigating lexical misses.
- **Prompt Injection, Hallucination & Upload Security**:
  - Retrieved chunks are wrapped in `<document_context ... trust="untrusted">` with delimiter escaping (`rag/context.py:56-99`).
  - `validate_citations` restricts citations to authorized chunks; `synthesize_grounded_answer` enforces `min_similarity_score` (`0.25`) with `LOW_CONFIDENCE_FALLBACK_MESSAGE`.
  - **Gap**: Once a real LLM is wired in, user prompts only have length validation (`3–1000` chars in `KnowledgeQueryToolInput`, `32000` in `LLMMessage`) with no dedicated prompt-injection classifier or output-verification filter.
  - Upload validation (`rag/processor.py`, `documents.py`): enforces MIME allowlist (`application/pdf`, `text/plain`), `10 MiB` cap, PDF `%PDF-` magic bytes, encrypted-PDF rejection, TXT NUL-byte/UTF-8 check, UUID7 storage paths with `is_relative_to`, and SHA-256 deduplication.
- **ToolGateway & OPA (`backend/app/tools/gateway.py`, `registry.py`, `infrastructure/opa/`)**:
  - `_reject_forged_identity` strips/rejects forged actor fields; `StrictRequestModel` validates arguments; `AGENT_TOOL_ALLOWLIST` + OPA `tools.rego` block `access.grant`/`access.approve` and `must_change_password`/`is_service_account`.

---

## 3. Security Audit

| Control Area | Verified Status | Identified Gaps |
|---|---|---|
| **Auth & RBAC** | Argon2id (`time_cost=3, memory_cost=65536, parallelism=4`), `MIN_PASSWORD_LENGTH=12`, timing-safe dummy check, live DB session/role/dept checks. | No password complexity/breached-password check; `/auth/change-password` un-rate-limited. |
| **JWT & Sessions** | `HS256` pinned, 15m TTL, atomic `FOR UPDATE` refresh rotation, family revocation on reuse, no `localStorage` tokens. | Reactive expiry on frontend (no proactive idle/expiry timer). |
| **CORS / CSRF / XSS** | Strict origin validation (no `*`), `allow_credentials=False`, Bearer-only auth, zero `dangerouslySetInnerHTML`/`eval`. | No HTTP security headers middleware (`HSTS`, `CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`); no `HTTPSRedirectMiddleware`. |
| **SQL Injection** | Parameterized SQLAlchemy 2.0 ORM/Core queries; zero raw interpolated `text()`. | None observed. |
| **Rate Limiting** | Redis Lua sliding window, fail-closed `503` on Redis outage, `Retry-After` header, trusted-proxy-only `X-Forwarded-For`, SHA-256 email keys. | Missing on `/api/v1/assistant/*`, `/api/v1/tickets/*`, and `/api/v1/auth/change-password`. |
| **OPA & Tenant/Doc Isolation** | Fail-closed `503` on OPA timeout/transport/parse error; SQL-level `build_document_read_predicate` before vector/FTS ranking & `LIMIT`. | Single-organization assumption in some schemas; `OPAClient` opens a new `httpx.AsyncClient` per call (no connection pooling). |
| **Logs & Secrets** | `.env` gitignored; `SecretStr` in `Settings`; `validate_production_secrets` checks `CHANGE_ME` & JWT length `>= 32`. | No global `structlog` JSON/PII-redaction processor; `validate_production_secrets` does not check `LLM_API_KEY`, `REDIS_URL` TLS/auth, or JWT entropy; no Vault/KMS integration. |
| **Container Security** | Local compose binds `127.0.0.1`, sets `mem_limit`, uses required env vars without hardcoded passwords. | No `user:` non-root directive in compose, no CPU limits, no production Dockerfiles, no dependency/secret scanning CI (`pip-audit`, `npm audit`, `gitleaks`). |

---

## 4. Reliability & Scalability

- **Transaction Boundaries & Concurrency**: `ApprovalService.decide_approval` splits Tx 1 (immutable `ApprovalDecision` + `FOR UPDATE` row locks) and Tx 2 (`AccessExecutionService.execute_approved_request` + `IntegrityError` race handling on `uq_access_grants_*`).
- **Outbox / Lease Pattern (Gap)**: `OfflineMockAccessProvisioner` runs synchronously inside Tx 2 while holding `FOR UPDATE` row locks (`access_execution_service.py:103-106`, noted as `F-02`). Replacing this with a real external IdP/cloud API without an outbox + lease worker will cause long lock holds, connection-pool exhaustion, and partial-failure timeouts.
- **Unwired Background Maintenance (Gap)**:
  - `ApprovalService.reconcile_stuck_executions()` (`approval_service.py:506-564`)
  - `ApprovalService.expire_stale_approvals()` (`approval_service.py:461-504`)
  - `WorkflowService.reconcile_stale_workflows()` (`workflow_service.py:397-493`)
  - `WorkflowService.cleanup_expired_checkpoints()` (`workflow_service.py:495-532`)
  None of these are scheduled by a worker, cron, or background task.
- **Timeouts, Circuit Breakers & Shutdown**:
  - Redis (`1.0s` timeout) and OPA (`500ms` timeout) fail closed (`503`), but have **no circuit breakers** and Redis startup failure (`_redis_lifespan_failed = True`) does not auto-recover without restart.
  - `dispose_engine()` (`database.py:56-62`) is not called in `main.py` `lifespan` shutdown.
- **Observability & Load Testing (Gap)**: No `/health/ready`, no `/metrics` (Prometheus), no OpenTelemetry tracing, no Sentry/alerting, and no `k6`/`locust` load tests exist.

---

## 5. Frontend & User Experience

- **Session & Security**: Strictly in-memory tokens (`tokenManager.ts`), single-flight refresh (`apiClient.ts`), and open-redirect-sanitized `/login` redirects (`sanitizeRedirectPath`). **Gap**: No proactive idle/expiry timer; `apiRequest` does not clear tokens if a post-refresh retry still returns `401`.
- **Role Dashboards & Synthetic Data**:
  - `CommandCenterLayout.tsx:68-83` still shows `"Workspace Preview"` / `"Authenticated · Demo Data"` banner.
  - `EmployeeDashboard.tsx`, `ManagerDashboard.tsx`, and `AdminDashboard.tsx` still render synthetic `mockData.ts` KPIs, pipelines, activity feeds, and queues alongside live `useTickets` tables.
  - `AdminDashboard.tsx` duplicates the `"IT Support Overview"` block three times (`lines 169-216, 238-285, 391-438`), and `AppRoutes.tsx:198-203` still routes unimplemented nav links (`/admin/agents`, `/admin/workflows`, `/admin/audit`, `/admin/employees`, `/admin/departments`, `/admin/settings`, `/manager/activity`, `/profile`) to `PreviewSubpage`.
- **Workflows & Styling**:
  - `AssistantPage`, `MyTicketsPage`, `KnowledgeBasePage`, `AccessRequestsPage`, `ManagerApprovalsPage`, and `AdminKnowledgePage` have strong duplicate-submit guards and `idempotency_key` handling.
  - **Bugs**: `useAccessRequests` and `useApprovals` (`useApprovals.ts:94, 250`) initialize `isLoading = false`, causing a brief empty-state flash on mount; `useAssistant.ts:112` has the same `isLoadingConversations = false` initial state; `ResearchDashboardPage.tsx` uses undefined Tailwind classes `border-edge` and `hover:bg-surfaceMuted`.
- **Accessibility & Resilience**:
  - **High-impact UX gap**: `Header.tsx:163` hides the account menu (`hidden ... sm:flex`) and `Sidebar.tsx` lacks Sign Out / Change Password links—mobile users (`< 640px`) cannot sign out or change password.
  - `CreateAccessRequestModal`, `PolicyFormModal`, and `AdminKnowledgePage` archive dialog lack `Escape` key handling; no modal implements focus trapping; `index.css:72-75` omits `textarea:focus-visible`.
  - **Missing `ErrorBoundary` & Code Splitting**: Zero React error boundaries exist, and `AppRoutes.tsx` eagerly imports all 17 feature pages without `React.lazy`/`Suspense`.

---

## 6. Deployment Readiness

- **Local vs. Production**: `infrastructure/docker/docker-compose.yml` provides local-only `db` (`pgvector:0.8.0-pg16`), `redis` (`7.4-alpine`), and `opa` (`1.0.0`) bound to `127.0.0.1`. No `Dockerfile`s, `docker-compose.prod.yml`, reverse proxy, TLS termination, or `opa` healthcheck exist.
- **Backups & DR**: `scripts/` contains only `.gitkeep`. Zero automated `pg_dump`, `pg_basebackup`, WAL archiving, or restore-verification scripts exist.
- **CI/CD**: No `.github/workflows/` directory exists for automated testing, linting, OPA checks, dependency auditing (`pip-audit`/`npm audit`), or secret scanning (`gitleaks`).

---

## 7. Prioritized Remediation Backlog

### P0 — Critical Security or Data-Integrity Blockers
| ID | Finding & Evidence | Risk & Impact | Recommended Remediation | Dependencies | Suggested Verification Test |
|---|---|---|---|---|---|
| **P0-1** | **No TLS / Reverse Proxy / Security Headers** (`backend/app/main.py` lacks security headers & `HTTPSRedirectMiddleware`; no `nginx`/`traefik` config) | Bearer tokens and credentials exposed in transit without TLS; clickjacking/MIME-sniffing exposure. | Add reverse proxy (Nginx/Traefik) with TLS 1.2+, `HTTPSRedirectMiddleware` in prod, and security headers (`HSTS`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `CSP`, `Referrer-Policy`). | Prod infra / DNS | `curl -I` / integration test asserting all 5 security headers and HTTP→HTTPS redirect when `app_env=production`. |
| **P0-2** | **No Automated Database Backup or Restore Verification** (`scripts/.gitkeep` only; no WAL archiving or backup cron) | Permanent data loss of tickets, knowledge docs, approvals, and `audit_logs` on disk/volume failure. | Implement automated `pg_dump -Fc` / WAL-archiving scripts with encrypted off-host storage and scheduled restore-drill verification. | Storage bucket / Postgres config | Automated restore test into a disposable DB verifying row counts and `alembic_version`. |
| **P0-3** | **Synchronous Provisioning Inside `FOR UPDATE` Transaction** (`backend/app/services/access_execution_service.py:103-106, 260-333`) | External IdP/API latency or crash inside Tx 2 holds DB locks, exhausts pool, and risks split-brain between external grant and DB state. | Introduce transactional outbox + lease/worker pattern (`execution_pending` → async worker provisions with idempotency key → commits `AccessGrant`). | Background worker | Fault-injection test simulating crash/timeout after external call and verifying lease recovery without duplicate grants. |

### P1 — Required Before Production Deployment
| ID | Finding & Evidence | Risk & Impact | Recommended Remediation | Dependencies | Suggested Verification Test |
|---|---|---|---|---|---|
| **P1-1** | **No Production Dockerfiles or `docker-compose.prod.yml`** (`infrastructure/docker/docker-compose.yml:2`) | Cannot build/deploy immutable backend/frontend/OPA artifacts reproducibly. | Create multi-stage non-root `Dockerfile`s for `backend` and `frontend`, `docker-compose.prod.yml`, CPU+memory limits, and `opa` healthcheck. | P0-1 (reverse proxy) | `docker compose -f docker-compose.prod.yml config` + container smoke test as non-root UID. |
| **P1-2** | **Unwired Lifecycle & Reconciliation Jobs** (`ApprovalService.reconcile_stuck_executions`, `expire_stale_approvals`, `WorkflowService.reconcile_stale_workflows`, `cleanup_expired_checkpoints`) | Stuck executions, expired approvals, stale workflows, and expired LangGraph checkpoints accumulate indefinitely. | Wire a dedicated background scheduler/worker (or APScheduler/arq/cron container) to run all 4 maintenance tasks on bounded intervals. | Worker process | Integration test verifying stuck/expired records transition and >30d checkpoints purge automatically. |
| **P1-3** | **Missing Rate Limiting on High-Cost / Auth Endpoints** (`assistant.py`, `tickets.py`, `auth.py` `/change-password`) | LLM/agent prompt flooding, ticket spam, and credential-stuffing on password change. | Add Redis sliding-window rate-limit dependencies (`enforce_*_rate_limit`) to `/assistant/*`, `/tickets/*`, and `/auth/change-password`. | Redis | API tests asserting `429` + `Retry-After` on threshold breach and `503` on Redis outage. |
| **P1-4** | **Readiness Probe, Graceful DB Shutdown & Global 500 Handler** (`backend/app/main.py:21-29, 49-65`) | Load balancers route traffic when Postgres/Redis/OPA are down; DB pool leaks on shutdown; unhandled errors lack JSON envelope. | Add `/api/v1/health/ready` (checking DB, Redis, OPA), call `await dispose_engine()` in `lifespan`, and add global `Exception` handler. | None | Test `/health/ready` returning `503` when OPA/Redis is down and `200` when healthy; test sanitized 500 response. |
| **P1-5** | **Centralized Structured Logging, Metrics & Error Tracking** (mixed `structlog`/`logging`; no `/metrics` or OpenTelemetry) | Blind to latency spikes, 503 outages, and security incidents; risk of PII leakage in stdlib logs. | Configure global `structlog` JSON renderer with request-ID correlation and PII redaction, Prometheus `/metrics`, and OpenTelemetry/Sentry hooks. | None | Log-output test verifying JSON format, `request_id`, and redacted `password`/`token` fields. |
| **P1-6** | **Real LLM (Ollama) & Neural Embedding Readiness** (`llm.py:234-242` mock-only; `embeddings.py` defaults to feature hashing) | Assistant and RAG cannot serve real enterprise semantic queries in production. | Implement `OllamaLLMProvider` behind `LLMProvider` with strict timeouts and structured-output validation; bundle/mount `all-MiniLM-L6-v2` (`embedding_provider="sentence_transformers"`). | Ollama / model volume | Offline/mocked provider contract tests + RAG retrieval quality regression eval (`evals/`). |
| **P1-7** | **Production Secret Validation & CI/CD Pipeline** (`config.py:140-174`; no `.github/workflows/`) | Weak `REDIS_URL`/`LLM_API_KEY` configs accepted; regressions/vulnerable deps can merge unchecked. | Strengthen `validate_production_secrets` (Redis auth/TLS, JWT entropy); add CI workflow running `pytest`, `ruff`, `mypy`, `lint-imports`, `opa test`, `vitest`, `pip-audit`, `npm audit`, `gitleaks`. | GitHub Actions / CI | Unit test for `Settings` rejection of weak prod configs; green CI run. |
| **P1-8** | **Frontend Error Boundary & Mobile Sign-Out** (`frontend/src/` lacks `ErrorBoundary`; `Header.tsx:163` hides account menu `< 640px`) | Uncaught render error blanks the entire app; mobile users cannot sign out or change password. | Wrap `AppRoutes` in an `ErrorBoundary` with recovery UI; add Sign Out & Change Password links to `Sidebar.tsx` mobile drawer. | None | Vitest/RTL tests for `ErrorBoundary` fallback and mobile drawer Sign Out visibility. |

### P2 — Important Reliability or Quality Improvements
| ID | Finding & Evidence | Risk & Impact | Recommended Remediation | Dependencies | Suggested Verification Test |
|---|---|---|---|---|---|
| **P2-1** | **Replace Remaining Synthetic Dashboard Data & Duplicate Code** (`mockData.ts`, `CommandCenterLayout.tsx:68-83`, `AdminDashboard.tsx:169-438`, `PreviewSubpage` routes) | Users see `"Demo Data"` banners and static mock KPIs/notifications alongside live data; 3x duplicated IT ticket table in `AdminDashboard`. | Wire dashboard KPIs/queues/notifications to live APIs, remove demo banner & duplicated JSX, and implement or hide `PreviewSubpage` routes. | Backend summary endpoints (if needed) | Frontend component tests asserting zero `mockData` imports on production dashboards. |
| **P2-2** | **Frontend Loading-State Flashes, Undefined CSS & A11y** (`useApprovals.ts:94,250`, `useAssistant.ts:112`, `ResearchDashboardPage.tsx`, modals) | Brief empty-state flash on mount; broken borders/hover on Research page; missing `Escape` close & focus trap in modals; missing `textarea:focus-visible`. | Initialize `isLoading = true` before initial fetch; replace `border-edge`/`hover:bg-surfaceMuted` with `borderSubtle`/`elevated`; add `Escape` + focus trap + `textarea:focus-visible`. | None | Vitest/RTL tests for initial loading state, modal `Escape` close, and Tailwind build check. |
| **P2-3** | **HTTP Client Pooling, DB Timeouts & Circuit Breakers** (`opa_client.py` new client per call; `database.py` no `command_timeout`; Redis startup flag sticky) | Extra TLS/TCP handshakes per OPA call; hung SQL queries can tie up pool; Redis restart doesn't recover backend. | Reuse shared `httpx.AsyncClient` in `OPAClient`, set `pool_timeout`/`command_timeout`, and add Redis/OPA health recovery + circuit breaker. | None | Unit tests for OPA client reuse, DB query timeout, and Redis recovery after transient outage. |
| **P2-4** | **Audit Log Hash-Chaining (`prev_hash`/`row_hash`)** (`models/audit.py:76-77` unpopulated by `AuditService.log_event`) | Tampering by a compromised DB superuser is harder to detect cryptographically. | Populate `prev_hash`/`row_hash` in `AuditService.log_event` (serialized or per-partition chain) or document DB-trigger-only immutability. | None | Unit test verifying `row_hash` chain integrity across sequential audit events. |
| **P2-5** | **Frontend Proactive Session Expiry & Code Splitting** (`AuthContext.tsx`, `apiClient.ts`, `AppRoutes.tsx:8-26`) | Idle tabs remain visually authenticated until next API click; all 17 pages bundle eagerly on `/login`. | Add JWT `exp` / idle timer warning + clear tokens on failed retry; convert `AppRoutes.tsx` pages to `React.lazy` + `Suspense`. | None | Vitest test for idle/expiry logout and `vite build` chunk-splitting check. |
| **P2-6** | **Load & Performance Testing** (no `k6`/`locust` scripts exist) | Unknown throughput, p95 latency, and DB/OPA saturation limits under concurrent load. | Add `k6` or `locust` scripts covering login, RAG query, ticket creation, assistant chat, and approval decisions. | P1-1 / staging env | Baseline load test report meeting target p95 & error-rate SLOs. |

### P3 — Future Enhancements
| ID | Finding & Evidence | Risk & Impact | Recommended Remediation | Dependencies | Suggested Verification Test |
|---|---|---|---|---|---|
| **P3-1** | **Prompt-Injection Classifier & Output Guardrails for Live LLMs** (`rag/context.py`, `agents/nodes.py`) | Higher risk of jailbreak or indirect prompt injection once `MockLLMProvider` is replaced by Ollama/live LLMs. | Add input/output guardrail checks and schema-constrained tool-call validation around live LLM responses. | P1-6 | Adversarial prompt-injection benchmark (`evals/`) run against live Ollama adapter. |
| **P3-2** | **External Notification Transports (Email / Slack / Webhook)** (`notification_service.py` in-DB only) | Users only see notifications when logged into the web app. | Add async notification dispatcher (outbox + SMTP/webhook adapter) with retry and user preferences. | P0-3 / worker | Integration test with mock SMTP/webhook verifying delivery & retry. |
| **P3-3** | **Password Complexity & Breached-Password Check** (`security/passwords.py`) | Users can set 12-char dictionary passwords. | Add zxcvbn/entropy or HaveIBeenPwned k-anonymity check on password set/change. | None | Unit test rejecting common/breached 12-char passwords. |
| **P3-4** | **HashiCorp Vault / Cloud KMS Secrets Integration** (`core/config.py` env-file only) | Manual `.env` secret rotation across hosts. | Integrate KMS/Vault secrets provider for JWT signing keys and DB/API credentials. | Cloud/Vault infra | Startup config test loading secrets from mock secret provider. |

---

## Suggested Phase 7 Implementation Sequence

1. **Phase 7.1 — Runtime Hardening & Observability**: Security headers middleware, global 500 handler, `/health/ready`, `dispose_engine()` on shutdown, `OPAClient` connection pooling, `command_timeout`, centralized `structlog` JSON + PII redaction, Prometheus `/metrics`, and missing rate limits (`/assistant/*`, `/tickets/*`, `/auth/change-password`).
2. **Phase 7.2 — Background Workers & Outbox Provisioning**: Transactional outbox + lease worker for `AccessExecutionService`, plus scheduled execution of `reconcile_stuck_executions`, `expire_stale_approvals`, `reconcile_stale_workflows`, and `cleanup_expired_checkpoints`.
3. **Phase 7.3 — Production AI & RAG Activation**: Implement `OllamaLLMProvider`, wire `AgentNodes` to use structured LLM output safely behind `ToolGateway`/OPA, enable `SentenceTransformerEmbedder` (`all-MiniLM-L6-v2`), and re-run `evals/` benchmark comparison.
4. **Phase 7.4 — Frontend Production Polish**: Add `ErrorBoundary`, `React.lazy` code splitting, mobile Sign Out / Change Password in `Sidebar`, `useApprovals`/`useAssistant` loading fixes, `ResearchDashboardPage` CSS token fixes, modal a11y (`Escape` + focus trap), and replace remaining `mockData.ts` dashboard widgets.
5. **Phase 7.5 — Packaging, Backups, CI/CD & Load Testing**: Multi-stage non-root Dockerfiles, `docker-compose.prod.yml`, Nginx/Traefik TLS reverse proxy, automated `pg_dump`/WAL backup & restore-drill scripts, GitHub Actions CI pipeline, and `k6`/`locust` load tests.

---

## Explicit Limitations

- `.env` and `.local-demo-credentials.txt` were **not** read per audit security rules; actual local secret strength and runtime credentials were not inspected.
- No live load tests, penetration tests, or external Ollama/IdP calls were executed during this read-only audit; throughput and real LLM/IdP latency characteristics remain unmeasured.
- `SentenceTransformerEmbedder` was verified by code inspection (`backend/app/rag/embeddings.py`), not executed against downloaded model weights (per the no-model-download constraint).
