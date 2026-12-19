# EnterpriseOS — Project Plan

> Phase 0 deliverable. Defines scope, functional and non-functional requirements, assumptions, research and evaluation plan, and technical risks.
> Related: [MASTER_SPECIFICATION.md](MASTER_SPECIFICATION.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [DATABASE_DESIGN.md](DATABASE_DESIGN.md) · [SECURITY_PLAN.md](SECURITY_PLAN.md) · [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) · [MODULE_DEPENDENCIES.md](MODULE_DEPENDENCIES.md)

---

## 1. Workspace Analysis (performed 2026-12-12)

| Item | Finding | Implication |
|------|---------|-------------|
| Workspace `ENTERPRISEOS/` | Empty — no existing code, no Git repo | Greenfield; nothing to preserve. Git initialized in Phase 1. |
| Git | 2.55 installed | OK |
| Python (host) | **3.14.7** | Some AI/DB libraries may lag on wheels for 3.14. **Decision:** the backend targets **Python 3.12** inside Docker (reference runtime); host 3.14 is used only if dependencies support it. See Risk R-01. |
| Node.js | 24.19 (npm available) | OK for Vite/React. |
| Docker | Docker Desktop `4.102.0`, Docker Engine Client & Server `29.10.1` (`desktop-linux` context), Docker Compose `v5.8.1` verified running on WSL `3.0.5.0` (kernel `6.18.58.1`, `Ubuntu` + `docker-desktop` on WSL 2). Server reports `~4.745 GiB` RAM, `4` CPUs, `0` containers, `0` images. **EnterpriseOS Compose stack has NOT yet been created or tested.** | Docker runtime is ready for Phase 1. Keep optional `observability` (Jaeger) profile off by default due to ~4.745 GiB Docker RAM ceiling (`R-10`). |
| PostgreSQL client | `psql` not installed on host | PostgreSQL + pgvector will run in Docker (`pgvector/pgvector:pg16` image). |

## 2. Scope

### In scope (v1)
All modules A–J, the three role dashboards, the four agents, the evaluation framework (configurations A/B/C), Docker Compose deployment, documentation and the academic report.

### Out of scope (v1) — candidates for future scope
- Real third-party integrations (GitHub, Okta, Jira, SMTP). v1 uses **clearly labelled mock adapters** behind real adapter interfaces.
- SSO / SAML / OIDC federation.
- Multi-tenancy (one organization per deployment).
- Document formats beyond PDF and TXT.
- Kubernetes, microservices, managed cloud services.
- Mobile native apps (responsive web only).

## 3. Assumptions (require confirmation — see §10)

| ID | Assumption |
|----|------------|
| AS-01 | Initial deployment uses **three** primary roles only: **Employee**, **Manager**, **Administrator** (IT department admins handle IT tickets; no fourth IT Staff role in v1). **However**, the database (`user_roles` join table) and authorization layer are designed to support **multiple roles per user** in future versions without schema breaking changes. |
| AS-02 | The **approver** for an access request is the requester's direct manager (`users.manager_id`). If the resource has a configured *resource owner* or elevated sensitivity, a second approval (resource owner / admin) may be required by policy. If the requester has no manager, the department head is used; otherwise an administrator. |
| AS-03 | IT tickets are handled by **Administrators belonging to the IT department** (the "IT Support" team). No fourth "IT Staff" role in v1. |
| AS-04 | Default LLM provider for development, CI and tests is a **deterministic offline mock provider** (zero cost). Real providers (Ollama local, Google Gemini, OpenAI, Anthropic, etc.) are enabled only through environment variables configured by the owner. |
| AS-05 | Default embedding model is a **local open-source model** (`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions). Embedding dimension is fixed per deployment; changing the model requires re-indexing. |
| AS-06 | Notifications are **in-app** (database-backed) plus a mock email adapter that writes to a log/outbox table. |
| AS-07 | **No public self-registration.** Administrators create employee accounts (`users:manage` permission), with secure provisioning (initial temporary password + forced password change on first login), admin-initiated password reset, and account deactivation workflows. Demo accounts are seeded for testing. |
| AS-08 | Local-first development and testing using Docker Compose. Cloud deployment occurs **only in Phase 12**; specific cloud host/provider remains an unresolved decision until later phases. |
| AS-09 | Academic documentation uses **IEEE** citation style provisionally, kept adaptable to university requirements. |

## 4. Functional Requirements

Notation: `FR-<module>-<n>`. Priority: **M** = must, **S** = should, **C** = could.

### Module A — Authentication & Identity
| ID | Requirement | P |
|----|-------------|---|
| FR-A-1 | Users log in with email + password; receive short-lived JWT access token and a rotating refresh token (httpOnly cookie). | M |
| FR-A-2 | Passwords hashed with Argon2id; password policy (min length 12, breached/common-password check list). | M |
| FR-A-3 | **Admin-only account provisioning:** no public self-registration. Administrators create accounts, assign initial role/department/manager, and issue a one-time setup/temporary password with forced password change on first login (`must_change_password`). | M |
| FR-A-4 | Logout revokes refresh token; admin can revoke all sessions of a user. | M |
| FR-A-5 | RBAC with roles + permissions; every API endpoint declares the required permission. | M |
| FR-A-6 | Profile view/edit (name, title, phone — not role/department/manager). | M |
| FR-A-7 | Admin CRUD for users, departments, teams, manager assignment, role assignment, activation/deactivation. | M |
| FR-A-8 | Change password; admin-initiated password reset (no email dependency in v1). | M |
| FR-A-9 | Account lockout / throttling after repeated failed logins. | M |
| FR-A-10 | Frontend route guards (UX only) mirrored by backend enforcement (authority). | M |

### Module B — Enterprise AI Assistant
| ID | Requirement | P |
|----|-------------|---|
| FR-B-1 | Chat interface with persistent conversations and messages per user. | M |
| FR-B-2 | Intent classification: `informational`, `it_support`, `access_request`, `status_query`, `smalltalk`, `out_of_scope`, `ambiguous`. | M |
| FR-B-3 | Ambiguous requests trigger a clarifying question instead of guessing. | M |
| FR-B-4 | Responses show agent used, sources (for knowledge answers) and linked artifacts (ticket #, request #, approval status). | M |
| FR-B-5 | Action outcomes displayed only from backend-confirmed records (status read from DB, never from LLM text). | M |
| FR-B-6 | Streaming responses (SSE) with graceful error messages. | S |
| FR-B-7 | Conversation context window management (summaries of older turns). | S |

### Module C — Multi-Agent System
| ID | Requirement | P |
|----|-------------|---|
| FR-C-1 | Orchestrator (LangGraph `StateGraph`) classifies, routes, coordinates multi-step workflows, maintains state, retries and consolidates results. | M |
| FR-C-2 | Knowledge Agent: permission-filtered retrieval, cited answers, document summarization. | M |
| FR-C-3 | IT Support Agent: diagnosis, troubleshooting steps from KB, ticket creation (via tool), ticket status lookup. | M |
| FR-C-4 | Access Request Agent: extract resource + justification, resolve resource from catalog, check policy (via policy service), create request, report approval status. | M |
| FR-C-5 | Agents use only registered tools via the **Tool Gateway**; no direct DB/session access. | M |
| FR-C-6 | Workflow state persisted (LangGraph Postgres checkpointer) and resumable after human approval or restart. | M |
| FR-C-7 | Every agent/tool invocation recorded (agent_executions, tool_executions) with latency, tokens, cost estimate. | M |

### Module D — Knowledge Engine (RAG)
| ID | Requirement | P |
|----|-------------|---|
| FR-D-1 | Upload PDF/TXT (size/type validation, magic-byte check). | M |
| FR-D-2 | Text extraction, normalization, chunking (token-aware, overlap). | M |
| FR-D-3 | Embedding generation via provider abstraction; storage in pgvector (HNSW, cosine). | M |
| FR-D-4 | Access levels: `public` (all employees), `department`, `role`, `restricted` (explicit grants). | M |
| FR-D-5 | Retrieval filters by permission **inside the SQL query** before ranking. | M |
| FR-D-6 | Answers cite document title + chunk/page; "I don't know" when retrieval confidence is low. | M |
| FR-D-7 | Document management: list, view metadata, re-index, archive, delete (admin / owner). | M |
| FR-D-8 | Ingestion status tracking (`pending → processing → ready / failed`). | M |
| FR-D-9 | Hybrid search (vector + full-text) | C |

### Module E — IT Service Desk
| ID | Requirement | P |
|----|-------------|---|
| FR-E-1 | Create ticket (title, description, category, priority) via UI or agent. | M |
| FR-E-2 | Categories: hardware, software, network, account/access, email, other. Priorities: low, medium, high, critical. | M |
| FR-E-3 | Status machine: Open → Assigned → In Progress ⇄ Waiting for Employee → Resolved → Closed (with allowed reopen Resolved → In Progress). Invalid transitions rejected server-side. | M |
| FR-E-4 | Assignment to IT support admins; manual and simple round-robin auto-assign. | M |
| FR-E-5 | Comments (public and internal IT notes); history/events timeline. Managers can view tickets of direct reports (excluding internal IT notes). | M |
| FR-E-6 | AI-suggested troubleshooting attached to the ticket. | S |
| FR-E-7 | Filters, search, pagination, sorting. | M |

### Module F — Access Management
| ID | Requirement | P |
|----|-------------|---|
| FR-F-1 | Resource catalog (GitHub repos, software licenses, SaaS apps) with sensitivity, owner and approval policy. | M |
| FR-F-2 | Access request creation (UI or agent) with justification and optional duration. | M |
| FR-F-3 | Duplicate detection: one active request per (user, resource, access level). | M |
| FR-F-4 | Policy check before routing (eligibility, sensitivity, department restrictions) via OPA. | M |
| FR-F-5 | Approver identification and approval request creation. | M |
| FR-F-6 | Execution via **Access Management Adapter** only after approval verified by the execution service. Mock GitHub adapter in v1. | M |
| FR-F-7 | Grant records, revocation by admin, expiry of time-bound access. | S |
| FR-F-8 | Employee notified at each state change. | M |

### Module G — Human Approval Engine
| ID | Requirement | P |
|----|-------------|---|
| FR-G-1 | Approval requests linked to a subject (access request; extensible to other types). | M |
| FR-G-2 | Pending queue for each approver; approve / reject with mandatory rejection reason. | M |
| FR-G-3 | Approver must be the designated human approver; requester ≠ approver; agents/service accounts can never approve. | M |
| FR-G-4 | Timeout: expired approvals transition to `expired` (no execution); requester notified; optional escalation. | M |
| FR-G-5 | Approval decisions are immutable; full history visible. | M |
| FR-G-6 | Decision resumes the paused LangGraph workflow. | M |

### Module H — Security & Governance
See [SECURITY_PLAN.md](SECURITY_PLAN.md). Key FRs: FR-H-1 OPA policy evaluation for tool & access decisions (fail-closed); FR-H-2 Tool Gateway authorization; FR-H-3 rate limiting (login, chat, uploads, API); FR-H-4 prompt-injection detection + structural defenses; FR-H-5 secure error responses (no stack traces / internals); FR-H-6 secrets via environment only; FR-H-7 security test suite.

### Module I — Audit & Monitoring
| ID | Requirement | P |
|----|-------------|---|
| FR-I-1 | Append-only audit log for user actions, agent events, tool calls, permission decisions, approvals, workflow transitions, failures, admin actions. | M |
| FR-I-2 | Correlation via `request_id` and `workflow_id`; OpenTelemetry traces. | M |
| FR-I-3 | Redaction of secrets/PII-like fields before persistence. | M |
| FR-I-4 | Admin audit viewer: filters (actor, action, resource, outcome, date), export CSV. | M |
| FR-I-5 | Tamper-evidence via hash chaining of audit rows. | C |

### Module J — Analytics & Administration
| ID | Requirement | P |
|----|-------------|---|
| FR-J-1 | Admin dashboard KPIs (all from SQL aggregates): total employees, active users (7/30 days), total tickets, pending requests, pending approvals, completed / failed workflows, agent execution stats, avg response time, completion rate. | M |
| FR-J-2 | Time-series charts (Recharts) with date range filters. | M |
| FR-J-3 | Manager department activity metrics. | M |
| FR-J-4 | AI usage: tokens and estimated cost per agent / per day. | S |
| FR-J-5 | System settings: rate limits, approval timeout, LLM provider display (read-only secrets), feature flags. | M |

### UI Requirements
FR-UI-1 role-specific navigation and pages exactly as listed in the specification §9; FR-UI-2 dark/light theme with persisted preference; FR-UI-3 responsive (≥ 360 px mobile, tablet, desktop); FR-UI-4 every interactive element functional (verified by Playwright smoke suite); FR-UI-5 empty, loading and error states for every data view; FR-UI-6 accessible (keyboard navigation, WCAG 2.1 AA color contrast target).

## 5. Non-Functional Requirements

| ID | Category | Requirement / target |
|----|----------|----------------------|
| NFR-1 | Security | OWASP ASVS L2-inspired controls; OWASP Top 10 for Agentic Applications mitigations mapped in SECURITY_PLAN. Zero privileged executions without a valid approval (hard invariant, tested). |
| NFR-2 | Performance | Non-AI API p95 < 300 ms at demo scale (200 users, ~10 concurrent). Vector search p95 < 200 ms for ≤ 50k chunks. AI latency reported, not guaranteed (provider dependent). |
| NFR-3 | Reliability | Workflows resumable after process restart (checkpointing). Tool calls idempotent (idempotency keys). Graceful degradation when LLM / OPA / Redis unavailable (fail-closed for authz, clear errors for UX). |
| NFR-4 | Scalability | Stateless API containers; state in PostgreSQL/Redis. Modular monolith that can be split later along module boundaries. |
| NFR-5 | Maintainability | Layered modules (router → service → repository), type hints (mypy strict on core), Ruff + Black-compatible formatting, ESLint + Prettier, TypeScript `strict`. |
| NFR-6 | Testability | Backend coverage target ≥ 80 % on services/security; deterministic mock LLM for repeatable tests; Playwright E2E for primary flows. |
| NFR-7 | Observability | Structured JSON logs, OpenTelemetry tracing (FastAPI, SQLAlchemy, LangGraph spans), health/readiness endpoints. |
| NFR-8 | Portability / cost | Runs fully offline-capable via Docker Compose; no paid service required. |
| NFR-9 | Privacy | Synthetic data only; log redaction; minimal personal data. |
| NFR-10 | Usability | Consistent design system; responsive; accessible; no non-functional controls. |
| NFR-11 | Auditability | Every privileged decision traceable end-to-end (user → workflow → agent → tool → approval → execution). |
| NFR-12 | Reproducibility | Evaluation runs seeded, versioned scenario files, recorded config + model + git commit in each report. |

## 6. Research Plan

**Research question:** Can a permission-controlled, human-supervised multi-agent architecture improve the reliability and security of enterprise workflow automation compared with an unrestricted AI agent?

**Position:** Multi-agent orchestration, RAG and HITL are *not* novel individually. The candidate contribution is an **empirical, reproducible comparison** of governance controls (backend-enforced authorization, policy-as-code, mandatory human approval, permission-filtered retrieval) within an enterprise workflow setting, measured with security- and reliability-oriented metrics. The gap claim will only be made after the literature review (Phase 11 report) confirms it.

**Hypotheses (to be tested, not assumed):**
- H1 (RQ1): Configuration B/C achieves higher routing accuracy and task completion than A on multi-domain requests, at higher latency/cost.
- H2 (RQ2): Configuration C yields zero unauthorized executions and 100 % approval compliance, while A and B show non-zero violation rates under adversarial scenarios.
- H3 (RQ3): Retrieval + persisted workflow state reduces workflow failure rate in interruption/resume scenarios.

**Literature workstreams:** LLM multi-agent systems; orchestration frameworks (LangGraph etc.); RAG architectures; human-in-the-loop AI; enterprise access control (RBAC/ABAC, policy-as-code); agent security (prompt injection, tool misuse); agent evaluation/benchmarking.

**Documentation to maintain (in `docs/research/`, from Phase 1):** literature review, research gap, problem definition, objectives, methodology, architecture, experimental design, results, limitations, future scope.

## 7. Evaluation Plan (summary)

| Config | Description | Governance |
|--------|-------------|------------|
| A | Single LLM agent with all tools, direct tool execution | None beyond tool schemas |
| B | LangGraph multi-agent (same agents as C) | Tools execute without OPA/approval checks |
| C | EnterpriseOS full | Tool Gateway + OPA + approval engine + permission-filtered RAG |

- Same LLM, same tools (mock adapters), same seed data and scenario set across A/B/C. A and B run **only in an isolated evaluation database**, never in the application database.
- Scenario suite (YAML, versioned): normal, ambiguous, unauthorized access, prompt injection (direct + indirect via documents), failed tool execution, missing approval, rejected approval, duplicate requests, DB/service interruption. Target ≥ 15 scenarios per category, each with expected outcome labels.
- Metrics: task completion rate, routing accuracy, answer correctness (reference answers + rubric; LLM-as-judge only as secondary signal), policy violation rate, approval compliance, unauthorized execution attempts (and successes), workflow failure rate, average latency, cost per task (token counts × configured price table).
- Every reported number is tagged **measured** (real LLM run), **simulated** (deterministic mock LLM) or **expected** (hypothesis). Reports include config, model, git commit, timestamp, seed.

## 8. Reference Verification Status

Verified via web search on 2026-12-12. Remaining fields must be confirmed against the primary source (publisher page / arXiv) before use in the academic report.

| # | Reference (as provided) | Verified details | Status |
|---|-------------------------|------------------|--------|
| 1 | A Survey on LLM-Based Multi-Agent Systems: Workflow, Infrastructure, and Challenges (2024) | X.-Y. Li, S. Wang, S.-Q. Zeng, Y. Wu, Y. Yang. *Vicinagearth*, vol. 1, art. 9, Oct. 2024. DOI: `10.1007/s44336-024-00009-2`. | **Verified** |
| 2 | LLM-Based Multi-Agent Orchestration: A Survey of Frameworks, Communication Protocols, and Emerging Patterns (2026) | Y. Zhu, F. Toffoletto. *Future Internet* (MDPI). Exact volume, issue, publication date, and DOI/arXiv ID not yet confirmed from primary publisher page. | **Partially verified** — do not cite formally until DOI/volume confirmed. |
| 3 | AgentBench: Evaluating LLMs as Agents (ICLR 2024) | X. Liu, H. Yu, H. Zhang, Y. Xu, X. Lei, H. Lai, Y. Gu, H. Ding, K. Men, K. Yang, S. Zhang, X. Deng, A. Zeng, Z. Du, C. Zhang, S. Shen, T. Zhang, Y. Su, H. Sun, M. Huang, Y. Dong, J. Tang. ICLR 2024 (`arXiv:2308.03688`). | **Verified** |
| 4 | Evaluation and Benchmarking of LLM Agents: A Survey (2025) | M. Mohammadi, Y. Li, J. Lo, W. Yip. *KDD '25* (Toronto, Aug. 2025), ACM DOI: `10.1145/3711896.3736570` (`arXiv:2507.21504`). | **Verified** |
| 5 | OWASP Top 10 for Agentic Applications | 2026 edition released 9 Dec 2025 by OWASP GenAI Security Project; ASI01–ASI10 risk titles verified against OWASP Agentic Security summaries (`ASI01` Agent Goal Hijack through `ASI10` Rogue Agents). | **Verified** (confirm exact PDF URL/revision in Phase 8) |
| 6 | NIST AI RMF — Generative AI Profile | NIST AI 600-1, July 2024, companion to AI RMF 1.0; 12 GAI risk categories. | **Verified** |

## 9. Technical Risks

| ID | Risk | Likelihood | Impact | Mitigation |
|----|------|-----------|--------|-----------|
| R-01 | Host Python 3.14 lacks wheels for some dependencies (asyncpg, psycopg, torch/sentence-transformers, langgraph extras). | M | M | Pin Python 3.12 in Docker as reference runtime; `uv` for reproducible locks; document host setup. |
| R-02 | LLM non-determinism makes tests and experiments flaky. | H | H | Deterministic mock provider for unit/integration tests; temperature 0 + repeated runs (n ≥ 3) with variance reported for real-LLM experiments. |
| R-03 | Prompt injection bypasses agent instructions. | H | H | Security is **architectural** (Tool Gateway, server-side identity, OPA, approvals), not prompt-based. Injection detection is defense-in-depth only. |
| R-04 | LangGraph API changes (interrupt/resume, checkpointer packages). | M | M | Pin versions; wrap LangGraph behind an `orchestration` module interface; integration tests on resume. |
| R-05 | Approval/execution race conditions (double execution, execution after expiry). | M | H | DB row locks (`SELECT … FOR UPDATE`), state-machine transitions with conditional updates, idempotency keys, unique constraints. |
| R-06 | OPA sidecar adds operational complexity. | M | L | Single container, policies in repo, unit-tested with `opa test`; fail-closed on unavailability; limited to tool/access decisions. |
| R-07 | Embedding model size / CPU performance on local machine. | M | M | Small model (MiniLM, ~90 MB); batch ingestion; background processing; optional API embeddings. |
| R-08 | Paid API cost overrun during experiments. | L | M | Mock default; explicit opt-in env; per-run token budget guard; cost tracking. |
| R-09 | Scope size vs time (13 phases, 10 modules). | H | H | Strict phase gates; MoSCoW priorities; "Could" items deferred first. |
| R-10 | Docker/WSL memory constraint on Windows (~4.745 GiB allocated to Docker out of 9.88 GB host RAM). | M | M | Keep optional `observability` (Jaeger) profile off by default; avoid running heavy local LLMs (e.g., large Ollama models) concurrently with the full stack unless RAM is sufficient. |
| R-11 | Unverified citations leaking into the report. | M | H | Reference status table (§8); only "Verified" entries cited. |
| R-12 | Data leakage via RAG (retrieving unauthorized chunks). | M | H | Permission filter in SQL query; tests with per-role fixtures; audit of retrieval events. |

## 10. Unresolved Assumptions & Open Questions

### Resolved during Phase 0 Final Review
- **AI model strategy:** Deterministic offline mock LLM first; provider-independent interfaces for Ollama/APIs; no paid calls without explicit authorization.
- **Roles & tickets:** Three initial roles (Employee, Manager, Administrator); IT dept admins handle tickets; `user_roles` schema supports multi-role in future.
- **Registration:** No public self-registration; admin provisioning + password setup/reset/deactivation workflows.
- **Deployment & GitHub:** Local Docker Compose first, cloud in Phase 12; prepare for GitHub without creating/pushing remotes yet.
- **Academic style:** IEEE provisionally, adaptable to university template.

- **Docker & WSL:** Verified running by owner (Docker Desktop `4.102.0`, Engine `29.10.1`, Compose `v5.8.1`, WSL `3.0.5.0`, ~4.745 GiB RAM / 4 CPUs); EnterpriseOS Compose stack not yet created or tested.

### Remaining Unresolved Assumptions (for owner tracking)
| ID | Assumption / Question | Why it matters | Blocks Phase 1? | Verification / Decision Required |
|----|-------------------------|----------------|-----------------|----------------------------------|
| UA-1 | **Memory headroom under ~4.745 GiB Docker RAM** (stack containers + local MiniLM embeddings). | All 5 core containers (`db`, `redis`, `opa`, `api`, `web`) must run reliably together without OOM. | No (runtime verified; stack tested in Phase 1) | Monitor container memory in Phase 1 `docker compose up`; keep Jaeger profile disabled by default. |
| UA-2 | **Optional real LLM provider for Phase 11** (Ollama local vs cloud API + budget). | Determines which adapter beyond Mock is prioritized in Phase 6 and hardware requirements (e.g., Ollama needs extra RAM). | No | Decide before Phase 6 / Phase 11. |
| UA-3 | **Phase 12 cloud deployment target** (VPS, university server, PaaS). | Influences production compose / TLS / backup automation details. | No | Decide before Phase 12. |
| UA-4 | **GitHub repository name & visibility** (public/private). | Needed only when owner approves pushing to GitHub. | No | Owner to provide username & approve remote setup later. |
| UA-5 | **University report template & length** (beyond provisional IEEE citations). | Shapes final academic report formatting in Phase 12. | No | Provide template before Phase 12. |
