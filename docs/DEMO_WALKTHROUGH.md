# EnterpriseOS — 5–10 Minute Demo Walkthrough

> **Note:** Local demonstrations use synthetic accounts (`enterpriseos.local`), deterministic offline AI (`MockLLMProvider`, `DeterministicOfflineEmbedder`), and `OfflineMockAccessProvisioner` (`is_mock=True`). Do not display `.local-demo-credentials.txt` or `.env` on screen.

---

### 1. Problem Statement (1 min)
- Enterprise teams juggle disconnected tools for IT support, policy docs, and access requests.
- Standard chatbots lack RBAC, policy enforcement, and human approval gates before triggering privileged actions.
- **EnterpriseOS principle:** *AI agents propose; trusted backend services and human approvers validate and execute.*

### 2. Authentication & Role Separation (1 min)
- Open `http://127.0.0.1:5173/login` (`01-login-screen.png`).
- Point out: no public self-registration, Argon2id hashing, in-memory JWT tokens (never in `localStorage`), and Redis rate limiting.
- Log in as **Employee** (`employee.demo@enterpriseos.local`) to show the Employee Command Center (`02-employee-dashboard.png`).

### 3. IT Service Desk (1 min)
- Navigate to **My Tickets** (`/tickets`, `03-it-service-desk.png`).
- Create a sample IT ticket (e.g., `"VPN connectivity issue"`), showing status lifecycle, event timeline, and idempotency.

### 4. Permission-Filtered Hybrid RAG (1 min)
- Navigate to **Knowledge Base** (`/knowledge`, `04-knowledge-base-rag.png`).
- Query a policy question (e.g., `"What is the VPN policy?"`).
- Highlight that SQL permission filtering executes *before* pgvector + `tsvector` RRF ranking, and citations link to exact document chunks/pages.

### 5. Multi-Agent Assistant Routing (1–2 min)
- Navigate to **AI Assistant** (`/assistant`, `05-ai-assistant.png`).
- Send `"I need GitHub Enterprise read access for onboarding"`.
- Show LangGraph routing to `access_request_agent` through `ToolGateway` + OPA, creating a **pending** access request (never auto-granting!).

### 6. Manager Human-in-the-Loop Approval & Mock Provisioning (2 min)
- Log out and log in as **Manager** (`manager.demo@enterpriseos.local`).
- Open **Pending Approvals** (`/manager/approvals`, `08-manager-approvals.png`).
- Approve the request with a reason. Explain:
  - OPA `enterpriseos.access` verifies non-self, unexpired, authorized manager/admin.
  - `OfflineMockAccessProvisioner` creates an `AccessGrant` explicitly labeled **`is_mock=True` (Mock Provisioning)** — no real external IAM permissions are modified.
  - Notifications and append-only `audit_logs` record the decision.

### 7. Administrator Governance: Agents, Workflows, Audit Logs & Policies (1–2 min)
- Log in as **Administrator** (`admin.demo@enterpriseos.local`).
- Open **AI Agents** (`/admin/agents`, `12-admin-agent-monitoring.png`) and **Workflow Monitoring** (`/admin/workflows`, `13-admin-workflow-monitoring.png`) to inspect OPA tool allowlists, measured execution counts, and tool-step latencies (without exposing private chat text).
- Open **Audit Logs** (`/admin/audit`, `14-admin-audit-logs.png`) and **Policy Management** (`/admin/policies`) to show immutable redacted audit trails and active policies.

### 8. Research Evaluation & Limitations (1 min)
- Open **Research Analytics** (`/admin/analytics`, `10-admin-research-analytics.png`) and **System Settings** (`/admin/settings`, `15-admin-system-settings.png`).
- Summarize the Phase 6.7.2 offline A/B/C benchmark (`60` synthetic tasks × `3` repetitions = `540` runs):
  - Governed multi-agent (Condition C) reduced `policy_violation_rate` from `70.2%` to `3.7%` and raised `unauthorized_execution_block_rate` from `0.0%` to `96.7%`.
- Conclude with honest boundaries: deterministic offline mock AI/embeddings, mock IAM provisioning (`provisioning_worker_enabled=False`), and self-signed TLS in local staging.
