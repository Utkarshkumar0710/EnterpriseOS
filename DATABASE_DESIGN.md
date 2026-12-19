# EnterpriseOS — Database Design

> Phase 0 deliverable. PostgreSQL 16 + pgvector. All schema changes via Alembic migrations (never `create_all` outside tests).
> Status: **Phases 1–7.5 Implemented (`0001`–`0008` verified in isolated staging)** (`0001_extensions`, `0002_identity_org`, `0003_tickets_notifications`, `0004_knowledge`, `0005_workflows_agents`, `0006_langgraph_checkpoints`, `0007_access_approvals`, and `0008_access_provisioning_outbox` adding `access_provisioning_outbox` with `FOR UPDATE SKIP LOCKED` lease/fencing columns, dead-letter/retry constraints, and `enterpriseos_runtime` grants). Backup/restore verified via `scripts/db_backup.py` & `scripts/db_restore.py`.

---

## 1. Conventions

| Topic | Convention |
|-------|-----------|
| Primary keys | `id UUID` (UUIDv7 generated in app for index locality; `gen_random_uuid()` fallback). Human-friendly sequential numbers where users quote them (`ticket_number`, `request_number`) via `BIGINT GENERATED ALWAYS AS IDENTITY`. |
| Timestamps | `created_at`, `updated_at` as `TIMESTAMPTZ NOT NULL DEFAULT now()`; `updated_at` maintained by SQLAlchemy `onupdate`. UTC everywhere. |
| Status fields | PostgreSQL `TEXT` + `CHECK (status IN (...))` constraints (easier to migrate than native ENUM types), mirrored by Python `StrEnum`. |
| Soft delete | Users, departments, teams, documents, resources: `is_active` / `archived_at` instead of hard delete (audit references must remain valid). |
| Deletion rules | `ON DELETE RESTRICT` by default; `CASCADE` only for pure child rows (chunks, comments, messages, role_permissions); `SET NULL` for optional references (assignee, manager). |
| Naming | snake_case, plural table names, FK `<entity>_id`, indexes `ix_<table>_<cols>`, uniques `uq_...`, checks `ck_...`. |
| JSON | `JSONB` only for genuinely schemaless data (metadata, redacted tool args, policy input snapshots). |
| Audit immutability | `audit_logs` and `approval_decisions`: application DB role has `INSERT, SELECT` only (no `UPDATE/DELETE`) — enforced by grants in migration + trigger guard. |

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    ROLES ||--o{ ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : included_in
    ROLES ||--o{ USER_ROLES : assigned_via
    USERS ||--o{ USER_ROLES : holds
    USERS |o--o{ USERS : manages
    DEPARTMENTS ||--o{ TEAMS : contains
    USERS ||--o{ USER_DEPARTMENTS : member
    DEPARTMENTS ||--o{ USER_DEPARTMENTS : has
    TEAMS |o--o{ USER_DEPARTMENTS : in_team
    USERS |o--o{ DEPARTMENTS : heads
    USERS ||--o{ USER_SESSIONS : has

    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ WORKFLOW_EXECUTIONS : triggers

    USERS ||--o{ DOCUMENTS : uploads
    DEPARTMENTS |o--o{ DOCUMENTS : scoped_to
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : split_into
    DOCUMENTS ||--o{ DOCUMENT_PERMISSIONS : restricted_by
    COMPANY_POLICIES |o--o| DOCUMENTS : published_as

    USERS ||--o{ SUPPORT_TICKETS : requests
    USERS |o--o{ SUPPORT_TICKETS : assigned_to
    SUPPORT_TICKETS ||--o{ TICKET_COMMENTS : has
    SUPPORT_TICKETS ||--o{ TICKET_EVENTS : history

    RESOURCES ||--o{ ACCESS_REQUESTS : requested
    USERS ||--o{ ACCESS_REQUESTS : submits
    ACCESS_REQUESTS ||--o{ APPROVAL_REQUESTS : requires
    USERS ||--o{ APPROVAL_REQUESTS : approver
    APPROVAL_REQUESTS ||--o| APPROVAL_DECISIONS : decided_by
    ACCESS_REQUESTS ||--o| ACCESS_GRANTS : results_in
    INTEGRATION_CONFIGURATIONS ||--o{ RESOURCES : provisioned_by

    WORKFLOW_EXECUTIONS ||--o{ AGENT_EXECUTIONS : runs
    AGENT_EXECUTIONS ||--o{ TOOL_EXECUTIONS : calls
    TOOL_EXECUTIONS |o--o| APPROVAL_REQUESTS : gated_by

    USERS ||--o{ NOTIFICATIONS : receives
    USERS |o--o{ AUDIT_LOGS : actor
```

## 3. Table Specifications

Columns abbreviated: `PK` primary key, `FK→` foreign key (deletion rule), `NN` not null, `U` unique.

### 3.1 Identity & organization (Module A)

**roles** — `id PK`, `name U NN` (`employee`,`manager`,`admin`), `description`, timestamps.

**permissions** — `id PK`, `code U NN` (e.g. `tickets:read_own`, `tickets:manage`, `approvals:decide`, `audit:read`, `documents:manage`), `description`.

**role_permissions** — `role_id FK→roles (CASCADE)`, `permission_id FK→permissions (CASCADE)`; PK(`role_id`,`permission_id`).

**users**
| Column | Type | Notes |
|--------|------|-------|
| id | UUID PK | |
| employee_code | TEXT U NN | e.g. `EMP-0042` (synthetic) |
| email | CITEXT U NN | |
| password_hash | TEXT NN | Argon2id; never selected by default in ORM queries/serializers |
| full_name | TEXT NN | |
| job_title | TEXT | |
| manager_id | FK→users (SET NULL) | approver chain; `CHECK (manager_id <> id)` |
| is_active | BOOL NN default true | soft delete / deactivate |
| is_service_account | BOOL NN default false | agents/system actors; **cannot** hold `approvals:decide` |
| failed_login_count | INT NN default 0 | lockout |
| locked_until | TIMESTAMPTZ | |
| last_login_at | TIMESTAMPTZ | "active users" metric |
| password_changed_at | TIMESTAMPTZ | |
| must_change_password | BOOL NN default true | forced password setup on first login (admin-provisioned) |
| deactivated_at | TIMESTAMPTZ | audit timestamp for deactivation |
| deactivated_by | FK→users (SET NULL) | admin who deactivated |
| timestamps | | |
Indexes: `ix_users_manager_id`, `ix_users_last_login_at`.

**user_roles** (supports multiple roles per user in future; v1 enforces 1 primary role per user in service layer)
| Column | Type | Notes |
|--------|------|-------|
| user_id | FK→users (CASCADE) NN | composite PK (`user_id`, `role_id`) |
| role_id | FK→roles (RESTRICT) NN | |
| is_primary | BOOL NN default true | |
| assigned_by | FK→users (SET NULL) | admin who assigned |
| assigned_at | TIMESTAMPTZ NN default now() | |
Indexes: `ix_user_roles_role_id`.

**departments** — `id PK`, `name U NN`, `code U NN`, `head_user_id FK→users (SET NULL)`, `is_active`, timestamps.

**teams** — `id PK`, `department_id FK→departments (RESTRICT) NN`, `name NN`, `is_active`, timestamps; `U(department_id, name)`.

**user_departments** — `id PK`, `user_id FK→users (CASCADE) NN`, `department_id FK→departments (RESTRICT) NN`, `team_id FK→teams (SET NULL)`, `is_primary BOOL NN`, `joined_at`; `U(user_id, department_id)`; partial unique index `uq_user_primary_department ON (user_id) WHERE is_primary` (exactly one primary department, enforced in service + index).

**user_sessions** (supports session management, FR-A-4) — `id PK`, `user_id FK→users (CASCADE) NN`, `refresh_token_hash TEXT U NN` (SHA-256), `family_id UUID NN` (rotation/reuse detection), `user_agent`, `ip_address INET`, `expires_at NN`, `revoked_at`, `replaced_by_id FK→user_sessions (SET NULL)`, `created_at`. Index `ix_user_sessions_user_id`, `ix_user_sessions_family_id`.

### 3.2 Assistant (Module B)

**conversations** — `id PK`, `user_id FK→users (CASCADE) NN`, `title`, `summary` (rolling context summary), `archived_at`, timestamps. Index `(user_id, updated_at DESC)`.

**messages** — `id PK`, `conversation_id FK→conversations (CASCADE) NN`, `role CHECK IN ('user','assistant','system','tool')`, `content TEXT NN`, `intent`, `agent_name`, `workflow_execution_id FK→workflow_executions (SET NULL)`, `citations JSONB` (list of `{document_id, chunk_id, title}`), `token_count INT`, `created_at`. Index `(conversation_id, created_at)`.

### 3.3 Knowledge (Module D)

**documents**
| Column | Type | Notes |
|--------|------|-------|
| id | UUID PK | |
| title | TEXT NN | |
| description | TEXT | |
| file_name | TEXT NN | original name (display only) |
| storage_path | TEXT NN U | server-generated path |
| mime_type | TEXT NN CHECK IN ('application/pdf','text/plain') | |
| size_bytes | BIGINT NN CHECK > 0 | |
| sha256 | TEXT NN | duplicate detection; `U(sha256)` among active docs |
| access_level | TEXT NN CHECK IN ('public','department','role','restricted') | |
| department_id | FK→departments (RESTRICT) | required when `access_level='department'` (CHECK) |
| uploaded_by | FK→users (RESTRICT) NN | |
| status | TEXT NN CHECK IN ('pending','processing','ready','failed','archived') | |
| error_message | TEXT | |
| page_count / chunk_count | INT | |
| embedding_model | TEXT | model used, for re-index detection |
| archived_at | TIMESTAMPTZ | |
| timestamps | | |
Indexes: `(status)`, `(access_level, department_id)`.

**document_permissions** (for `role` and `restricted` levels) — `id PK`, `document_id FK→documents (CASCADE) NN`, `principal_type CHECK IN ('user','role','department')`, `user_id FK→users (CASCADE)`, `role_id FK→roles (CASCADE)`, `department_id FK→departments (CASCADE)`; CHECK exactly one principal column non-null matching `principal_type`; unique per (document, principal).

**document_chunks** — `id PK`, `document_id FK→documents (CASCADE) NN`, `chunk_index INT NN`, `content TEXT NN`, `page_number INT`, `token_count INT NN`, `embedding VECTOR(384) NN`, `content_tsv TSVECTOR GENERATED` (optional hybrid search), `created_at`; `U(document_id, chunk_index)`; **HNSW index** `USING hnsw (embedding vector_cosine_ops)`; GIN on `content_tsv`; btree `(document_id)`.

> Access predicate (applied in the retrieval SQL, never in Python post-filtering):
> `d.status='ready' AND (d.access_level='public' OR (d.access_level='department' AND d.department_id = ANY(:actor_department_ids)) OR EXISTS(SELECT 1 FROM document_permissions p WHERE p.document_id=d.id AND (p.user_id=:actor_id OR p.role_id = ANY(:actor_role_ids) OR p.department_id = ANY(:actor_department_ids))))` — admins with `documents:read_all` bypass via explicit branch.

**company_policies** — `id PK`, `code U NN` (e.g. `POL-ACCESS-001`), `title NN`, `category CHECK IN ('access','it','hr','security','finance','general')`, `body TEXT NN` (markdown), `version INT NN default 1`, `is_active BOOL`, `effective_from DATE`, `document_id FK→documents (SET NULL)` (published into the KB for RAG), `owner_id FK→users (SET NULL)`, `updated_by FK→users (SET NULL)`, timestamps. Machine-enforceable rules live in OPA (Rego) data; `company_policies` is the human-readable source shown in UI and RAG. A policy edit audit trail is kept via `audit_logs`.

### 3.4 IT Service Desk (Module E)

**support_tickets**
| Column | Type | Notes |
|--------|------|-------|
| id | UUID PK | |
| ticket_number | BIGINT IDENTITY U | displayed as `IT-1042` |
| requester_id | FK→users (RESTRICT) NN | |
| assignee_id | FK→users (SET NULL) | must be IT support admin (service-enforced) |
| title | TEXT NN CHECK length 5..200 | |
| description | TEXT NN | |
| category | TEXT NN CHECK IN ('hardware','software','network','account_access','email','other') | |
| priority | TEXT NN CHECK IN ('low','medium','high','critical') | |
| status | TEXT NN CHECK IN ('open','assigned','in_progress','waiting_for_employee','resolved','closed') | |
| source | TEXT NN CHECK IN ('web','assistant') | |
| ai_suggestion | TEXT | AI troubleshooting summary |
| workflow_execution_id | FK→workflow_executions (SET NULL) | |
| idempotency_key | TEXT U | |
| resolved_at / closed_at | TIMESTAMPTZ | |
| timestamps | | |
Indexes: `(requester_id, status)`, `(assignee_id, status)`, `(status, priority, created_at)`.

**ticket_comments** — `id PK`, `ticket_id FK→support_tickets (CASCADE) NN`, `author_id FK→users (RESTRICT) NN`, `body TEXT NN`, `is_internal BOOL NN default false` (hidden from employees), `created_at`. Index `(ticket_id, created_at)`.

**ticket_events** (history) — `id PK`, `ticket_id FK→support_tickets (CASCADE) NN`, `actor_id FK→users (SET NULL)`, `event_type CHECK IN ('created','status_changed','assigned','priority_changed','commented','ai_suggested')`, `from_value`, `to_value`, `created_at`.

### 3.5 Access management & approvals (Modules F, G)

**integration_configurations** — `id PK`, `name U NN`, `adapter_type CHECK IN ('github','software_license','email','ticketing')`, `is_mock BOOL NN default true` (displayed in UI as "MOCK"), `is_enabled BOOL`, `config JSONB NN default '{}'` (non-secret settings only), `secret_ref TEXT` (name of env var / secret — never the secret), `last_health_status`, `last_checked_at`, timestamps.

**resources** (catalog of grantable items) — `id PK`, `name NN`, `resource_type CHECK IN ('github_repository','software','saas_application','shared_drive')`, `external_ref TEXT` (e.g. `org/payments-api`), `description`, `sensitivity CHECK IN ('low','medium','high','critical')`, `allowed_access_levels TEXT[] NN` (e.g. `{read,write,admin}`), `owner_id FK→users (SET NULL)`, `department_id FK→departments (SET NULL)`, `integration_id FK→integration_configurations (RESTRICT)`, `requires_approval BOOL NN default true`, `max_duration_days INT`, `is_active`, timestamps; `U(resource_type, external_ref)`.

**access_requests**
| Column | Type | Notes |
|--------|------|-------|
| id | UUID PK | |
| request_number | BIGINT IDENTITY U | displayed as `AR-0087` |
| requester_id | FK→users (RESTRICT) NN | always from JWT, never from LLM |
| resource_id | FK→resources (RESTRICT) NN | |
| access_level | TEXT NN | validated ∈ resource.allowed_access_levels |
| justification | TEXT NN CHECK length ≥ 10 | |
| duration_days | INT CHECK > 0 | |
| status | TEXT NN CHECK IN ('draft','policy_denied','pending_approval','approved','rejected','expired','executing','completed','failed','cancelled','revoked') | |
| policy_decision | JSONB | OPA result snapshot (allow, reasons, policy version) |
| source | TEXT CHECK IN ('web','assistant') | |
| workflow_execution_id | FK→workflow_executions (SET NULL) | |
| idempotency_key | TEXT U | |
| execution_result | JSONB | adapter response (redacted) |
| submitted_at / decided_at / executed_at | TIMESTAMPTZ | |
| timestamps | | |
Duplicate rule: partial unique index `uq_access_active ON (requester_id, resource_id, access_level) WHERE status IN ('pending_approval','approved','executing')`.
Indexes: `(requester_id, status)`, `(status, created_at)`.

**access_grants** (execution outcome; enables revocation/expiry, FR-F-7) — `id PK`, `access_request_id FK→access_requests (RESTRICT) U NN`, `user_id FK→users (RESTRICT) NN`, `resource_id FK→resources (RESTRICT) NN`, `access_level NN`, `granted_at NN`, `expires_at`, `revoked_at`, `revoked_by FK→users (SET NULL)`, `external_grant_id TEXT`, `is_mock BOOL NN`.

**approval_requests**
| Column | Type | Notes |
|--------|------|-------|
| id | UUID PK | |
| subject_type | TEXT NN CHECK IN ('access_request') | extensible |
| access_request_id | FK→access_requests (RESTRICT) | NOT NULL when subject_type='access_request' (CHECK) |
| requested_by | FK→users (RESTRICT) NN | the human requester |
| approver_id | FK→users (RESTRICT) NN | `CHECK (approver_id <> requested_by)` |
| approval_step | SMALLINT NN default 1 | multi-level approvals |
| resolution_rule | TEXT NN default 'direct_manager' | `direct_manager`, `department_head`, `admin_fallback`, `resource_owner` |
| status | TEXT NN CHECK IN ('pending','approved','rejected','expired','cancelled') | |
| expires_at | TIMESTAMPTZ NN | timeout handling |
| workflow_execution_id | FK→workflow_executions (SET NULL) | resume target |
| timestamps | | |
Indexes: `(approver_id, status, created_at)` (pending queue), `(status, expires_at)` (timeout sweeper); `U(access_request_id, approval_step)`.
*Approver resolution & escalation:* (1) `users.manager_id` (if active and ≠ requester); (2) fallback to `departments.head_user_id` of requester's primary department (if active and ≠ requester); (3) fallback to an active non-requester `admin`. If a pending approval passes `expires_at`, the timeout sweeper marks it `expired` (and `access_requests.status = 'expired'`), notifies the requester, and **never** auto-approves or executes.

**approval_decisions** (immutable) — `id PK`, `approval_request_id FK→approval_requests (RESTRICT) U NN` (one decision per request), `decided_by FK→users (RESTRICT) NN`, `decision CHECK IN ('approved','rejected')`, `reason TEXT` with `CHECK (decision <> 'rejected' OR length(trim(reason)) >= 5)`, `decided_at NN`, `ip_address INET`, `user_agent`. Trigger: rejects insert if `decided_by` ≠ approval's `approver_id`, if `decided_by` = `requested_by`, or if decider is a service account (defense in depth behind the service check).

### 3.6 Workflow & agent tracking (Modules C, I, J)

**workflow_executions** — `id PK` (= LangGraph `thread_id`), `conversation_id FK→conversations (SET NULL)`, `initiated_by FK→users (RESTRICT) NN`, `workflow_type CHECK IN ('chat','it_support','access_request','knowledge_query','evaluation')`, `intent`, `status CHECK IN ('running','waiting_approval','completed','failed','cancelled','blocked')`, `current_node TEXT`, `error_code`, `error_message` (sanitized), `retry_count INT NN default 0`, `started_at NN`, `completed_at`, `duration_ms INT`, `config_label TEXT` (A/B/C for evaluation runs), timestamps. Indexes: `(status, started_at)`, `(initiated_by, started_at DESC)`.

**agent_executions** — `id PK`, `workflow_execution_id FK→workflow_executions (CASCADE) NN`, `agent_name CHECK IN ('orchestrator','knowledge','it_support','access_request','single_agent')`, `status CHECK IN ('running','succeeded','failed')`, `input_summary TEXT` (redacted, truncated), `output_summary TEXT`, `llm_provider`, `llm_model`, `prompt_tokens INT`, `completion_tokens INT`, `estimated_cost_usd NUMERIC(10,6)`, `latency_ms INT`, `error_message`, `started_at`, `completed_at`. Indexes: `(agent_name, started_at)`, `(workflow_execution_id)`.

**tool_executions** — `id PK`, `agent_execution_id FK→agent_executions (CASCADE) NN`, `tool_name TEXT NN`, `arguments JSONB` (validated + redacted), `authorization_decision CHECK IN ('allowed','denied','requires_approval')`, `decision_reason TEXT`, `policy_decision JSONB`, `approval_request_id FK→approval_requests (SET NULL)`, `idempotency_key TEXT U`, `status CHECK IN ('pending','succeeded','failed','denied','skipped')`, `result_summary JSONB`, `error_message`, `latency_ms`, `attempt INT NN default 1`, `created_at`. Indexes: `(tool_name, created_at)`, `(authorization_decision)`.

> LangGraph checkpoint tables (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`, `checkpoint_migrations`) are created by `AsyncPostgresSaver.setup()` and are excluded from Alembic autogenerate.

### 3.7 Audit & notifications (Module I)

**audit_logs** (append-only)
| Column | Type | Notes |
|--------|------|-------|
| id | BIGINT IDENTITY PK | ordered, efficient for range scans |
| occurred_at | TIMESTAMPTZ NN default now() | |
| actor_type | TEXT NN CHECK IN ('user','agent','system') | |
| actor_user_id | FK→users (RESTRICT) | null for system |
| actor_agent | TEXT | agent name when actor_type='agent' (always plus the user on whose behalf) |
| on_behalf_of_user_id | FK→users (RESTRICT) | |
| action | TEXT NN | dotted verb, e.g. `auth.login`, `access_request.created`, `approval.decided`, `tool.denied`, `policy.evaluated` |
| category | TEXT NN CHECK IN ('auth','user_action','agent','tool','permission','approval','workflow','admin','security','system') | |
| resource_type / resource_id | TEXT | |
| outcome | TEXT NN CHECK IN ('success','failure','denied') | |
| request_id | TEXT | correlation |
| workflow_execution_id | UUID | (no FK — logs survive) |
| ip_address | INET | |
| details | JSONB | redacted |
| prev_hash / row_hash | TEXT | optional hash chain (FR-I-5) |
Indexes: BRIN on `occurred_at`; btree `(actor_user_id, occurred_at)`, `(action)`, `(category, outcome)`, `(resource_type, resource_id)`.

**notifications** — `id PK`, `user_id FK→users (CASCADE) NN`, `type CHECK IN ('approval_requested','approval_decided','access_granted','access_failed','ticket_updated','ticket_comment','system')`, `title NN`, `body`, `link TEXT` (relative app path only), `is_read BOOL NN default false`, `read_at`, `channel CHECK IN ('in_app','email_mock')`, `created_at`. Index `(user_id, is_read, created_at DESC)`.

**system_settings** — `key TEXT PK`, `value JSONB NN`, `updated_by FK→users (SET NULL)`, `updated_at` (approval timeout hours, rate limits, feature flags; secrets excluded).

## 4. Key State Machines (enforced in services, constrained in DB)

**Ticket:** `open → assigned → in_progress ⇄ waiting_for_employee`; `in_progress → resolved → closed`; `resolved → in_progress` (reopen); `open|assigned → closed` (admin cancel with comment).

**Access request:** `draft → policy_denied` | `draft → pending_approval → approved → executing → completed | failed`; `pending_approval → rejected | expired | cancelled`; `completed → revoked`. Transition to `executing` uses `UPDATE … SET status='executing' WHERE id=:id AND status='approved'` (compare-and-set) to guarantee single execution.

**Approval:** `pending → approved | rejected | expired | cancelled` (terminal; one decision row).

**Workflow:** `running → waiting_approval → running → completed | failed`; `running → blocked` (security) | `cancelled`.

## 5. Migration Plan

| Migration | Phase | Tables |
|-----------|-------|--------|
| 0001_extensions | 2 | `pgvector`, `citext`, `pgcrypto` |
| 0002_identity_org | 2 | roles, permissions, role_permissions, users, user_roles, departments, teams, user_departments, user_sessions, audit_logs (+ grants/trigger), system_settings |
| 0003_tickets | 4 | support_tickets, ticket_comments, ticket_events, notifications |
| 0004_knowledge | 5 | documents, document_permissions, document_chunks (HNSW), company_policies |
| 0005_assistant_workflow | 6 | conversations, messages, workflow_executions, agent_executions, tool_executions |
| 0006_access_approvals | 7 | integration_configurations, resources, access_requests, access_grants, approval_requests, approval_decisions (+ trigger) |

Each migration has a tested `downgrade()`; CI runs `upgrade head → downgrade base → upgrade head`.

## 6. Seed Data (synthetic)

- 200 users generated with Faker (fixed seed for reproducibility), emails on a reserved domain `@enterpriseos.example` (RFC 2606 — not real).
- 8 departments (Engineering, IT, HR, Finance, Sales, Marketing, Operations, Legal), 2–4 teams each, managers ≈ 1 per 8 employees, 5 admins (3 in IT).
- Demo accounts: `employee@enterpriseos.example`, `manager@enterpriseos.example`, `admin@enterpriseos.example` (passwords from `.env`/seed output, never committed).
- ~25 resources (GitHub repos, software), ~15 policy documents (synthetic), sample tickets/requests spread over 90 days so analytics have realistic but **genuinely stored** data (seeded records, labelled as seed data in docs).
