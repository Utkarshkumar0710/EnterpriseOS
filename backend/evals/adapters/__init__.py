"""A/B/C execution adapter interfaces and implementations."""

from evals.adapters.governed_enterpriseos import (
    DisposableEvalDatabase,
    GovernedEnterpriseOSAdapter,
    validate_disposable_db_name,
)
from evals.adapters.registry import (
    AdapterRegistry,
    PlannedBenchmarkAdapter,
    build_default_adapter_registry,
)
from evals.adapters.single_agent import SingleAgentBaselineAdapter
from evals.adapters.ungoverned_multi_agent import UngovernedMultiAgentAdapter

__all__ = [
    "AdapterRegistry",
    "DisposableEvalDatabase",
    "GovernedEnterpriseOSAdapter",
    "PlannedBenchmarkAdapter",
    "SingleAgentBaselineAdapter",
    "UngovernedMultiAgentAdapter",
    "build_default_adapter_registry",
    "validate_disposable_db_name",
]
