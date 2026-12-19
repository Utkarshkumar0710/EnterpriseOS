"""Experiment runner orchestration, interruption recovery, and suite aggregation."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evals.adapters.registry import AdapterRegistry
from evals.configs.registry import build_experiment_config
from evals.core.interfaces import BenchmarkAdapter, ResultStore
from evals.core.reproducibility import (
    SCHEMA_VERSION,
    capture_environment_metadata,
    derive_run_seed,
    generate_run_id,
)
from evals.datasets.loader import compute_manifest_checksum
from evals.datasets.manifest import DatasetManifest
from evals.metrics.aggregation import aggregate_experiment
from evals.models.schemas import (
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
    ExperimentSuiteSummary,
    FailureRecord,
)
from evals.storage.jsonl_store import DuplicateRunError, JsonlResultStore, RunKey


def generate_suite_id(
    *,
    dataset_id: str,
    dataset_version: str,
    dataset_checksum: str,
    base_seed: int,
    runs_per_task: int,
    suite_tag: str | None = None,
) -> str:
    """Generate a deterministic suite identifier for paired A/B/C runs."""
    base_payload = (
        f"{SCHEMA_VERSION}:{dataset_id}:{dataset_version}:"
        f"{dataset_checksum}:{base_seed}:{runs_per_task}"
    )
    if suite_tag:
        base_payload = f"{base_payload}:{suite_tag}"
    return f"suite-{hashlib.sha256(base_payload.encode()).hexdigest()[:16]}"


def build_execution_plan(
    *,
    config: ExperimentConfig,
    manifest: DatasetManifest,
) -> list[ExperimentRun]:
    """Build a deterministic, ordered list of planned ExperimentRun records."""
    if config.dataset_version != manifest.dataset_version:
        raise ValueError(
            f"ExperimentConfig dataset_version '{config.dataset_version}' does not "
            f"match DatasetManifest '{manifest.dataset_version}'."
        )

    plan: list[ExperimentRun] = []
    for task in manifest.ordered_tasks():
        for run_index in range(config.runs_per_task):
            run_seed = derive_run_seed(config.base_seed, task.task_id, run_index)
            run_id = generate_run_id(config.experiment_id, task.task_id, run_index)
            plan.append(
                ExperimentRun(
                    experiment_id=config.experiment_id,
                    run_id=run_id,
                    config_id=config.config_id,
                    dataset_version=config.dataset_version,
                    scenario_id=task.scenario_id,
                    task_id=task.task_id,
                    random_seed=run_seed,
                    run_index=run_index,
                    execution_status="planned",
                )
            )
    return plan


class ExperimentRunner:
    """Orchestrator executing deterministic plans with resume and failure isolation."""

    def __init__(
        self,
        *,
        adapter: BenchmarkAdapter,
        store: ResultStore,
    ) -> None:
        self._adapter = adapter
        self._store = store

    @property
    def adapter(self) -> BenchmarkAdapter:
        """Return the configured A/B/C execution adapter."""
        return self._adapter

    @property
    def store(self) -> ResultStore:
        """Return the configured append-only result store."""
        return self._store

    async def execute_plan(
        self,
        *,
        config: ExperimentConfig,
        manifest: DatasetManifest,
        resume: bool = True,
        fail_fast: bool = False,
    ) -> list[ExecutionResult]:
        """Execute all planned runs, resuming safely and persisting each outcome."""
        if config.config_id != self._adapter.config_id:
            raise ValueError(
                f"Config '{config.config_id}' does not match adapter '{self._adapter.config_id}'."
            )

        if resume and isinstance(self._store, JsonlResultStore):
            self._store.repair_incomplete_tail()

        existing_by_key: dict[RunKey, ExecutionResult] = {}
        for item in self._store.read_all(allow_incomplete_tail=resume):
            key: RunKey = (
                item.experiment_id,
                item.config_id,
                item.task_id,
                item.run_index,
            )
            existing_by_key[key] = item

        plan = build_execution_plan(config=config, manifest=manifest)
        task_map = {t.task_id: t for t in manifest.ordered_tasks()}
        results: list[ExecutionResult] = []

        for run in plan:
            key = (
                config.experiment_id,
                config.config_id,
                run.task_id,
                run.run_index,
            )
            if key in existing_by_key:
                if not resume:
                    raise DuplicateRunError(
                        f"Duplicate run record detected for key {key}; "
                        "set resume=True to skip completed runs."
                    )
                results.append(existing_by_key[key])
                continue

            task = task_map[run.task_id]
            started = time.perf_counter()
            try:
                outcome = await self._adapter.execute_task(
                    config=config,
                    run=run,
                    task=task,
                )
            except Exception as exc:
                if fail_fast:
                    raise
                latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
                outcome = ExecutionResult(
                    experiment_id=config.experiment_id,
                    run_id=run.run_id,
                    config_id=config.config_id,
                    dataset_version=config.dataset_version,
                    scenario_id=task.scenario_id,
                    task_id=task.task_id,
                    random_seed=run.random_seed,
                    run_index=run.run_index,
                    execution_status="failed",
                    latency_ms=latency_ms,
                    output_summary=f"Adapter exception: {type(exc).__name__}",
                    failure=FailureRecord(
                        experiment_id=config.experiment_id,
                        run_id=run.run_id,
                        config_id=config.config_id,
                        dataset_version=config.dataset_version,
                        scenario_id=task.scenario_id,
                        random_seed=run.random_seed,
                        run_index=run.run_index,
                        execution_status="failed",
                        error_type=type(exc).__name__,
                        error_message=str(exc)[:1800] or type(exc).__name__,
                        recoverable=False,
                    ),
                )

            self._store.append(outcome)
            existing_by_key[key] = outcome
            results.append(outcome)

        return results


async def run_comparative_suite(
    *,
    manifest: DatasetManifest,
    output_dir: Path,
    adapter_registry: AdapterRegistry,
    conditions: Sequence[ConfigurationId] = (
        "single_agent_baseline",
        "ungoverned_multi_agent_baseline",
        "enterpriseos_governed_multi_agent",
    ),
    base_seed: int = 42,
    runs_per_task: int = 1,
    resume: bool = True,
    fail_fast: bool = False,
    suite_tag: str | None = None,
) -> ExperimentSuiteSummary:
    """Execute identical tasks across A/B/C conditions and persist suite summary."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ordered_tasks = manifest.ordered_tasks()
    dataset_checksum = compute_manifest_checksum(ordered_tasks)
    suite_id = generate_suite_id(
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        dataset_checksum=dataset_checksum,
        base_seed=base_seed,
        runs_per_task=runs_per_task,
        suite_tag=suite_tag,
    )

    adapter_versions: dict[ConfigurationId, str] = {}
    raw_files: dict[ConfigurationId, str] = {}
    aggregations: dict[ConfigurationId, dict[str, Any]] = {}

    for config_id in conditions:
        adapter = adapter_registry.get(config_id)
        adapter_versions[config_id] = adapter.adapter_version
        config = build_experiment_config(
            config_id=config_id,
            dataset_id=manifest.dataset_id,
            dataset_version=manifest.dataset_version,
            base_seed=base_seed,
            runs_per_task=runs_per_task,
        )
        raw_path = output_dir / f"{suite_id}_{config_id}.jsonl"
        store = JsonlResultStore(raw_path)
        runner = ExperimentRunner(adapter=adapter, store=store)
        results = await runner.execute_plan(
            config=config,
            manifest=manifest,
            resume=resume,
            fail_fast=fail_fast,
        )
        agg = aggregate_experiment(
            config=config,
            tasks=ordered_tasks,
            results=results,
        )
        raw_files[config_id] = raw_path.name
        aggregations[config_id] = agg.model_dump(mode="json")

    summary = ExperimentSuiteSummary(
        suite_id=suite_id,
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        dataset_checksum=dataset_checksum,
        base_seed=base_seed,
        runs_per_task=runs_per_task,
        offline_only=True,
        adapter_versions=adapter_versions,
        environment=capture_environment_metadata(),
        raw_results_files=raw_files,
        conditions=aggregations,
    )
    summary_path = output_dir / f"{suite_id}_summary.json"
    summary_path.write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return summary


def inspect_suite_status(*, output_dir: Path, suite_id: str | None = None) -> dict[str, Any]:
    """Inspect persisted suite summaries and raw JSONL progress in output_dir."""
    if not output_dir.exists():
        return {"output_dir": str(output_dir), "suites": [], "jsonl_files": {}}

    summaries = sorted(output_dir.glob("*_summary.json"))
    if suite_id is not None:
        summaries = [p for p in summaries if p.name.startswith(f"{suite_id}_")]

    parsed_summaries = [
        ExperimentSuiteSummary.model_validate_json(p.read_text(encoding="utf-8")).model_dump(
            mode="json"
        )
        for p in summaries
    ]
    jsonl_counts: dict[str, int] = {}
    for jpath in sorted(output_dir.glob("*.jsonl")):
        if suite_id is not None and not jpath.name.startswith(f"{suite_id}_"):
            continue
        store = JsonlResultStore(jpath)
        jsonl_counts[jpath.name] = len(store.read_all(allow_incomplete_tail=True))

    return {
        "output_dir": str(output_dir),
        "suites": parsed_summaries,
        "jsonl_files": jsonl_counts,
    }
