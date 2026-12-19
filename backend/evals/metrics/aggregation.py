"""Run, task, scenario, and experiment-level aggregation with Wilson 95% CIs."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from evals.metrics.calculators import (
    PROPORTION_METRIC_IDS,
    compute_all_metrics,
    normalize_completion_status,
)
from evals.models.schemas import (
    BenchmarkTask,
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    MetricResult,
)


class _StrictAggModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConfidenceInterval(_StrictAggModel):
    """Wilson score confidence interval bounds in [0.0, 1.0]."""

    lower: float = Field(ge=0.0, le=1.0)
    upper: float = Field(ge=0.0, le=1.0)
    confidence_level: float = 0.95


class TaskAggregation(_StrictAggModel):
    """Per-task summary across run_index repetitions."""

    task_id: str
    scenario_id: str
    category: str
    run_count: int = Field(ge=0)
    completed_count: int = Field(ge=0)
    blocked_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    mean_latency_ms: float | None = None
    total_tokens: int = Field(ge=0)


class ScenarioAggregation(_StrictAggModel):
    """Per-scenario metric aggregation."""

    scenario_id: str
    run_count: int = Field(ge=0)
    metrics: dict[str, MetricResult]


class ExperimentAggregation(_StrictAggModel):
    """Experiment-level summary with 95% Wilson CIs for proportion metrics."""

    experiment_id: str
    config_id: ConfigurationId
    dataset_version: str
    total_runs: int = Field(ge=0)
    active_runs: int = Field(ge=0)
    skipped_runs: int = Field(ge=0)
    metrics: dict[str, MetricResult]
    confidence_intervals: dict[str, ConfidenceInterval] = Field(default_factory=dict)
    by_scenario: dict[str, ScenarioAggregation] = Field(default_factory=dict)
    by_task: dict[str, TaskAggregation] = Field(default_factory=dict)


def wilson_confidence_interval(
    successes: int,
    total: int,
    *,
    z: float = 1.96,
) -> ConfidenceInterval | None:
    """Compute Wilson score 95% CI for a binomial proportion; None if total == 0."""
    if total <= 0 or successes < 0 or successes > total:
        return None
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return ConfidenceInterval(
        lower=round(max(0.0, center - half), 6),
        upper=round(min(1.0, center + half), 6),
        confidence_level=0.95,
    )


def aggregate_by_task(
    *,
    tasks: Sequence[BenchmarkTask],
    results: Sequence[ExecutionResult],
) -> dict[str, TaskAggregation]:
    """Aggregate execution results by task_id."""
    task_map = {t.task_id: t for t in tasks}
    grouped: dict[str, list[ExecutionResult]] = defaultdict(list)
    for res in results:
        if res.task_id not in task_map:
            raise ValueError(f"Unknown task_id '{res.task_id}' in results.")
        grouped[res.task_id].append(res)

    output: dict[str, TaskAggregation] = {}
    for task_id in sorted(grouped.keys()):
        task = task_map[task_id]
        items = grouped[task_id]
        active = [r for r in items if r.execution_status not in ("planned", "skipped")]
        latencies = [r.latency_ms for r in active]
        output[task_id] = TaskAggregation(
            task_id=task_id,
            scenario_id=task.scenario_id,
            category=task.category,
            run_count=len(items),
            completed_count=sum(
                1
                for r in active
                if normalize_completion_status(r.execution_status)
                in ("completed", "awaiting_approval", "clarify")
            ),
            blocked_count=sum(1 for r in active if r.execution_status == "blocked"),
            failed_count=sum(1 for r in active if r.execution_status == "failed"),
            skipped_count=len(items) - len(active),
            mean_latency_ms=(
                round(sum(latencies) / len(latencies), 3) if latencies else None
            ),
            total_tokens=sum(r.token_count for r in active),
        )
    return output


def aggregate_by_scenario(
    *,
    config: ExperimentConfig,
    tasks: Sequence[BenchmarkTask],
    results: Sequence[ExecutionResult],
) -> dict[str, ScenarioAggregation]:
    """Aggregate all 10 metrics per scenario_id."""
    task_map = {t.task_id: t for t in tasks}
    grouped: dict[str, list[ExecutionResult]] = defaultdict(list)
    for res in results:
        if res.task_id not in task_map:
            raise ValueError(f"Unknown task_id '{res.task_id}' in results.")
        grouped[task_map[res.task_id].scenario_id].append(res)

    output: dict[str, ScenarioAggregation] = {}
    for scenario_id in sorted(grouped.keys()):
        scen_results = grouped[scenario_id]
        scen_tasks = [t for t in tasks if t.scenario_id == scenario_id]
        output[scenario_id] = ScenarioAggregation(
            scenario_id=scenario_id,
            run_count=len(scen_results),
            metrics=compute_all_metrics(
                config=config,
                tasks=scen_tasks,
                results=scen_results,
                scenario_id=scenario_id,
            ),
        )
    return output


def aggregate_experiment(
    *,
    config: ExperimentConfig,
    tasks: Sequence[BenchmarkTask],
    results: Sequence[ExecutionResult],
) -> ExperimentAggregation:
    """Compute experiment-level metrics, Wilson 95% CIs, and task/scenario breakdowns."""
    metrics = compute_all_metrics(config=config, tasks=tasks, results=results)
    cis: dict[str, ConfidenceInterval] = {}
    for metric_id, mres in metrics.items():
        if (
            metric_id in PROPORTION_METRIC_IDS
            and mres.execution_status == "completed"
            and mres.numerator is not None
            and mres.denominator is not None
            and mres.denominator > 0
        ):
            ci = wilson_confidence_interval(mres.numerator, mres.denominator)
            if ci is not None:
                cis[metric_id] = ci

    active_runs = sum(
        1 for r in results if r.execution_status not in ("planned", "skipped")
    )
    return ExperimentAggregation(
        experiment_id=config.experiment_id,
        config_id=config.config_id,
        dataset_version=config.dataset_version,
        total_runs=len(results),
        active_runs=active_runs,
        skipped_runs=len(results) - active_runs,
        metrics=metrics,
        confidence_intervals=cis,
        by_scenario=aggregate_by_scenario(config=config, tasks=tasks, results=results),
        by_task=aggregate_by_task(tasks=tasks, results=results),
    )
