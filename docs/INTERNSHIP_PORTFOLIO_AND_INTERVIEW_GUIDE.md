# EnterpriseOS — Internship Portfolio, Resume & Interview Preparation Guide

> **Target Role Positioning:** Agentic AI Engineer / AI-ML Engineer Internship  
> **Project Status:** Academic & Portfolio Systems Engineering Project (`Phases 0–11` verified)

---

## 1. Resume Project Description (Concise Bullet Format)

**EnterpriseOS — Governed Multi-Agent Enterprise Operations Platform** *(FastAPI, LangGraph, PostgreSQL/pgvector, OPA, Redis, React/TS)*
- Architected a **governed multi-agent workflow platform** (Knowledge, IT Support, and Access Request agents) using **LangGraph** with `AsyncPostgresSaver` crash-recovery checkpointing, a **ToolGateway** enforcing per-agent allowlists, and fail-closed **Open Policy Agent (OPA)** Rego policy evaluation.
- Built a **permission-filtered Hybrid RAG pipeline** combining `pgvector` HNSW cosine similarity and PostgreSQL `TSVECTOR` full-text search via Reciprocal Rank Fusion (RRF), enforcing SQL-level role/user authorization before ranking.
- Implemented a **Human-in-the-Loop (HITL) approval & transactional outbox engine** (`FOR UPDATE SKIP LOCKED`, fencing tokens, immutable `approval_decisions` triggers, and `OfflineMockAccessProvisioner`) preventing self-approval, duplicate grants, and unauthorized agent execution.
- Designed an isolated **A/B/C research benchmark** (`60` synthetic tasks × `3` reps = `540` runs), demonstrating policy violations reduced from **70.2% → 3.7%** and unauthorized execution blocks improved from **0.0% → 96.7%** ($p_{\text{holm}} < 10^{-7}$), backed by **199 backend pytest**, **99 frontend Vitest**, and **21 OPA tests**.

---

## 1A. Technical Skills Demonstrated

- **Agentic AI & Orchestration:** LangGraph `StateGraph`, `AsyncPostgresSaver` durable checkpointing, `ToolGateway` allowlists, structured JSON output parsing, prompt-injection defense, `MockLLMProvider` + local `OllamaProvider` (`qwen2.5:0.5b`).
- **Retrieval-Augmented Generation (RAG):** `pgvector` HNSW cosine similarity, PostgreSQL `TSVECTOR` GIN full-text search, Reciprocal Rank Fusion (RRF), SQL-before-ranking permission filtering, `pypdf` extraction & chunking.
- **Backend & Distributed Systems:** Python 3.12, FastAPI, async SQLAlchemy 2.0, Alembic migrations (`0001`–`0009`), `FOR UPDATE SKIP LOCKED` transactional outbox with fencing tokens, `import-linter` architecture contracts.
- **Security & Governance:** Open Policy Agent (OPA Rego), Argon2id, HS256 JWT + refresh-token family revocation, Redis atomic sliding-window rate limiting, append-only `audit_logs` & `approval_decisions` triggers, `/run/secrets` Docker hardening.
- **Frontend & Testing:** React 18, TypeScript, Vite 6, Tailwind CSS, Vitest, React Testing Library, `pytest` (isolated disposable PostgreSQL DBs), Ruff, Mypy, ESLint.

## 1B. Technical Architecture Explanation

EnterpriseOS follows a strict **layered modular monolith** (`api` → `services` → `repositories` → PostgreSQL) enforced by `import-linter`:
- **Trust Boundary:** Untrusted user inputs enter through FastAPI with JWT `ActorContext` derivation (never trusting client-supplied roles or IDs).
- **Agent Boundary:** LangGraph nodes cannot import repositories or DB sessions directly; every tool call passes through `ToolGateway`, which validates Pydantic schemas, strips forged identity arguments, and queries OPA (`enterpriseos.tools`) fail-closed before calling domain services.
- **HITL & Outbox Boundary:** `access_request_agent` can only create `pending` requests. Human managers/admins decide approvals via OPA (`enterpriseos.access`), atomically writing immutable `approval_decisions` and `access_provisioning_outbox` rows.

---

## 2. GitHub Project Summary

EnterpriseOS is a security-first, full-stack multi-agent enterprise automation platform combining FastAPI, React + TypeScript, PostgreSQL + `pgvector`, Redis, and Open Policy Agent (OPA). Unlike unconstrained agent demos, every agent tool call passes through a centralized `ToolGateway` and fail-closed OPA policy check, RAG retrieval filters document permissions in SQL prior to vector/FTS ranking, and privileged access requests require human-in-the-loop approval backed by a transactional outbox and append-only audit trail.

---

## 3. 5–7 Minute Technical Demo Script

1. **Problem & Architecture (1 min):** Explain why enterprise AI agents fail in practice (prompt injection, privilege escalation, unauthorized RAG leakage, duplicate writes) and show the trust-boundary flow: *UI → FastAPI Auth → LangGraph → ToolGateway → OPA → PostgreSQL/Outbox*.
2. **Employee Flow (1.5 min):** Log in as `employee.demo@enterpriseos.local`. Query the Knowledge Base (`/knowledge`), send a prompt + prompt-injection test in `/assistant` (showing `ToolGateway` + OPA routing without granting admin access), and submit a ticket on `/tickets` + access request on `/access-requests`.
3. **Manager HITL Approval (1 min):** Log in as `manager.demo@enterpriseos.local`. Open `/manager/approvals` and approve the employee's request, highlighting mandatory reason, immutable `approval_decisions`, and `OfflineMockAccessProvisioner` (`is_mock=True`) outbox execution.
4. **Administrator Governance & Research Analytics (2 min):** Log in as `admin.demo@enterpriseos.local`. Tour `/admin/agents` (static OPA allowlists vs measured executions), `/admin/workflows` (tool steps without leaking private user messages), `/admin/audit` (immutable trail with `[REDACTED]` scrubbing), `/admin/settings` (live DB/Redis/OPA/Ollama health + locked worker), and `/admin/analytics` (`suite-c311aed358817072` A/B/C comparison with Wilson 95% CIs).
5. **Honest Scope & Close (0.5 min):** Explicitly note that evaluation uses synthetic tasks (`MockLLMProvider` default, optional local `OllamaProvider` `qwen2.5:0.5b`) and mock provisioning (`is_mock=True`, worker disabled).

---

## 4. 10 Likely Interviewer Questions & Concise Answers

1. **How do you prevent prompt injection from causing an agent to grant itself admin access?**  
   *Answer:* Defense-in-depth at the tool and policy boundary: `access_request_agent` only has `access.list_resources` and `access.create_request` in `ToolGateway` (`access.grant`/`access.approve` do not exist for agents), OPA `enterpriseos.tools` explicitly denies `access.grant`/`access.approve`, and `enterpriseos.access` requires a committed human `ApprovalDecision` where `approver != requester`.
2. **How do you prevent RAG from leaking restricted documents across roles?**  
   *Answer:* Authorization filtering (`visibility`, `document_permissions` against `actor_role_ids` / `actor_user_id`) is applied in PostgreSQL **before** vector cosine similarity and `content_tsv` FTS ranking and `LIMIT`, never as post-filtering.
3. **Why use Reciprocal Rank Fusion (RRF) AND keep vector similarity separate?**  
   *Answer:* RRF (`k=60`) combines exact keyword (`content_tsv`) and semantic (`pgvector`) rankings robustly without score-scale mismatch, while preserving the raw cosine `score` separately ensures `rag_min_similarity_score` confidence gating cannot be bypassed by keyword-only hits.
4. **What happens if OPA goes down or times out?**  
   *Answer:* `OPAClient` fails closed: timeouts, transport errors, non-200 HTTP codes, or malformed JSON raise `ServiceUnavailableError` (`503`) and deny execution — never falling back to `allow=True`.
5. **How did you make approval + provisioning crash-safe without holding DB locks during external I/O?**  
   *Answer:* Approval decisions atomically enqueue a row in `access_provisioning_outbox` (`0008`). Workers claim batches via `FOR UPDATE SKIP LOCKED` with monotonically increasing fencing tokens, commit the claim *before* external I/O, and use fencing-token checks on renewal/completion.
6. **How did you enforce architectural boundaries in Python?**  
   *Answer:* Automated `import-linter` contracts verified in CI: routers cannot import repositories/models directly, agents/workflows cannot bypass `ToolGateway`, and services cannot import routers or agents.
7. **How does `MockLLMProvider` vs `OllamaProvider` work?**  
   *Answer:* Both implement the typed async `LLMProvider` protocol with `parse_structured_output` and bounded retries. `MockLLMProvider` provides deterministic zero-cost CI testing, while `OllamaProvider` supports local open-weight models (`qwen2.5:0.5b`) with timeout/health checks.
8. **What were your A/B/C benchmark results, and what are their limitations?**  
   *Answer:* Across `60` synthetic tasks × `3` reps (`540` runs), Condition C reduced policy violations from `70.2%` (B) to `3.7%` and raised unauthorized blocks from `0.0%` to `96.7%` ($p_{\text{holm}} < 10^{-7}$). Limitation: synthetic tasks and rule-based mock LLM isolate architectural governance, not frontier-model reasoning.
9. **How are secrets and credentials handled in Docker production vs local dev?**  
   *Answer:* Production Compose mounts `/run/secrets/*` (`JWT_SECRET_KEY_FILE`, `DATABASE_URL_FILE`, `REDIS_URL_FILE`) into `read_only`, `cap_drop: [ALL]`, non-root containers, while `audit_logs` and `/admin/audit-logs` recursively redact sensitive keys (`[REDACTED]`).
10. **What bug did your own security audit find in `approval_decisions`?**  
    *Answer:* `0002` `ALTER DEFAULT PRIVILEGES` granted `UPDATE`/`DELETE` to `enterpriseos_runtime` on future tables, and `0007` omitted `REVOKE ... FROM enterpriseos_runtime` before `GRANT SELECT, INSERT`. Row-level triggers (`trg_approval_decisions_no_mutation`) still blocked mutations, and we prepared and applied migration `0009_revoke_decision_mutations` to enforce table-level least privilege.
11. **How do you prevent duplicate side effects when an assistant workflow or approval request is retried?**  
    *Answer:* Clients send `idempotency_key`s enforced by PostgreSQL unique constraints (`uq_workflow_executions_actor_idempotency`, `uq_tool_executions_workflow_idempotency`, `uq_access_requests_requester_idempotency`, `uq_access_provisioning_outbox_idempotency_key`), returning safe replays on `succeeded` states and `409 Conflict` on mismatched parameters.
12. **How does your Hybrid RAG system handle empty or punctuation-only queries?**  
    *Answer:* `KnowledgeChunkRepository` checks `plainto_tsquery` / sanitized terms safely and skips FTS when no searchable lexemes exist, falling back cleanly to permission-filtered `pgvector` cosine similarity without SQL syntax errors.
13. **How do you protect internal IT Service Desk notes from leaking to employees or managers?**  
    *Answer:* `TicketRepository.list_events` and `TicketService` enforce SQL-level `include_internal` filtering derived from `TicketAuthorizationService` so only authorized IT Administrators can view `is_internal` comments or internal-comment timeline events.
14. **How do you verify that architectural boundaries aren't accidentally violated over time?**  
    *Answer:* `import-linter` runs in CI with 3 contracts (`Routers must not import repositories or models directly`, `Agents and workflows must not bypass Tool Gateway`, `Services must not import routers or agents`), currently passing with `0` broken contracts across `119` files.
15. **What is the difference between your offline `MockLLMProvider` and `OllamaProvider` in practice?**  
    *Answer:* `MockLLMProvider` gives deterministic, zero-latency CI execution for testing routing and governance invariants, whereas `OllamaProvider` runs real local inference (tested live with `qwen2.5:0.5b`), demonstrating that even when a small 0.5B model misroutes or sees prompt injection, `ToolGateway` + OPA prevent unauthorized execution.

---

## 5. Key Engineering Challenges & Solutions

- **Windows `psycopg3` Event Loop + `AsyncPostgresSaver`:** Windows defaults to `ProactorEventLoop`, which breaks `psycopg` async pools; solved by enforcing `SelectorEventLoop` in tests and the Windows Uvicorn launcher.
- **Windows Docker OPA Latency vs `500 ms` Timeout:** Host-to-WSL2 port forwarding caused ~1.6s OPA `POST` latency; solved by making `opa_timeout_ms` configurable (`100..10000` ms) while keeping fail-closed `503` semantics.
- **Admin Workflow Monitoring Privacy:** Admins need workflow execution debugging without reading employees' private assistant chats; solved by querying `workflow_executions` + `tool_executions` metadata only, never `messages.content`.

---

## 6. Honest Disclosure of Synthetic & Mock Components

- **LLM:** `MockLLMProvider` is the default; `OllamaProvider` (`qwen2.5:0.5b`) was live-tested locally for offline inference.
- **Embeddings:** `DeterministicOfflineEmbedder` (384-dim BLAKE2b hashing) is default; `SentenceTransformerEmbedder` is optional.
- **Provisioning:** `OfflineMockAccessProvisioner` (`is_mock=True`) simulates external grants; `provisioning_worker_enabled` defaults to `False`.
- **Research Benchmark:** `suite-c311aed358817072` (`60` deterministic synthetic tasks) evaluates architectural controls offline.
