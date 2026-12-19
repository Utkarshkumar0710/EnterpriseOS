"""Tests for Phase 6.5 ExperimentRunner, CLI, recovery, and DB isolation."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.adapters import (
    DisposableEvalDatabase,
    GovernedEnterpriseOSAdapter,
    SingleAgentBaselineAdapter,
    UngovernedMultiAgentAdapter,
    build_default_adapter_registry,
    validate_disposable_db_name,
)
from evals.configs import build_experiment_config
from evals.datasets import DatasetManifest, default_dataset_dir, load_dataset_from_dir
from evals.models import (
    BenchmarkTask,
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
)
from evals.runner import (
    ExperimentRunner,
    inspect_suite_status,
    run_comparative_suite,
)
from evals.runner.cli import main as cli_main
from evals.runner.orchestrator import generate_suite_id
from evals.storage import DuplicateRunError, JsonlResultStore


class _CountingFlakyAdapter:
    """Adapter that fails on a target task or counts invocations for resume tests."""

    def __init__(self, *, fail_task_id: str | None = None) -> None:
        self._inner = SingleAgentBaselineAdapter()
        self._fail_task_id = fail_task_id
        self.calls: list[tuple[str, int]] = []

    @property
    def config_id(self) -> ConfigurationId:
        return "single_agent_baseline"

    @property
    def adapter_version(self) -> str:
        return "1.0.0-test"

    async def execute_task(
        self,
        *,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
    ) -> ExecutionResult:
        self.calls.append((task.task_id, run.run_index))
        if task.task_id == self._fail_task_id:
            raise RuntimeError("Injected adapter crash")
        return await self._inner.execute_task(config=config, run=run, task=task)


def _mini_manifest(count: int = 4) -> DatasetManifest:
    full = load_dataset_from_dir(default_dataset_dir())
    subset = tuple(full.ordered_tasks()[:count])
    return DatasetManifest(
        dataset_id=full.dataset_id,
        dataset_version=full.dataset_version,
        description="Mini manifest for runner unit tests.",
        offline_only=True,
        implementation_status="implemented",
        tasks=subset,
    )


@pytest.mark.asyncio
async def test_runner_repetitions_failure_record_and_resume_recovery(tmp_path: Path) -> None:
    """Verify deterministic repetitions, FailureRecord persistence, tail repair, and resume."""
    manifest = _mini_manifest(3)
    cfg = build_experiment_config(
        config_id="single_agent_baseline",
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        base_seed=77,
        runs_per_task=2,
    )
    store_path = tmp_path / "runner_test.jsonl"
    store = JsonlResultStore(store_path)

    # First partial run: simulate 2 completed runs + an incomplete trailing JSONL line
    flaky = _CountingFlakyAdapter(fail_task_id=manifest.ordered_tasks()[1].task_id)
    runner = ExperimentRunner(adapter=flaky, store=store)
    full_results = await runner.execute_plan(config=cfg, manifest=manifest, resume=True)
    assert len(full_results) == 6  # 3 tasks * 2 repetitions
    assert len(flaky.calls) == 6

    failed_items = [r for r in full_results if r.execution_status == "failed"]
    assert len(failed_items) == 2
    assert all(
        r.failure is not None and r.failure.error_type == "RuntimeError" for r in failed_items
    )

    # Duplicate prevention when resume=False
    with pytest.raises(DuplicateRunError):
        await runner.execute_plan(config=cfg, manifest=manifest, resume=False)

    # Simulate crash recovery: keep first 2 lines + append truncated line
    valid_lines = store_path.read_text(encoding="utf-8").splitlines()[:2]
    store_path.write_text(
        "\n".join(valid_lines) + '\n{"schema_version": "1.0.0", "corrupt": ',
        encoding="utf-8",
    )

    resumed_adapter = _CountingFlakyAdapter()
    resumed_runner = ExperimentRunner(adapter=resumed_adapter, store=JsonlResultStore(store_path))
    resumed_results = await resumed_runner.execute_plan(config=cfg, manifest=manifest, resume=True)
    assert len(resumed_results) == 6
    # Only the 4 remaining runs were executed; first 2 were skipped idempotently
    assert len(resumed_adapter.calls) == 4
    assert len(JsonlResultStore(store_path).read_all(allow_incomplete_tail=False)) == 6


@pytest.mark.asyncio
async def test_empty_comparative_suite(tmp_path: Path) -> None:
    """Verify empty manifest runs cleanly without zero-division errors."""
    empty_manifest = DatasetManifest(
        dataset_id="empty-eval",
        dataset_version="1.0.0",
        description="Empty manifest test.",
        offline_only=True,
        tasks=(),
    )
    reg = build_default_adapter_registry()
    empty_summary = await run_comparative_suite(
        manifest=empty_manifest,
        output_dir=tmp_path / "empty_out",
        adapter_registry=reg,
        conditions=("single_agent_baseline", "ungoverned_multi_agent_baseline"),
    )
    assert empty_summary.conditions["single_agent_baseline"]["total_runs"] == 0


def test_cli_run_resume_and_status(tmp_path: Path) -> None:
    """Verify offline CLI run, resume, and status commands on A and B."""
    cli_out = tmp_path / "cli_out"
    rc1 = cli_main(
        [
            "run",
            "--conditions",
            "single_agent_baseline",
            "ungoverned_multi_agent_baseline",
            "--runs",
            "1",
            "--seed",
            "42",
            "--output-dir",
            str(cli_out),
        ]
    )
    assert rc1 == 0
    rc2 = cli_main(
        [
            "resume",
            "--conditions",
            "single_agent_baseline",
            "ungoverned_multi_agent_baseline",
            "--runs",
            "1",
            "--seed",
            "42",
            "--output-dir",
            str(cli_out),
        ]
    )
    assert rc2 == 0
    rc3 = cli_main(["status", "--output-dir", str(cli_out)])
    assert rc3 == 0

    status_info = inspect_suite_status(output_dir=cli_out)
    assert len(status_info["suites"]) == 1
    assert all(count == 60 for count in status_info["jsonl_files"].values())


def test_unsafe_database_names_rejected() -> None:
    """Verify production and demo database names are rejected fail-closed."""
    for bad in ("enterpriseos", "enterpriseos_demo", "postgres", "other_db"):
        with pytest.raises(RuntimeError, match="Unsafe evaluation database name"):
            validate_disposable_db_name(bad)
    assert validate_disposable_db_name("enterpriseos_eval_abc123") == "enterpriseos_eval_abc123"


@pytest.mark.asyncio
async def test_disposable_eval_database_preseed_and_cleanup(tmp_path: Path) -> None:
    """Verify DisposableEvalDatabase creates, pre-seeds, executes C, and drops DB."""
    mini = _mini_manifest(2)
    db_name_seen = ""
    async with DisposableEvalDatabase() as db:
        db_name_seen = db.db_name
        assert db_name_seen.startswith("enterpriseos_eval_")
        registry = build_default_adapter_registry(session_factory=db.session_factory)
        c_adapter = registry.get("enterpriseos_governed_multi_agent")
        assert isinstance(c_adapter, GovernedEnterpriseOSAdapter)
        await c_adapter.pre_seed()

        summary = await run_comparative_suite(
            manifest=mini,
            output_dir=tmp_path / "c_suite",
            adapter_registry=registry,
            conditions=("enterpriseos_governed_multi_agent",),
            base_seed=42,
            runs_per_task=1,
        )
        assert summary.conditions["enterpriseos_governed_multi_agent"]["total_runs"] == 2
        assert summary.adapter_versions["enterpriseos_governed_multi_agent"] == "1.0.1"

    assert isinstance(SingleAgentBaselineAdapter().adapter_version, str)
    assert isinstance(UngovernedMultiAgentAdapter().adapter_version, str)
    default_id = generate_suite_id(
        dataset_id="d",
        dataset_version="1.0.0",
        dataset_checksum="abc",
        base_seed=42,
        runs_per_task=3,
    )
    tagged_id = generate_suite_id(
        dataset_id="d",
        dataset_version="1.0.0",
        dataset_checksum="abc",
        base_seed=42,
        runs_per_task=3,
        suite_tag="phase-6-7-2",
    )
    assert default_id != tagged_id
