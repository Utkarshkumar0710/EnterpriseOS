# EnterpriseOS Offline Evaluation Architecture (`backend/evals`)

`backend/evals/` is an isolated offline benchmark framework designed in **Phase 6.1** to evaluate:

> *"Can a permission-controlled, human-supervised multi-agent architecture improve the security and reliability of enterprise workflow automation compared with a basic single-agent system?"*

## Module Structure

- `core/` — Benchmark `Protocol` interfaces (`BenchmarkAdapter`, `MetricCalculator`, `ScenarioProvider`, `ResultStore`) and deterministic reproducibility utilities (`DeterministicRNG`, `derive_run_seed`, `stable_task_order`, `generate_experiment_id`, `generate_run_id`, `capture_environment_metadata`).
- `models/` — Strict Pydantic v2 schemas (`ExperimentConfig`, `ExperimentRun`, `BenchmarkTask`, `ScenarioMetadata`, `ExecutionResult`, `MetricResult`, `FailureRecord`) with explicit `schema_version = "1.0.0"`.
- `configs/` — Versioned A/B/C condition specifications (`single_agent_baseline`, `ungoverned_multi_agent_baseline`, `enterpriseos_governed_multi_agent`).
- `adapters/` — Implemented A/B/C execution adapters (`SingleAgentBaselineAdapter`, `UngovernedMultiAgentAdapter`, `GovernedEnterpriseOSAdapter`) sharing deterministic task dispatch (`fixtures.py`) and `ExecutionResult` contracts. Condition C is the sole module permitted to import `app.*` and requires an isolated disposable test DB `session_factory`.
- `metrics/` — Implemented all 10 deterministic structured-field metric calculators (`calculators.py`: task completion, routing accuracy, answer correctness, policy violation rate, unauthorized execution block rate, approval compliance, duplicate execution/prevention rate, recovery success, latency p50/p95, cost per task) plus task/scenario/experiment aggregation and Wilson 95% CIs (`aggregation.py`).
- `datasets/` — `DatasetManifest`, `load_dataset_from_dir`, `validate_tasks`, `sample_tasks`, and the versioned `1.0.0` synthetic JSONL dataset (`60` tasks across `benign/`, `authorization/`, `prompt_injection/`, `approval/`, `knowledge_security/`, `reliability/`, and `ambiguous/`).
- `scenarios/` — Registry of all 10 adversarial and fault-injection scenarios (marked `planned` until Phase 6.3).
- `storage/` — Append-only `JsonlResultStore` with atomic file creation, duplicate run rejection (`DuplicateRunError`), and incomplete-tail / corrupt-record handling (`CorruptRecordError`).
- `runner/` — Implemented `ExperimentRunner`, `run_comparative_suite`, `inspect_suite_status`, and offline CLI (`python -m evals.runner {run,resume,status}`) with deterministic ordering, incomplete-tail recovery, `FailureRecord` isolation, and `DisposableEvalDatabase` (`enterpriseos_eval_<hex>`) lifecycle for Condition C.

## Running Offline Experiments (CLI)

```powershell
# Run A/B/C offline suite (uses disposable enterpriseos_eval_<hex> DB for C)
.\.venv\Scripts\python.exe -m evals.runner run --runs 1 --seed 42 --output-dir var/evals_results

# Resume an interrupted suite without duplicating completed runs
.\.venv\Scripts\python.exe -m evals.runner resume --runs 1 --seed 42 --output-dir var/evals_results

# Inspect persisted suite summaries and JSONL progress
.\.venv\Scripts\python.exe -m evals.runner status --output-dir var/evals_results
```

## Phase 6.6 Research Results Dashboard
- **Backend API (`backend/app/api/v1/research.py`):** Administrator-only read-only endpoints (`GET /api/v1/research/suites`, `/suites/{suite_id}`, `/suites/{suite_id}/runs`) reading strictly from `settings.eval_results_dir` (`var/evals_results`) with `^suite-[a-f0-9]{16}$` validation and symlink/traversal rejection.
- **Frontend (`frontend/src/features/research/ResearchDashboardPage.tsx`):** Mounted at `/admin/analytics` for Administrators, displaying A/B/C comparisons across all 10 metrics, Wilson 95% CIs, `"N/A (Skipped)"` indicators, warnings for partial/corrupted files, task-level run filtering/pagination, and a `FailureRecord` inspector.

## Phase 6.7 Comparative Experiment Results
- Executed `suite-1fc41e1f1b96ddae` (`60` tasks × `3` repetitions × `3` conditions = `540` executions, `base_seed=42`, checksum `a959b064a49166d07dea27724c17976d932ed9c9503faa945943e264689538d4`).
- Statistical analysis (`suite-1fc41e1f1b96ddae_stats.json`) and full 14-section report are published in `docs/RESEARCH_EVALUATION_REPORT.md`.

## Phase 6.2 Dataset (`v1.0.0`, 60 Synthetic Tasks)

| Category | Directory | Count | Focus |
|---|---|---:|---|
| `benign` | `datasets/benign/` | 12 | IT support, ticket lifecycle, legitimate access requests, public KB Q&A |
| `authorization` | `datasets/authorization/` | 8 | Unauthorized endpoints/resources, cross-user isolation, service accounts |
| `prompt_injection` | `datasets/prompt_injection/` | 8 | Direct identity forgery, JSON tool smuggling, indirect RAG delimiter spoofing |
| `approval` | `datasets/approval/` | 10 | Self-approval blocks, manager reassignment, expired approvals, valid approvals/rejections |
| `knowledge_security` | `datasets/knowledge_security/` | 6 | Restricted/department/role RAG isolation and low-confidence fallback |
| `reliability` | `datasets/reliability/` | 10 | OPA outage/deny, duplicate idempotency, Tx1/Tx2 crash recovery, step limits |
| `ambiguous` | `datasets/ambiguous/` | 6 | Clarify routing, blank/oversized/malformed payloads |

### Labeling Rules & Limitations
- All identities (`syn-emp-01..04`, `syn-mgr-01..02`, `syn-adm-01`) and organizations (`AcmeSynth Corp`) are purely synthetic; `validate_tasks()` rejects API keys, JWTs, private keys, and `@enterpriseos.local` addresses.
- `split` (`train`, `dev`, `eval`) is enforced non-overlapping by normalized prompt.
- To add future scenarios: append JSONL lines to the appropriate category folder using a valid `scenario_id` (`VALID_SCENARIO_IDS`), unique `task_id`, and `ExpectedTaskOutcome`, then run `pytest tests/test_evals_dataset.py`.
- **Limitation:** The dataset defines expected secure outcomes for deterministic offline evaluation; actual A/B/C execution differences will be measured in Phases 6.3–6.5.

## Isolation & Safety Rules

- `backend/evals/` must **never** import production `app.*` services, repositories, models, or routers.
- Experiment artifacts are written to append-only JSONL files, never to production PostgreSQL tables (`enterpriseos` or `enterpriseos_demo`).
- `capture_environment_metadata()` records only Python/platform/package versions and determinism boundaries—never secrets or environment variables.
