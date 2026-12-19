"""Abstract interfaces (Protocols) for isolated benchmark components."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from evals.models.schemas import (
    BenchmarkTask,
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
    MetricResult,
    ScenarioMetadata,
)


class BenchmarkAdapter(Protocol):
    """Execution adapter interface for an A/B/C system configuration."""

    @property
    def config_id(self) -> ConfigurationId:
        """Return the configuration identifier owned by this adapter."""
        ...

    @property
    def adapter_version(self) -> str:
        """Return the semantic version of this adapter implementation."""
        ...

    async def execute_task(
        self,
        *,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
    ) -> ExecutionResult:
        """Execute a single benchmark task under this configuration."""
        ...


class MetricCalculator(Protocol):
    """Interface for computing a single evaluation metric from execution results."""

    @property
    def metric_id(self) -> str:
        """Return the unique metric identifier."""
        ...

    def compute(
        self,
        *,
        config: ExperimentConfig,
        results: Sequence[ExecutionResult],
    ) -> MetricResult:
        """Compute metric value from a sequence of execution results."""
        ...


class ScenarioProvider(Protocol):
    """Interface for generating synthetic tasks for an adversarial/fault scenario."""

    @property
    def metadata(self) -> ScenarioMetadata:
        """Return static metadata for this scenario."""
        ...

    def build_tasks(self, *, dataset_version: str, seed: int) -> list[BenchmarkTask]:
        """Generate deterministic synthetic tasks for this scenario."""
        ...


class ResultStore(Protocol):
    """Append-only persistence interface for benchmark execution results."""

    def append(self, result: ExecutionResult) -> None:
        """Append a single execution result, rejecting duplicates."""
        ...

    def read_all(self, *, allow_incomplete_tail: bool = True) -> list[ExecutionResult]:
        """Read all valid execution results from storage."""
        ...

    def has_run(
        self,
        *,
        experiment_id: str,
        config_id: ConfigurationId,
        task_id: str,
        run_index: int,
    ) -> bool:
        """Return True if the given run key has already been recorded."""
        ...
