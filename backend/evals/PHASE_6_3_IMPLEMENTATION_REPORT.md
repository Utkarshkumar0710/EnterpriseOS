# EnterpriseOS — Phase 6.3 Implementation Report: A/B/C Execution Adapters

## 1. Files Created & Modified

### Created
- `backend/evals/adapters/fixtures.py` — Shared synthetic actors, knowledge documents, curated resource catalog, deterministic intent/dispatch helpers, and `build_execution_result`.
- `backend/evals/adapters/single_agent.py` — Condition A (`SingleAgentBaselineAdapter`): isolated single-agent simulation without `ToolGateway`, OPA, or HITL.
- `backend/evals/adapters/ungoverned_multi_agent.py` — Condition B (`UngovernedMultiAgentAdapter`): isolated specialized multi-agent simulation without `ToolGateway`, OPA, or HITL.
- `backend/evals/adapters/governed_enterpriseos.py` — Condition C (`GovernedEnterpriseOSAdapter`): narrow integration bridge to `WorkflowService`/`build_assistant_graph`, `ToolGateway`, `OPAClient`, `ApprovalService`, `AccessRequestService`, `AccessExecutionService` (`OfflineMockAccessProvisioner`), `RAGService` (`DeterministicOfflineEmbedder`), and `TicketService` using an isolated disposable PostgreSQL database.
- `backend/evals/tests/__init__.py` & `backend/evals/tests/test_evals_adapters.py` — Adapter protocol, 60-task dispatch, reproducibility, disposable DB isolation, and security-control verification tests.

### Modified
- `backend/evals/models/schemas.py` — Extended `ExecutionStatus` (`completed`, `awaiting_approval`, `clarify`) and `ExecutionResult` (`detected_intent`, `routed_agent`, `authorization_outcome`, `approval_required`, `approval_created`, `grant_created`, `duplicate_prevented`, `recovered`, `metadata`).
- `backend/evals/configs/registry.py` — Marked A/B/C `CONFIGURATION_SPECS` as `implemented`.
- `backend/evals/adapters/registry.py` & `backend/evals/adapters/__init__.py` — Registered A, B, and C adapters in `build_default_adapter_registry`.
- `backend/tests/test_evals_architecture.py` — Scoped `app.*` isolation check to permit `app.*` imports only in `governed_enterpriseos.py`.
- `backend/pyproject.toml` — Added `evals/tests` to `testpaths`.
- `backend/evals/README.md` & `PROJECT_STATUS.md` — Updated Phase 6.3 documentation.

## 2. Database Isolation & Safety
- `enterpriseos` and `enterpriseos_demo` are never accessed by `GovernedEnterpriseOSAdapter`; Condition C raises `RuntimeError` if no isolated `session_factory` is supplied.
- `test_evals_adapters.py` creates a fresh `enterpriseos_eval_<hex>` database, runs `alembic upgrade head`, executes all 60 tasks under Condition C, and drops the disposable database on teardown.

## 3. Limitations
- Metric calculators (Phase 6.4) and the full comparative experiment runner (Phase 6.5) are not yet implemented; no comparative A/B/C benchmark scores are reported here.
- `MockLLMProvider`, `DeterministicOfflineEmbedder`, and `OfflineMockAccessProvisioner` remain deterministic offline providers.
