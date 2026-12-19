# EnterpriseOS — Phase 6.5 Architecture Audit: Experiment Runner

**Audit Status:** Complete (Strictly Read-Only — zero code, dataset, database, or config changes made).

---

## 1. Existing Reusable Functionality

- **Execution Plan Builder (`evals/runner/orchestrator.py`):** `build_execution_plan(config, manifest)` already generates deterministic `ExperimentRun` records in `stable_task_order` using `derive_run_seed(base_seed, task_id, run_index)` and `generate_run_id(...)`.
- **Append-Only Storage (`evals/storage/jsonl_store.py`):** `JsonlResultStore` provides atomic file creation, `has_run(...)`, `DuplicateRunError`, `CorruptRecordError`, and `read_all(allow_incomplete_tail=True)`.
- **Dataset Integrity (`evals/datasets/loader.py`):** `load_dataset_from_dir` and `compute_manifest_checksum` validate all 60 tasks and produce a deterministic SHA-256 checksum.
- **Adapters & Metrics (`evals/adapters/`, `evals/metrics/`):** `build_default_adapter_registry` provides A, B, and C adapters; `aggregate_experiment` computes all 10 metrics, Wilson 95% CIs, and task/scenario breakdowns.

---

## 2. Missing Functionality & Schema Gaps

1. **Suite-Level Experiment Bundle Schema (`ExperimentSuiteSummary`):**
   - *Gap:* `ExperimentConfig` and `ExperimentAggregation` are single-condition. Phase 6.5 needs a parent schema recording `suite_id`, `dataset_id`, `dataset_version`, `dataset_checksum`, `base_seed`, `runs_per_task`, `adapter_versions: dict[ConfigurationId, str]`, `environment: EnvironmentMetadata`, and `conditions: dict[ConfigurationId, ExperimentAggregation]`.
2. **Adapter Version Metadata:**
   - *Gap:* `BenchmarkAdapter` protocol (`evals/core/interfaces.py`) does not expose `adapter_version`. Adding `adapter_version: str` (e.g., `"1.0.0"`) on `BenchmarkAdapter` and `CONFIGURATION_SPECS` ensures full provenance.
3. **Incomplete-Tail Recovery Before Resume (`JsonlResultStore.append`):**
   - *Gap:* `JsonlResultStore.append()` calls `read_all(allow_incomplete_tail=False)`. If an interrupted run left a truncated trailing JSONL line, `has_run` / `read_all(allow_incomplete_tail=True)` succeeds, but `append()` would raise `CorruptRecordError` unless the incomplete trailing line is safely truncated/repaired during resume initialization.
4. **Exception-Safe Task Loop:**
   - *Gap:* `ExperimentRunner.execute_plan` currently raises `NotImplementedError`. The implemented runner must catch unexpected adapter exceptions per run, record `ExecutionResult(execution_status="failed", failure=FailureRecord(...))` to JSONL, and never treat crashed tasks as successes.
5. **Disposable DB Lifecycle for Condition C:**
   - *Gap:* Condition C requires an isolated disposable PostgreSQL DB (`enterpriseos_eval_<hex>`), migrated via `alembic upgrade head` and dropped on completion, without importing `app.*` into `evals/runner/`. Keeping the disposable DB context manager inside `evals/adapters/governed_enterpriseos.py` (the sole authorized `app.*` bridge) preserves `evals/runner/` isolation.

---

## 3. Fairness & Reproducibility Risks

- **Condition C Cold-Start Seeding Bias:** `_seed_synthetic_org` currently runs inside `execute_task` on the first task, inflating `latency_ms` for task 1. Pre-seeding or warming up the disposable DB before the timed task loop ensures fair per-task latency comparison.
- **Task Order & Seed Consistency:** Using `build_execution_plan` guarantees identical `stable_task_order` and per-`(task_id, run_index)` seeds across Conditions A, B, and C.
- **Database Isolation:** Runner must explicitly assert target DB name starts with `enterpriseos_eval_` and is never `enterpriseos` or `enterpriseos_demo`.

---

## 4. Proposed Files to Create & Modify (For Phase 6.5)

- **Modify:**
  - `evals/core/interfaces.py` (`BenchmarkAdapter.adapter_version` or keep default property)
  - `evals/models/schemas.py` (`ExperimentSuiteSummary` schema)
  - `evals/storage/jsonl_store.py` (`repair_incomplete_tail()` helper for crash-safe resume)
  - `evals/adapters/governed_enterpriseos.py` (`DisposableEvalDatabase` async context manager + pre-seeding method)
  - `evals/runner/orchestrator.py` & `evals/runner/__init__.py` (implement `ExperimentRunner.execute_plan` + `run_comparative_suite` with resume, duplicate prevention, and artifact persistence)
- **Create:**
  - `evals/runner/cli.py` (`python -m evals.runner` offline CLI supporting `--conditions`, `--runs`, `--seed`, `--output-dir`, `--resume`)
  - `evals/tests/test_evals_runner.py`

---

## 5. Testing Strategy (Including Interruption & Resume)

1. **Identical A/B/C Suite Execution:** Run a deterministic subset (and full 60-task suite) across A, B, and C with fixed `base_seed` and `runs_per_task=2`, verifying identical task ordering, `dataset_checksum`, `adapter_versions`, and `ExperimentSuiteSummary` output.
2. **Interruption & Resume Recovery:** Simulate interruption after $K$ tasks + an incomplete trailing JSONL line, resume with `resume=True`, and verify the runner repairs the incomplete tail, skips the $K$ completed runs without calling `execute_task` again, executes only remaining runs, and produces zero duplicate records.
3. **Duplicate Run Prevention:** Verify `resume=False` on an existing result raises `DuplicateRunError` rather than overwriting.
4. **Failure Isolation:** Inject an adapter exception on one task and verify a structured `ExecutionResult(execution_status="failed", failure=FailureRecord(...))` is persisted and counted accurately in metrics.
5. **Quality Gates:** `ruff check .`, `mypy app evals`, `lint-imports`, and full `pytest`.
