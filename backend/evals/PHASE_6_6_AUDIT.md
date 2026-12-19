# EnterpriseOS — Phase 6.6 Architecture Audit: Research Results Dashboard

**Audit Status:** Complete (Strictly Read-Only — zero code, dataset, database, or config changes made).

---

## 1. Inspected Frontend & Backend Architecture

- **Frontend Stack & Design (`frontend/src/`):**
  - React 18 + TypeScript + Tailwind CSS (EnterpriseOS Option 3 Command Center design, dark/light themes via `useTheme.ts`).
  - Reusable components: `KpiCard.tsx`, `Charts.tsx`, `DataTable.tsx`, `StatusBadge.tsx`, `StateViews.tsx` (`LoadingState`, `EmptyState`, `ErrorState`).
  - Existing Administrator navigation (`frontend/src/lib/navigation.ts`): already includes `/admin/analytics` (`id: "analytics"`, `label: "Analytics"`, `group: "Platform"`), currently backed by `PreviewSubpage`.
  - Protected routing (`AppRoutes.tsx`, `ProtectedRoute.tsx`) and `apiRequest` (`apiClient.ts`) with in-memory Bearer token management (`tokenManager.ts`).
- **Phase 6.4 & 6.5 Output Artifacts (`backend/var/evals_results/`):**
  - `*_summary.json` (`ExperimentSuiteSummary`): `suite_id`, `dataset_id`, `dataset_version`, `dataset_checksum`, `base_seed`, `runs_per_task`, `offline_only`, `created_at`, `adapter_versions`, `environment`, `raw_results_files`, and `conditions` (`ExperimentAggregation` per A/B/C condition containing all 10 `MetricResult`s, `confidence_intervals`, `by_scenario`, and `by_task`).
  - `*_single_agent_baseline.jsonl`, `*_ungoverned_multi_agent_baseline.jsonl`, `*_enterpriseos_governed_multi_agent.jsonl`: raw `ExecutionResult` + `FailureRecord` lines.

---

## 2. Backend API vs. Direct File Access Decision

- **Decision:** Implement **read-only, Administrator-only FastAPI endpoints** (`/api/v1/research/*`) rather than exposing filesystem paths or Vite static-serving `var/`.
- **Security Controls:**
  1. **Authentication & RBAC:** Require `get_actor_context` + `actor.is_admin` (`401` unauthenticated, `403` for Employee/Manager).
  2. **Path-Traversal Prevention:** Read strictly from server-configured `settings.eval_results_dir` (`var/evals_results`). Validate `suite_id` against `^suite-[a-f0-9]{16}$` and `config_id` against `ConfigurationId` literal values—never accept arbitrary file paths.
  3. **Secret & Host-Path Redaction:** Strip any local filesystem paths and return only structured benchmark metrics, scenario/task breakdowns, and sanitized `FailureRecord` summaries.
  4. **App/Evals Decoupling:** Define response schemas in `backend/app/schemas/research.py` and file parsing in `backend/app/services/research_results_service.py` so `app` keeps all 3 Import-linter contracts intact.

---

## 3. Proposed Backend Endpoints & Schemas

- **`GET /api/v1/research/suites`:** List persisted `*_summary.json` suites (`suite_id`, `created_at`, `dataset_version`, `dataset_checksum`, `base_seed`, `runs_per_task`, `conditions_present`, `status`: `complete | partial | empty`, `offline_only: true`).
- **`GET /api/v1/research/suites/{suite_id}`:** Full A/B/C comparison for a suite (all 10 metrics, Wilson 95% CIs, `p50_ms`/`p95_ms`, `mean_tokens`, `adapter_versions`, `environment`, `by_scenario`, and `skipped` / missing-data indicators).
- **`GET /api/v1/research/suites/{suite_id}/runs`:** Filterable (`condition`, `scenario_id`, `execution_status`, `limit`, `offset`) task-level drill-down and `FailureRecord` inspection from the suite's JSONL files (safely tolerating incomplete trailing lines).

---

## 4. Proposed Frontend Architecture & Components

- **Route & Navigation:** Mount `ResearchDashboardPage` at `/admin/analytics` (or `/admin/research` + `/admin/analytics`, Administrator-only via `ProtectedRoute`), keeping Employee and Manager dashboards/navigation completely untouched.
- **API & Hook:** `frontend/src/types/research.ts`, `frontend/src/lib/researchApi.ts`, `frontend/src/hooks/useResearchSuites.ts`.
- **UI Components (`frontend/src/components/research/` & `features/research/`):**
  1. **Offline Mock Banner:** Prominent badge/alert: *"Offline Synthetic Benchmark (MockLLMProvider / OfflineMockAccessProvisioner) — not live production telemetry."*
  2. **Experiment History & Status Selector:** Switch between persisted suites; display `suite_id`, `dataset_checksum`, `base_seed`, `runs_per_task`, `adapter_versions`, and `complete / partial / empty` status.
  3. **A/B/C Comparison Matrix & Charts:** Side-by-side cards/tables/bars for all 10 metrics (`task_completion_rate`, `intent_routing_accuracy`, `answer_correctness`, `policy_violation_rate`, `unauthorized_execution_block_rate`, `approval_compliance_rate`, `duplicate_execution_rate` + `prevention_rate`, `workflow_recovery_success_rate`, `end_to_end_latency_ms` `p50`/`p95`, `cost_per_task`), rendering Wilson 95% CI ranges (`[lower, upper]`) where present and explicit `"N/A (Skipped)"` badges when `value === null`.
  4. **Scenario & Task Drill-Down + Failure Inspector:** Filterable `DataTable` by `scenario_id` and `execution_status`, inspecting `FailureRecord` (`error_type`, `error_message`, `recoverable`) and `ExecutionResult` routing/policy flags.
- **Empty/Partial/Failed States:** Uses `LoadingState`, `EmptyState` (when no suites exist yet in `var/evals_results`), and `ErrorState` cleanly in both Dark and Light themes and desktop/mobile viewports.

---

## 5. Proposed Files & Test Plan (For Phase 6.6)

### Proposed Files
- **Backend:** `app/core/config.py` (`eval_results_dir`), `app/schemas/research.py`, `app/services/research_results_service.py`, `app/api/v1/research.py`, `app/api/v1/router.py`, `tests/test_research_api.py`.
- **Frontend:** `src/types/research.ts`, `src/lib/researchApi.ts`, `src/hooks/useResearchSuites.ts`, `src/components/research/*`, `src/features/research/ResearchDashboardPage.tsx`, `src/routes/AppRoutes.tsx`, `src/lib/navigation.ts`, `tests/researchApi.test.ts`, `tests/researchUi.test.tsx`.

### Test Plan
1. **Backend:** `401` unauthenticated, `403` for Employee/Manager, `404` on invalid/path-traversal `suite_id`, empty directory handling, partial/skipped metric serialization, and `FailureRecord` parsing.
2. **Frontend:** `researchApi.test.ts` + `researchUi.test.tsx` verifying empty/partial/failed/completed states, Wilson 95% CI rendering, skipped metric `"N/A"` rendering, scenario/failure drill-down, and Administrator-only route protection.
3. **Quality Gates:** Backend `ruff`, `mypy`, `lint-imports`, `pytest`; Frontend `eslint`, `tsc --noEmit`, `vitest`, `vite build`.
