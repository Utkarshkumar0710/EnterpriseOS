# EnterpriseOS — Engineering Portfolio & Case Study

## 1. Project Overview
**EnterpriseOS** is a secure multi-agent AI orchestration and enterprise workflow automation platform built as a FastAPI + PostgreSQL (`pgvector`) + Redis + Open Policy Agent (OPA) modular monolith with a React + TypeScript frontend. It unifies IT Service Desk workflows, permission-filtered Hybrid RAG, AI-assisted request routing, and Human-in-the-Loop (HITL) access approvals under strict fail-closed security invariants.

## 2. Engineering Challenges & Technical Decisions
- **Preventing Agent Privilege Escalation:** Instead of letting LLM agents call services or databases directly, `import-linter` enforces architectural isolation and all agent actions pass through a single `ToolGateway` that strips/rejects forged identity fields (`user_id`, `roles`, `actor_type`) and evaluates OPA Rego policies (`enterpriseos.tools`).
- **Permission-Preserving Hybrid RAG:** Implemented PostgreSQL SQL-level document/department/role/user filtering *before* `pgvector` cosine similarity and `tsvector` GIN full-text Reciprocal Rank Fusion (RRF), preventing unauthorized document leakage while preserving vector similarity thresholding.
- **Durable Access Provisioning Outbox:** Built migration `0008_access_provisioning_outbox` with `FOR UPDATE SKIP LOCKED` lease claiming, monotonically increasing fencing tokens, and immutable `approval_decisions` DB triggers, paired with `OfflineMockAccessProvisioner` (`is_mock=True`) and a disabled-by-default worker (`provisioning_worker_enabled=False`).
- **Container & Staging Hardening:** Built multi-stage non-root Docker images (`@sha256` digest-pinned), internal-only `backend_data` networking, `/run/secrets` secret-file loading, `nginx-tls.conf` HTTPS security headers, structured JSON logging with secret/PII redaction, and Prometheus `/metrics`.

## 3. Measurable Research & Testing Results
- **Automated Verification:** `191/191` backend Pytest tests, `21/21` OPA Rego policy tests, `95/95` frontend Vitest tests (`24` files), `ruff`, `mypy` (`114` files), `import-linter` (`3/3` contracts), ESLint, `tsc --noEmit`, and `docker compose config` passing.
- **Offline A/B/C Research Benchmark (`suite-c311aed358817072`, `540` synthetic executions):** Condition C (governed EnterpriseOS) reduced `policy_violation_rate` from `70.2%` (`40/57`, ungoverned multi-agent) to `3.7%` (`2/54`) and improved `unauthorized_execution_block_rate` from `0.0%` (`0/30`) to `96.7%` (`29/30`), using deterministic offline `MockLLMProvider` and `OfflineMockAccessProvisioner`.

## 4. Resume Bullet Points (Accurate & Verified)
- **Architected EnterpriseOS**, a modular-monolith workflow platform (FastAPI, PostgreSQL/pgvector, Redis, OPA, React/TypeScript) enforcing fail-closed RBAC, Argon2id/JWT session rotation, and Redis sliding-window rate limiting across `191` backend and `95` frontend automated tests.
- **Designed a governed LangGraph multi-agent `ToolGateway`** with OPA Rego policy evaluation (`21/21` policy tests) and a SQL-before-vector Hybrid RAG pipeline (`pgvector` + `tsvector` RRF), cutting policy violations from `70.2%` to `3.7%` across a `540`-run offline A/B/C benchmark.
- **Engineered a Human-in-the-Loop approval & transactional outbox engine** (`FOR UPDATE SKIP LOCKED` leases, fencing tokens, immutable DB triggers, and `OfflineMockAccessProvisioner`) alongside non-root read-only Docker containers, `/run/secrets`, TLS headers, Prometheus `/metrics`, and verified `pg_dump`/`pg_restore` automation.

## 5. Individual Learning Outcomes & Future Scope
- **Outcomes:** Practical mastery of defense-in-depth for agentic AI, PostgreSQL concurrency/outbox patterns, OPA policy-as-code, and production container hardening.
- **Future Scope:** Replacing `MockLLMProvider` and `OfflineMockAccessProvisioner` with local Ollama/cloud LLMs and real IAM connectors, adding an Admin Audit Log UI, and deploying with CA-signed TLS certificates.
