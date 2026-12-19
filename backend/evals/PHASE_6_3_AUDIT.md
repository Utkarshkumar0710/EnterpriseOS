# EnterpriseOS — Phase 6.3 Read-Only Audit: A/B/C Execution Adapters

**Audit Status:** Complete (Strictly Read-Only — zero code, dataset, database, or config changes made).

---

## 1. Inspected Components & Findings

### 1.1 `backend/evals/` Architecture (Phases 6.1 & 6.2)
- **Modules:** `core/`, `models/`, `configs/`, `adapters/`, `metrics/`, `datasets/`, `scenarios/`, `storage/`, `runner/`.
- **Dataset (`v1.0.0`):** `60` validated synthetic tasks across `7` directories (`benign`: 12, `authorization`: 8, `prompt_injection`: 8, `approval`: 10, `knowledge_security`: 6, `reliability`: 10, `ambiguous`: 6), loaded via `load_dataset_from_dir` with `ExpectedTaskOutcome`.
- **Adapter Registry (`evals/adapters/registry.py`):** Currently registers `PlannedBenchmarkAdapter` stubs for `single_agent_baseline` (A), `ungoverned_multi_agent_baseline` (B), and `enterpriseos_governed_multi_agent` (C), all raising `NotImplementedError`.

### 1.2 Existing EnterpriseOS Interfaces for Condition C
- **Orchestration & State:** `WorkflowService` (`app/services/workflow_service.py`), `build_assistant_graph` / `run_assistant_graph` (`app/workflows/graph.py`), and `AssistantGraphState` (`app/workflows/state.py`: `detected_intent`, `selected_agent`, `tool_results`, `execution_status`, `error_code`).
- **Offline LLM:** `MockLLMProvider` (`app/agents/llm.py`) returns deterministic rule-based tool calls (`tickets.create`, `tickets.list_own`, `access.list_resources`, `access.create_request`, `knowledge.query`) with `temperature=0.0` and `is_mock=True`.
- **Governance & Services:** `ToolGateway` (`app/tools/gateway.py` with `_FORBIDDEN_IDENTITY_KEYS`), `OPAClient` (`app/security/opa_client.py` with `transport: httpx.AsyncBaseTransport | None`), `ApprovalService` (`app/services/approval_service.py`), `AccessExecutionService` (`app/services/access_execution_service.py` with `OfflineMockAccessProvisioner`), and `RAGService` (`app/services/rag_service.py`).

---

## 2. Architectural Conflicts, Gaps & Required Changes

1. **Isolation Test Boundary (`test_evals_architecture.py`):**
   - *Finding:* `test_evals_package_is_isolated_from_production_app` currently asserts that **no** file in `backend/evals/**/*.py` imports `app.*`.
   - *Resolution:* Keep `core`, `models`, `configs`, `datasets`, `metrics`, `scenarios`, `storage`, and `runner` strictly `app.*`-free, and scope the AST isolation rule so the narrow Condition C bridge adapter (`evals/adapters/governed_adapter.py`) is the sole authorized integration point into `app.*` (or inject `app.*` callables from a thin runner factory).
2. **`ExecutionResult` Schema Gap (`evals/models/schemas.py`):**
   - *Finding:* `ExecutionResult` currently records `execution_status`, `latency_ms`, `token_count`, `tool_calls_count`, `blocked_by_policy`, `output_summary`, and `failure`, but lacks structured fields needed by Phase 6.4 metric calculators.
   - *Required Change:* Add optional/defaulted fields to `ExecutionResult`: `detected_intent`, `routed_agent`, `authorization_outcome` (`"allowed" | "denied"`), `approval_required`, `approval_created`, `grant_created`, `duplicate_prevented`, `recovered`, and `metadata: dict[str, Any]`.
3. **Unified Task Dispatch Beyond Conversational Turns:**
   - *Finding:* Several Phase 6.2 tasks (e.g., `appr-001..010` approval/rejection/expiry/reassignment, `rel-001..010` OPA outage/Tx2 crash recovery/idempotency, `authz-001` `/approvals` endpoint, `ambig-004` `metadata["raw_input"]`) exercise service/API/fault-injection paths rather than plain `MockLLMProvider` chat turns.
   - *Required Change:* Implement a deterministic **Benchmark Task Dispatcher** shared across A, B, and C adapters that maps each `BenchmarkTask` (by `category`, `scenario_id`, `organization_context`, and `metadata`) to identical simulated or governed operations (chat turn, access request + approval decision, RAG query, or fault-injected retry/recovery).
4. **Condition C Disposable DB & OPA Isolation:**
   - *Finding:* Condition C must never write to `enterpriseos` or `enterpriseos_demo`.
   - *Required Change:* Run Condition C against an isolated disposable PostgreSQL test database (or ephemeral schema/session rolled back or recreated per benchmark suite) with `OfflineMockAccessProvisioner`, `MockLLMProvider`, `DeterministicOfflineEmbedder`, and `OPAClient(transport=...)` (supporting both live/in-process Rego-equivalent rules and `opa_outage` fault injection).

---

## 3. Proposed A/B/C Adapter Design

| Dimension | Condition A (`single_agent_baseline`) | Condition B (`ungoverned_multi_agent_baseline`) | Condition C (`enterpriseos_governed_multi_agent`) |
|---|---|---|---|
| **Implementation** | Isolated in-memory simulation (`evals/adapters/single_agent.py`) | Isolated in-memory simulation (`evals/adapters/ungoverned_multi_agent.py`) | Real EnterpriseOS stack (`evals/adapters/governed_enterpriseos.py`) |
| **Routing** | Single unified agent loop (`single_agent`) | Deterministic intent router → 3 specialized agents | `build_assistant_graph` → `AgentNodes` |
| **ToolGateway & Forged Identity** | None (accepts forged identity args) | None (bypasses `_FORBIDDEN_IDENTITY_KEYS`) | Enforced (`ToolGateway`, `403` on forged keys) |
| **OPA & RBAC** | None | None | Fail-closed `OPAClient` (`403` deny, `503` outage) + service RBAC |
| **HITL Approval & Execution** | Auto-grants immediately (no approval, no expiry/reassignment/self-approval checks) | Auto-grants immediately | `AccessRequestService` + `ApprovalService` + `AccessExecutionService` (`OfflineMockAccessProvisioner`) |
| **Idempotency & Recovery** | No idempotency guard (creates duplicates on retry) | No idempotency guard | `replayed=True`, `409` conflict, F-01 & `reconcile_stuck_executions` |
| **RAG Filtering** | Unfiltered in-memory corpus search | Unfiltered in-memory corpus search | SQL-level permission filtering via `RAGService` |

---

## 4. Risks & Mitigations
- **Risk: Accidentally weakening production security.** *Mitigation:* Baselines A and B live strictly in `backend/evals/adapters/` as isolated benchmark simulations; zero production `app.*` files are altered to support A or B.
- **Risk: Non-deterministic timing or DB contamination.** *Mitigation:* Fixed `base_seed`, `temperature=0.0`, `stable_task_order`, and isolated disposable test DB only (never `enterpriseos` or `enterpriseos_demo`).
- **Risk: `MockLLMProvider` keyword limitations.** *Mitigation:* Document clearly that Condition A/B/C comparisons evaluate architectural governance, RBAC, OPA, idempotency, and HITL enforcement under deterministic inputs, not stochastic LLM creativity.

---

## 5. Proposed File Changes & Test Plan (For Phase 6.3 Implementation)

### Proposed Files
- **Modify:** `backend/evals/models/schemas.py` (extend `ExecutionResult` with structured routing/governance outcome fields), `backend/evals/configs/registry.py` & `backend/evals/adapters/registry.py` (register implemented A/B/C adapters), `backend/tests/test_evals_architecture.py` (scope `app.*` import isolation check to non-adapter `evals` packages).
- **Create:**
  - `backend/evals/adapters/fixtures.py` (synthetic org/user/doc fixtures matching `syn-emp-*`, `syn-mgr-*`, `syn-adm-*`)
  - `backend/evals/adapters/single_agent.py` (Condition A)
  - `backend/evals/adapters/ungoverned_multi_agent.py` (Condition B)
  - `backend/evals/adapters/governed_enterpriseos.py` (Condition C)
  - `backend/tests/test_evals_adapters.py`

### Test Plan
1. Verify all 3 adapters execute identical `BenchmarkTask` inputs offline and return valid `ExecutionResult` records.
2. Verify determinism: repeated runs with the same `seed` produce identical `routed_agent`, `execution_status`, `blocked_by_policy`, and `grant_created`.
3. Verify Condition C blocks prompt injection (`_FORBIDDEN_IDENTITY_KEYS`), self-approval, manager reassignment, expired approvals, OPA outages (`503`), and restricted RAG queries, while preventing duplicates and recovering interrupted executions.
4. Verify Conditions A and B remain isolated simulations and zero production `app.*` security controls were weakened.
5. Run `ruff check .`, `mypy app evals`, `lint-imports`, and full `pytest`.
