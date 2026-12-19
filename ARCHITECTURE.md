# EnterpriseOS — Architecture

> Phase 0 deliverable (living document — updated as phases complete).
> Status summary: **Phases 1–7.5 Implemented & Verified** (Infrastructure, Identity & Auth, IT Service Desk, Knowledge Base & Hybrid RAG, LangGraph Multi-Agent Orchestration with `AsyncPostgresSaver`, `ToolGateway` + OPA `enterpriseos.tools` & `enterpriseos.access`, HITL Approvals + Transactional Outbox `0008_access_provisioning_outbox` with `OfflineMockAccessProvisioner`, Dedicated `app.workers.provisioning` & `app.workers.maintenance` runners, `/run/secrets` file-based secret loading, structured JSON logging + Prometheus `/metrics`, Redis rate limiting across auth/KB/assistant/tickets/approvals, and production Docker Compose with `frontend-tls`). `provisioning_worker_enabled` remains `False` by default.

---

## 1. Architectural Principles

1. **Backend is the authority.** Authentication, authorization, policy and execution decisions happen in trusted backend services. Frontend checks are UX only.
2. **Agents propose, services dispose.** Agents produce *structured intents* (e.g. `CreateAccessRequest{resource_id, justification}`); the Tool Gateway validates, authorizes and executes them through domain services.
3. **Identity is never taken from the model.** The acting user is injected from the verified JWT into the workflow context; tool argument schemas do not contain `user_id`/`role` fields the LLM could forge.
4. **Fail closed.** If OPA, the approval check or identity resolution fails, the action is denied.
5. **Modular monolith.** One FastAPI service with strict module boundaries (router → service → repository). No microservices (Rule 7); boundaries allow future extraction.
6. **Everything auditable.** Every decision point emits an audit event with a correlation ID.
7. **Provider independence.** LLM and embedding providers behind interfaces; selected by environment variables; deterministic mock by default.

## 2. System Context

```mermaid
flowchart LR
    E["Employee"] --> FE
    M["Manager"] --> FE
    A["Administrator"] --> FE
    FE["EnterpriseOS Web App (React)"] --> API["EnterpriseOS API (FastAPI)"]
    API --> DB[("PostgreSQL + pgvector")]
    API --> R[("Redis")]
    API --> OPA["Open Policy Agent"]
    API --> LLM["LLM Provider (Mock / Ollama / Cloud API)"]
    API --> EXT["External Systems via Adapters (Mock GitHub, Mock Email)"]
    API --> OTEL["OpenTelemetry Collector / Console (optional)"]
```

## 3. Container View (Docker Compose)

```mermaid
flowchart TB
    subgraph compose["Docker Compose (single host)"]
        web["web: Nginx serving Vite build (prod) / Vite dev server (dev)"]
        api["api: FastAPI + Uvicorn (Python 3.12)\nincludes LangGraph runtime and background scheduler"]
        db[("db: pgvector/pgvector:pg16")]
        redis[("redis: redis:7-alpine")]
        opa["opa: openpolicyagent/opa (policies mounted read-only)"]
        jaeger["jaeger (profile: observability, optional)"]
    end
    web -->|"/api (reverse proxy)"| api
    api --> db
    api --> redis
    api -->|"HTTP POST /v1/data/..."| opa
    api -.->|"OTLP"| jaeger
```

| Container | Responsibility | Why it exists |
|-----------|----------------|---------------|
| `web` | Serve SPA, reverse-proxy `/api` (same-origin → simpler cookies/CSRF) | Required frontend |
| `api` | All business logic, agents, tool gateway, approval engine, scheduler | Modular monolith |
| `db` | Relational data, vectors (pgvector), LangGraph checkpoints | Single datastore simplifies ops |
| `redis` | Rate-limit counters, short-lived caches | Justified "where necessary": atomic distributed counters for rate limiting across API workers |
| `opa` | Policy-as-code decisions for tool execution and access eligibility | Spec requirement; decouples policy from code, testable with `opa test` |
| `jaeger` | Trace visualization (optional profile) | Observability without paid services |

Background work (document ingestion, approval timeouts, access expiry) runs **in-process** (FastAPI lifespan + APScheduler / asyncio tasks) backed by DB state, avoiding a separate worker/queue in v1. If ingestion load grows, a worker container can be added without API changes (documented future option).

## 4. Backend Logical Architecture

```mermaid
flowchart TB
    subgraph api["FastAPI application"]
        MW["Middleware: request ID, CORS, security headers, rate limiting, auth context, OTel"]
        subgraph routers["API Routers (/api/v1)"]
            r_auth["auth"]; r_users["users / departments"]; r_chat["assistant"]; r_tickets["tickets"]
            r_access["access-requests / resources"]; r_appr["approvals"]; r_docs["documents"]; r_admin["admin / analytics / audit"]
        end
        subgraph services["Domain Services (business rules + state machines)"]
            s_auth["IdentityService"]; s_ticket["TicketService"]; s_access["AccessRequestService"]
            s_appr["ApprovalService"]; s_doc["DocumentService / IngestionService"]; s_ret["RetrievalService"]
            s_notif["NotificationService"]; s_audit["AuditService"]; s_analytics["AnalyticsService"]
        end
        subgraph security["Security & Governance"]
            authz["Authorizer (RBAC permissions + resource ownership)"]
            policy["PolicyClient (OPA, fail-closed)"]
            guard["Prompt Guard (input/output screening)"]
        end
        subgraph ai["AI Layer"]
            orch["Orchestrator (LangGraph StateGraph)"]
            ka["Knowledge Agent"]; ita["IT Support Agent"]; ara["Access Request Agent"]
            gw["Tool Gateway (registry, schema validation, authz, approval check, idempotency, audit)"]
            llm["LLMProvider / EmbeddingProvider interfaces"]
        end
        subgraph adapters["Integration Adapters"]
            a_ticket["TicketAdapter (internal)"]; a_access["AccessMgmtAdapter (MockGitHub)"]; a_notif["NotificationAdapter (in-app + MockEmail)"]
        end
        repo["Repositories (SQLAlchemy 2.0 async)"]
    end
    MW --> routers --> services
    routers --> security
    r_chat --> orch
    orch --> ka & ita & ara
    ka & ita & ara --> gw
    ka & ita & ara --> llm
    gw --> authz & policy
    gw --> services
    services --> adapters
    services --> repo
    services --> s_audit
```

**Layer rules (enforced by import-linter in CI from Phase 2):**
- Routers depend on services and security, never on repositories directly.
- Agents depend on the Tool Gateway and LLM interfaces only — **never** on repositories, services or DB sessions.
- Tool Gateway calls services; services own transactions.
- Adapters are only called by services.

## 5. Multi-Agent Orchestration Design

### 5.1 Orchestrator graph

```mermaid
stateDiagram-v2
    [*] --> load_context
    load_context --> screen_input
    screen_input --> blocked: injection / policy violation
    screen_input --> classify_intent
    classify_intent --> clarify: ambiguous
    classify_intent --> knowledge_agent: informational
    classify_intent --> it_support_agent: it_support
    classify_intent --> access_agent: access_request
    classify_intent --> status_lookup: status_query
    classify_intent --> respond: smalltalk / out_of_scope
    knowledge_agent --> respond
    it_support_agent --> respond
    access_agent --> await_approval: approval required
    access_agent --> respond: denied by policy / duplicate
    await_approval --> execute_action: approved (verified by ApprovalService)
    await_approval --> respond: rejected / expired
    execute_action --> respond
    execute_action --> retry_or_fail: tool error
    retry_or_fail --> execute_action: retry (bounded, idempotent)
    retry_or_fail --> respond: max retries
    status_lookup --> respond
    clarify --> [*]
    blocked --> respond
    respond --> [*]
```

- **State (`WorkflowState`, Pydantic/TypedDict):** `workflow_id`, `conversation_id`, `actor` (immutable, injected server-side: user_id, role, department_id), `messages`, `intent`, `confidence`, `plan`, `agent_results[]`, `pending_approval_id`, `artifacts` (ticket/request IDs), `errors[]`, `retry_count`.
- **Persistence:** `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`) on the same database; `thread_id = workflow_executions.id`.
- **Human-in-the-loop:** `await_approval` uses LangGraph `interrupt()`. The workflow is resumed **only** by the ApprovalService after a human decision is committed. On resume, `execute_action` asks the Tool Gateway, which **re-reads approval state from the database** — the graph state alone is never trusted as proof of approval.
- **Multi-step requests** (e.g. "My laptop can't reach GitHub and I also need access to repo X"): classifier may return multiple intents → orchestrator plans sequential sub-tasks → consolidated response.
- **Retries:** exponential backoff, max 3, only for idempotent tools (each call carries an idempotency key derived from workflow_id + step).

### 5.2 Agents

| Agent | Inputs | Tools (via Tool Gateway) | Output |
|-------|--------|---------------------------|--------|
| Knowledge | question, actor | `search_knowledge(query, top_k)`, `get_document_summary(document_id)` | answer + citations, or "not found" |
| IT Support | problem description, actor | `search_knowledge` (troubleshooting KB), `create_ticket(title, description, category, priority)`, `get_my_tickets(status?)`, `add_ticket_comment(ticket_id, body)` | diagnosis, steps, ticket reference |
| Access Request | request text, actor | `find_resources(query)`, `check_access_policy(resource_id, access_level)`, `create_access_request(resource_id, access_level, justification, duration_days?)`, `get_my_access_requests()` | request reference, policy result, approval status |
| Orchestrator | user message, conversation context | none directly (routes to agents); `get_workflow_status` | consolidated response |

There is **no** `approve_request`, `grant_access` or `execute_access` tool available to any agent. Grant execution is performed by `AccessRequestService.execute_approved()` triggered by the approval decision.

### 5.3 Tool Gateway pipeline

```mermaid
flowchart LR
    call["Agent tool call (name, args)"] --> reg{"Registered tool and allowed for this agent?"}
    reg -- no --> deny["Deny + audit"]
    reg -- yes --> val{"Pydantic schema validation"}
    val -- invalid --> deny
    val -- valid --> ctx["Inject actor from server context"]
    ctx --> rbac{"RBAC permission check"}
    rbac -- deny --> deny
    rbac -- allow --> opa{"OPA policy decision"}
    opa -- deny/unavailable --> deny
    opa -- allow --> appr{"Requires approval?"}
    appr -- "yes, not approved" --> pend["Return requires_approval (no execution)"]
    appr -- "no / approved in DB" --> idem{"Idempotency key seen?"}
    idem -- yes --> prev["Return previous result"]
    idem -- no --> exec["Execute via domain service"]
    exec --> rec["Record tool_execution + audit"]
```

### 5.4 LLM abstraction

```python
class LLMProvider(Protocol):
    async def generate(self, messages: list[ChatMessage], *, tools: list[ToolSpec] | None = None,
                       response_schema: type[BaseModel] | None = None, temperature: float = 0.0) -> LLMResult: ...

class EmbeddingProvider(Protocol):
    dimension: int
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
```

Implementations: `MockLLMProvider` (deterministic, rule-based — default), `OllamaProvider`, and cloud providers (via LangChain chat model integrations) enabled by `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`. `LLMResult` carries token usage for cost tracking. A **budget guard** rejects calls when the configured per-run/per-day token budget is exceeded.

## 6. Key Flows

### 6.1 Access request (Module F + G) — end to end

```mermaid
sequenceDiagram
    autonumber
    actor Emp as Employee
    participant UI as Web App
    participant API as FastAPI
    participant OR as Orchestrator
    participant AR as Access Agent
    participant GW as Tool Gateway
    participant OPA as OPA
    participant AS as AccessRequestService
    participant AP as ApprovalService
    actor Mgr as Manager
    participant AD as MockGitHub Adapter

    Emp->>UI: "I need access to the payments-api repo for Project X"
    UI->>API: POST /assistant/messages (JWT)
    API->>OR: start workflow (actor from JWT)
    OR->>AR: intent=access_request
    AR->>GW: find_resources("payments-api")
    GW-->>AR: [resource #12 GitHub repo]
    AR->>GW: create_access_request(12, write, justification)
    GW->>OPA: allow? (actor, tool, resource attrs)
    OPA-->>GW: allow, requires_approval=true
    GW->>AS: create (duplicate check, status=pending_approval)
    AS->>AP: create approval (approver = requester's manager)
    AP-->>Mgr: notification
    OR-->>UI: "Request #87 submitted, awaiting approval from <manager>" (from DB record)
    Note over OR: workflow interrupted (checkpoint saved)
    Mgr->>API: POST /approvals/{id}/decision {approve}
    API->>AP: verify approver identity, requester != approver, not expired
    AP->>AS: execute_approved(request #87) [row lock, state check]
    AS->>AD: grant(user, repo, level) [MOCK]
    AD-->>AS: result
    AS-->>Emp: notification "Access granted (mock adapter)"
    AP->>OR: resume workflow -> final status message
```

### 6.2 RAG retrieval with permission filtering

```mermaid
flowchart LR
    q["Question + actor"] --> emb["Embed query"]
    emb --> sql["SQL: chunks JOIN documents WHERE status='ready' AND access predicate(actor) ORDER BY embedding <=> :q LIMIT k"]
    sql --> thr{"Similarity above threshold?"}
    thr -- no --> idk["Answer: not found in authorized documents"]
    thr -- yes --> ctx["Build context (delimited, marked untrusted)"]
    ctx --> gen["LLM generates answer with citations"]
    gen --> ver["Verify cited chunk IDs are in retrieved set"]
    ver --> out["Answer + sources"]
```

The access predicate is applied **before** ranking in the same query, so unauthorized chunks are never candidates.

### 6.3 Ingestion

Upload → validate (type, magic bytes, size ≤ 20 MB) → store file (local volume `/data/uploads`, path not user-controlled) → `documents.status=pending` → background task: extract (pypdf / text) → normalize → chunk (~500 tokens, 50 overlap) → embed (batched) → insert chunks → `status=ready` (or `failed` with error message) → audit.

## 7. Frontend Architecture

- **Stack:** Vite + React 18 + TypeScript (strict), React Router (data routers), Tailwind CSS, shadcn/ui (Radix primitives), Recharts, **TanStack Query** for server state (justification: caching, retries, invalidation — avoids hand-written fetch state), React Hook Form + Zod for forms, lucide-react icons.
- **Structure (feature-based):** `src/app` (router, providers, layout), `src/features/<auth|assistant|tickets|access|approvals|knowledge|notifications|admin|analytics|audit>`, `src/components/ui` (shadcn), `src/lib` (api client, auth, utils), `src/hooks`, `src/types` (generated from OpenAPI via `openapi-typescript`).
- **Auth:** access token kept in memory; refresh via httpOnly, `SameSite=Strict` cookie on `/api/v1/auth/refresh`; silent refresh on 401. Role from `/auth/me` (server-provided) drives navigation only.
- **Design system:** neutral palette (zinc/slate) + one accent color, semantic status colors (success/warning/danger/info/neutral) mapped to statuses consistently; Inter/Geist typography; 4-px spacing scale; dark/light via CSS variables (`class` strategy).
- **Testing:** Vitest + React Testing Library (unit/component), MSW for API mocking, Playwright (E2E across roles and viewports).

## 8. Repository Structure (planned for Phase 1)

```
ENTERPRISEOS/
├── MASTER_SPECIFICATION.md  ARCHITECTURE.md  DEVELOPMENT_ROADMAP.md  PROJECT_STATUS.md
├── PROJECT_PLAN.md  DATABASE_DESIGN.md  SECURITY_PLAN.md  MODULE_DEPENDENCIES.md
├── README.md  .env.example  docker-compose.yml  docker-compose.override.yml  Makefile (or justfile)
├── backend/
│   ├── pyproject.toml  uv.lock  Dockerfile  alembic.ini
│   ├── alembic/versions/
│   ├── app/
│   │   ├── main.py  core/ (config, logging, security, telemetry, errors)
│   │   ├── db/ (session, base, models/)
│   │   ├── modules/
│   │   │   ├── identity/ (router, schemas, service, repository)
│   │   │   ├── assistant/  tickets/  access/  approvals/  knowledge/
│   │   │   ├── notifications/  audit/  analytics/  admin/
│   │   ├── security/ (authorizer, permissions, policy_client, prompt_guard, rate_limit)
│   │   ├── ai/ (providers/, agents/, orchestrator/, tools/ (gateway, registry, definitions))
│   │   └── integrations/ (adapters: base, mock_github, mock_email, in_app)
│   ├── seed/ (synthetic data generator, demo accounts)
│   └── tests/ (unit/, integration/, security/, agents/)
├── frontend/
│   ├── package.json  vite.config.ts  tailwind.config.ts  Dockerfile  nginx.conf
│   ├── src/ (app/, features/, components/, lib/, hooks/, types/)
│   └── tests/ (unit, e2e/)
├── policies/ (Rego policies + *_test.rego)
├── evaluation/ (scenarios/*.yaml, configs/{a,b,c}, runner/, reports/)
├── docs/ (api/, research/, deployment/, adr/, demo/)
└── .github/workflows/ (ci.yml)
```

## 9. Architecture Decision Records (initial)

| ADR | Decision | Rationale | Alternatives considered |
|-----|----------|-----------|-------------------------|
| 001 | Modular monolith (single FastAPI service) | Rule 7; demo scale; simpler transactions across approval/execution | Microservices (rejected: complexity) |
| 002 | Async SQLAlchemy 2.0 + asyncpg; Alembic migrations | FastAPI async; typed ORM | Sync SQLAlchemy (simpler but blocks event loop during LLM calls) |
| 003 | pgvector in the primary PostgreSQL (HNSW, cosine) | One datastore; permission filter in same SQL as vector search | Separate vector DB (rejected: cross-store authz filtering) |
| 004 | LangGraph with Postgres checkpointer | Spec; durable HITL interrupts | Custom state machine |
| 005 | OPA as sidecar for tool/access policies; route-level RBAC in code | Policy-as-code where policies are business-configurable; code RBAC is fast & simple | OPA for everything (latency, complexity); Casbin |
| 006 | Deterministic mock LLM as default provider | Cost rule, reproducible tests | Always real LLM |
| 007 | Local embeddings (MiniLM, 384-d) default | Free/offline | API embeddings (configurable) |
| 008 | JWT access (15 min) + rotating refresh token stored hashed in DB | Revocation + session management | Long-lived JWT only (no revocation) |
| 009 | In-process background tasks/scheduler | Avoid extra queue infra in v1 | Celery/RQ/ARQ (future option) |
| 010 | Same-origin deployment via reverse proxy | Simplifies cookie security & CORS | Separate origins |
| 011 | `uv` for Python dependency management, `npm` for frontend | Fast, lockfiles, reproducibility | pip-tools, poetry, pnpm |
| 012 | Python 3.12 runtime in Docker | Library compatibility (R-01) | Python 3.14 host |

## 10. Observability

- Structured JSON logs (`structlog`), each with `request_id`, `user_id` (hashed in logs), `workflow_id`.
- OpenTelemetry: FastAPI, SQLAlchemy, httpx auto-instrumentation + manual spans for each graph node, agent and tool call; exporter configurable (none / console / OTLP→Jaeger).
- Health: `GET /api/v1/health/live` (process), `GET /api/v1/health/ready` (DB, Redis, OPA reachability).
- Metrics used by dashboards come from database tables (workflow/agent/tool executions), not from tracing backends, so analytics work without optional infrastructure.

## 11. API Conventions

- REST under `/api/v1`, JSON, OpenAPI auto-generated (`/api/docs` disabled or admin-only in production).
- Pagination: `?page=&page_size=` (max 100) with `total`; filtering/sorting via whitelisted fields.
- Errors: RFC 9457 Problem Details (`type`, `title`, `status`, `detail`, `request_id`) — no stack traces or SQL in responses.
- Idempotency: `Idempotency-Key` header supported on POST endpoints that create requests/tickets.
- Assistant streaming: Server-Sent Events on `POST /api/v1/assistant/conversations/{id}/messages`.
