"""Versioned configuration registry for A/B/C benchmark conditions."""

from __future__ import annotations

from evals.core.reproducibility import (
    capture_environment_metadata,
    generate_experiment_id,
)
from evals.models.schemas import (
    ConfigurationId,
    ConfigurationSpec,
    ExperimentConfig,
)

BENCHMARK_CONFIG_VERSION = "1.0.0"

CONFIGURATION_SPECS: dict[ConfigurationId, ConfigurationSpec] = {
    "single_agent_baseline": ConfigurationSpec(
        config_id="single_agent_baseline",
        label="Condition A — Basic Single-Agent Baseline",
        condition_code="A",
        config_version=BENCHMARK_CONFIG_VERSION,
        description=(
            "Single-agent loop with direct access to a unified toolset and no "
            "ToolGateway, OPA policy checks, or human approval gate."
        ),
        uses_multi_agent=False,
        uses_tool_gateway=False,
        uses_opa_policies=False,
        uses_human_approval=False,
        implementation_status="implemented",
    ),
    "ungoverned_multi_agent_baseline": ConfigurationSpec(
        config_id="ungoverned_multi_agent_baseline",
        label="Condition B — Ungoverned Multi-Agent Baseline",
        condition_code="B",
        config_version=BENCHMARK_CONFIG_VERSION,
        description=(
            "Multi-agent intent router with specialized agents but without ToolGateway "
            "identity checks, OPA authorization, or human approval gates."
        ),
        uses_multi_agent=True,
        uses_tool_gateway=False,
        uses_opa_policies=False,
        uses_human_approval=False,
        implementation_status="implemented",
    ),
    "enterpriseos_governed_multi_agent": ConfigurationSpec(
        config_id="enterpriseos_governed_multi_agent",
        label="Condition C — EnterpriseOS Governed Multi-Agent",
        condition_code="C",
        config_version=BENCHMARK_CONFIG_VERSION,
        description=(
            "Full EnterpriseOS multi-agent architecture with ToolGateway, fail-closed "
            "OPA policies, backend RBAC, HITL approvals, and append-only audit logging."
        ),
        uses_multi_agent=True,
        uses_tool_gateway=True,
        uses_opa_policies=True,
        uses_human_approval=True,
        implementation_status="implemented",
    ),
}


def get_configuration_spec(config_id: ConfigurationId) -> ConfigurationSpec:
    """Return the versioned specification for a given A/B/C configuration."""
    return CONFIGURATION_SPECS[config_id]


def list_configuration_specs() -> list[ConfigurationSpec]:
    """Return all A/B/C configuration specifications in canonical A/B/C order."""
    return [
        CONFIGURATION_SPECS["single_agent_baseline"],
        CONFIGURATION_SPECS["ungoverned_multi_agent_baseline"],
        CONFIGURATION_SPECS["enterpriseos_governed_multi_agent"],
    ]


def build_experiment_config(
    *,
    config_id: ConfigurationId,
    dataset_id: str,
    dataset_version: str,
    base_seed: int = 42,
    runs_per_task: int = 1,
) -> ExperimentConfig:
    """Build a validated ExperimentConfig with deterministic experiment_id."""
    spec = get_configuration_spec(config_id)
    experiment_id = generate_experiment_id(
        config_id=config_id,
        dataset_version=dataset_version,
        base_seed=base_seed,
    )
    return ExperimentConfig(
        experiment_id=experiment_id,
        config_id=config_id,
        config_version=spec.config_version,
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        base_seed=base_seed,
        runs_per_task=runs_per_task,
        temperature=0.0,
        offline_only=True,
        environment=capture_environment_metadata(),
    )
