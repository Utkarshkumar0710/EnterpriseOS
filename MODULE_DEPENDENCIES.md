# EnterpriseOS — Module Dependencies

> Phase 0 deliverable. Defines how modules A–J depend on each other and on shared infrastructure, and the resulting build order.

## 1. Dependency Graph

```mermaid
flowchart TB
    INF["Core Infrastructure: config, DB session, logging, errors, telemetry"]
    A["A Authentication & Identity"]
    H["H Security & Governance (RBAC, OPA, rate limit, prompt guard)"]
    I["I Audit & Monitoring"]
    N["Notifications (shared service)"]
    E["E IT Service Desk"]
    G["G Human Approval Engine"]
    F["F Access Management"]
    D["D Knowledge Engine (RAG)"]
    C["C Multi-Agent System + Tool Gateway"]
    B["B Enterprise AI Assistant"]
    J["J Analytics & Administration"]
    UI["Frontend (role dashboards)"]

    INF --> A
    INF --> I
    A --> H
    I --> H
    A --> N
    H --> E
    H --> G
    H --> D
    N --> E
    N --> G
    G --> F
    H --> F
    E --> C
    F --> C
    D --> C
    G --> C
    C --> B
    I --> J
    E --> J
    F --> J
    G --> J
    C --> J
    A --> UI
    B --> UI
    J --> UI
```

Arrow `X --> Y` means *Y depends on X*.

## 2. Dependency Matrix

| Module | Depends on | Provides to | Notes |
|--------|-----------|-------------|-------|
| Core infra | — | all | Settings, DB, logging, error model, request context |
| A Identity | Core | H, N, E, F, G, D, B, J, UI | Users, roles, departments, manager hierarchy, sessions |
| I Audit | Core (identity optional for actor) | H, J, all writers | Started early (Phase 3) so every later module audits from day one |
| H Security | A, I | E, F, G, D, C | RBAC built in Phase 3; OPA in Phase 5; prompt guard in Phases 7–9 |
| Notifications | A | E, F, G | In-app + mock email adapter |
| E Service Desk | A, H, I, N | C (IT agent tools), J | Usable standalone without AI |
| G Approvals | A, H, I, N | F, C (resume), J | Approver resolution uses manager hierarchy from A |
| F Access Mgmt | A, H, G, I, N, integration adapters | C (access agent tools), J | Execution only through G-verified approvals |
| D Knowledge | A (permissions), H, I, embedding provider | C (knowledge tools), B | Permission predicate depends on departments/roles from A |
| C Agents | E, F, G, D, H (Tool Gateway authz), LLM provider | B, J | Agents depend on *tool interfaces*, not on module internals |
| B Assistant | C, A | UI | Conversation persistence + SSE |
| J Analytics | I, E, F, G, C, A | UI | Read-only aggregate queries |
| Frontend | API of all modules | users | Built shell-first (Phase 4), features added per phase |

## 3. Interface Contracts Between Modules

| Provider → Consumer | Contract |
|---------------------|----------|
| A → all | `CurrentActor` (user_id, roles, permissions, department_ids) via FastAPI dependency |
| H → services | `Authorizer.require(actor, permission, resource?)`, `PolicyClient.decide(package, input) -> Decision` |
| I → all | `AuditService.record(AuditEvent)` (async, same transaction where business-critical) |
| N → E/F/G | `NotificationService.notify(user_id, type, title, body, link)` |
| G → F | `ApprovalService.create_for(access_request)`, event `approval.decided` → `AccessRequestService.on_decision()` |
| G → C | `ApprovalService` resumes workflow by `workflow_execution_id` after decision commit |
| E/F/D → C | Tool definitions registered in Tool Gateway calling `TicketService`, `AccessRequestService`, `RetrievalService` public methods only |
| C → B | `Orchestrator.run(actor, conversation_id, message) -> AsyncIterator[AssistantEvent]` |
| Adapters → F/N | `AccessManagementAdapter.grant/revoke`, `NotificationAdapter.send` — mock implementations flagged `is_mock=True` |

## 4. Build Order (derived)

1. Core infrastructure (Phase 1–2)
2. A Identity + I Audit (base) + H RBAC (Phase 3)
3. Frontend shell (Phase 4)
4. Notifications → E Service Desk → G Approvals → F Access Mgmt + OPA (Phase 5)
5. D Knowledge (Phase 6)
6. Tool Gateway + C individual agents (Phase 7)
7. C Orchestrator + B Assistant (Phase 8)
8. H full hardening (Phase 9)
9. J Analytics + I monitoring UIs (Phase 10)

## 5. Cyclic-Dependency Guards

- Services never import agents; agents never import services directly (only via Tool Gateway registry). Enforced by `import-linter` contracts.
- Approval → workflow resume uses an event/callback interface (`WorkflowResumer` protocol) so `approvals` does not import `ai.orchestrator`.
- Analytics is read-only and depends on tables, not on service internals.
