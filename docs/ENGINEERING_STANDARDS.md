# EnterpriseOS — Engineering Standards

> Established in Phase 1.1. Applies to all backend, frontend, and infrastructure code.

---

## 1. Type Hints & Static Typing
- **Backend (Python 3.12):** All functions, methods, and public module attributes must have full PEP 484 type annotations. `mypy` runs in strict mode on `app/core`, `app/security`, `app/tools`, and `app/services`. Avoid `Any` unless interfacing with untyped third-party payloads (wrap immediately in Pydantic models).
- **Frontend (TypeScript):** `strict: true` in `tsconfig.json`. No `any`; prefer `unknown` with Zod/type guards for external data. API types are generated from OpenAPI schemas.

## 2. Naming Conventions
- **Python:** `snake_case` for modules, functions, variables; `PascalCase` for classes, Pydantic schemas, SQLAlchemy models, `StrEnum`s; `UPPER_SNAKE_CASE` for constants.
- **TypeScript / React:** `PascalCase` for React components and component files (`TicketTable.tsx`); `camelCase` for hooks (`useAuth.ts`), utilities, and variables; `kebab-case` for feature folders if multi-word.
- **Database:** `snake_case`, plural table names, `<entity>_id` foreign keys, `ix_`, `uq_`, `ck_` index/constraint prefixes.

## 3. Error Handling
- Backend exposes errors using **RFC 9457 Problem Details** (`type`, `title`, `status`, `detail`, `request_id`).
- Domain exceptions (e.g., `PermissionDeniedError`, `InvalidStateTransitionError`) are raised in services and mapped to HTTP status codes in centralized FastAPI exception handlers.
- Never leak stack traces, SQL statements, file paths, or secrets in HTTP responses.

## 4. Logging
- Structured JSON logging (`structlog`) with `request_id`, hashed `user_id` (where applicable), and `workflow_id`.
- Mandatory redaction filter for `password`, `token`, `secret`, `authorization`, `api_key`, `cookie`, and `password_hash` before emission.

## 5. Configuration & Environment Variable Management
- All runtime settings are loaded through `pydantic-settings` (`backend/app/core/config.py`).
- Secrets must come from environment variables or a local `.env` (git-ignored). Never hardcode credentials, tokens, or API keys.
- `.env.example` contains placeholders only.
- Paid LLM providers are disabled by default (`LLM_PROVIDER=mock`).

## 6. Testing
- **Backend:** `pytest` + `pytest-asyncio` + `httpx.AsyncClient`. Unit tests (mocked repositories/LLM), integration tests (real PostgreSQL + pgvector + OPA), security tests (RBAC, IDOR, approval bypass, RAG leakage, prompt injection). Target ≥ 80% coverage on services and security.
- **Frontend:** `Vitest` + React Testing Library for components/hooks; `Playwright` for role-based end-to-end flows.
- Every phase must run and report actual test results before advancing.

## 7. Router → Service → Repository Separation
- **API Routers (`app/api/`):** HTTP parsing, Pydantic request/response serialization, auth dependency injection, calling services. Zero business logic or SQLAlchemy queries.
- **Services (`app/services/`):** Business rules, state machines, authorization/ownership checks, transaction boundaries, audit recording.
- **Repositories (`app/repositories/`):** SQLAlchemy 2.0 async data access only. No business rules or HTTP concepts.

## 8. Import Boundaries (enforced via `import-linter`)
- `app/api` → `app/services`, `app/schemas`, `app/security` (never `app/repositories` or `app/models` directly).
- `app/agents` & `app/workflows` → `app/tools` (Tool Gateway) and AI provider interfaces only — **never** `app/repositories`, `app/services`, `app/models`, or DB sessions directly.
- `app/services` → `app/repositories`, `app/models`, `app/security`, `app/core` (never `app/api` or `app/agents`).

## 9. Environment Compatibility Note
- Host machines may run newer Python versions (e.g., Python 3.14). The **reference backend runtime is Python 3.12** inside Docker to guarantee wheel compatibility for `asyncpg`, `pgvector`, `torch`/`sentence-transformers`, and `langgraph`.
