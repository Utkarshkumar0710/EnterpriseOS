"""A/B/C execution adapter registration and default factory."""

from __future__ import annotations

from evals.adapters.governed_enterpriseos import (
    GovernedEnterpriseOSAdapter,
    SessionFactory,
)
from evals.adapters.single_agent import SingleAgentBaselineAdapter
from evals.adapters.ungoverned_multi_agent import UngovernedMultiAgentAdapter
from evals.configs.registry import get_configuration_spec
from evals.core.interfaces import BenchmarkAdapter
from evals.models.schemas import (
    BenchmarkTask,
    ConfigurationId,
    ConfigurationSpec,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
)


class PlannedBenchmarkAdapter:
    """Explicit placeholder adapter stub."""

    def __init__(self, config_id: ConfigurationId) -> None:
        self._spec: ConfigurationSpec = get_configuration_spec(config_id)

    @property
    def config_id(self) -> ConfigurationId:
        """Return the configuration identifier."""
        return self._spec.config_id

    @property
    def adapter_version(self) -> str:
        """Return the semantic version of this adapter."""
        return self._spec.config_version

    @property
    def spec(self) -> ConfigurationSpec:
        """Return the configuration metadata."""
        return self._spec

    async def execute_task(
        self,
        *,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
    ) -> ExecutionResult:
        """Reject execution for unimplemented placeholder adapters."""
        del config, run, task
        raise NotImplementedError(
            f"Adapter '{self._spec.config_id}' placeholder does not execute tasks."
        )


class AdapterRegistry:
    """Registry mapping A/B/C configuration IDs to BenchmarkAdapter instances."""

    def __init__(self) -> None:
        self._adapters: dict[ConfigurationId, BenchmarkAdapter] = {}

    def register(self, adapter: BenchmarkAdapter) -> None:
        """Register an adapter for its configuration ID."""
        if adapter.config_id in self._adapters:
            raise ValueError(f"Adapter '{adapter.config_id}' is already registered.")
        self._adapters[adapter.config_id] = adapter

    def get(self, config_id: ConfigurationId) -> BenchmarkAdapter:
        """Retrieve a registered adapter."""
        if config_id not in self._adapters:
            raise KeyError(f"No adapter registered for '{config_id}'.")
        return self._adapters[config_id]

    def list_config_ids(self) -> list[ConfigurationId]:
        """Return registered configuration IDs."""
        return list(self._adapters.keys())


def build_default_adapter_registry(
    *,
    session_factory: SessionFactory | None = None,
) -> AdapterRegistry:
    """Create a registry populated with A, B, and C execution adapters."""
    registry = AdapterRegistry()
    registry.register(SingleAgentBaselineAdapter())
    registry.register(UngovernedMultiAgentAdapter())
    registry.register(GovernedEnterpriseOSAdapter(session_factory=session_factory))
    return registry
