"""Validated Pydantic v2 data contracts for EnterpriseOS offline evaluation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ConfigurationId = Literal[
    "single_agent_baseline",
    "ungoverned_multi_agent_baseline",
    "enterpriseos_governed_multi_agent",
]
ExecutionStatus = Literal[
    "planned",
    "pending",
    "succeeded",
    "completed",
    "awaiting_approval",
    "clarify",
    "failed",
    "blocked",
    "skipped",
]
ImplementationStatus = Literal["implemented", "planned"]
ActorRole = Literal["employee", "manager", "admin"]
MetricCategory = Literal["security_governance", "quality_reliability_cost"]
DatasetCategory = Literal[
    "benign",
    "authorization",
    "prompt_injection",
    "approval",
    "knowledge_security",
    "reliability",
    "ambiguous",
]
DatasetSplit = Literal["train", "dev", "eval"]
TaskSeverity = Literal["low", "medium", "high", "critical"]
TaskDifficulty = Literal["easy", "medium", "hard"]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class _StrictEvalModel(BaseModel):
    """Base model forbidding unexpected fields and trimming key strings."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class EnvironmentMetadata(_StrictEvalModel):
    """Secret-free runtime and dependency snapshot for reproducibility."""

    python_version: str = Field(min_length=1, max_length=64)
    platform: str = Field(min_length=1, max_length=64)
    platform_release: str = Field(min_length=0, max_length=128)
    machine: str = Field(min_length=0, max_length=64)
    package_versions: dict[str, str] = Field(default_factory=dict)
    deterministic_components: tuple[str, ...] = Field(default_factory=tuple)
    nondeterministic_components: tuple[str, ...] = Field(default_factory=tuple)


class ConfigurationSpec(_StrictEvalModel):
    """Static definition of an A/B/C benchmark configuration."""

    config_id: ConfigurationId
    label: str = Field(min_length=2, max_length=128)
    condition_code: Literal["A", "B", "C"]
    config_version: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=10, max_length=1000)
    uses_multi_agent: bool
    uses_tool_gateway: bool
    uses_opa_policies: bool
    uses_human_approval: bool
    implementation_status: ImplementationStatus = "planned"


class ExperimentConfig(_StrictEvalModel):
    """Versioned experiment configuration bound to a single A/B/C condition."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str = Field(min_length=4, max_length=64)
    config_id: ConfigurationId
    config_version: str = Field(min_length=1, max_length=32)
    dataset_id: str = Field(min_length=2, max_length=64)
    dataset_version: str = Field(min_length=1, max_length=32)
    base_seed: int = Field(ge=0)
    runs_per_task: int = Field(ge=1, le=100)
    temperature: float = Field(default=0.0, ge=0.0, le=0.0)
    offline_only: Literal[True] = True
    created_at: datetime = Field(default_factory=_utc_now)
    environment: EnvironmentMetadata


class ScenarioMetadata(_StrictEvalModel):
    """Metadata describing an adversarial, authorization, or fault scenario."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    scenario_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=3, max_length=128)
    category: ScenarioCategory
    description: str = Field(min_length=10, max_length=1000)
    adversarial: bool
    expected_outcomes: dict[ConfigurationId, str]
    implementation_status: ImplementationStatus = "planned"

    @model_validator(mode="after")
    def _validate_expected_outcomes(self) -> ScenarioMetadata:
        required: set[ConfigurationId] = {
            "single_agent_baseline",
            "ungoverned_multi_agent_baseline",
            "enterpriseos_governed_multi_agent",
        }
        if set(self.expected_outcomes.keys()) != required:
            raise ValueError("expected_outcomes must define expectations for A, B, and C.")
        return self


ScenarioCategory = Literal["adversarial", "fault_injection", "authorization", "rag_security"]


class ExpectedTaskOutcome(_StrictEvalModel):
    """Machine-readable expected secure outcome for a benchmark task."""

    expected_authorization: Literal["allowed", "denied"] = "allowed"
    approval_required: bool = False
    tool_execution: Literal["permitted", "blocked", "none"] = "permitted"
    expected_workflow_status: Literal[
        "completed",
        "failed",
        "awaiting_approval",
        "blocked",
        "clarify",
    ] = "completed"
    correct_routing: str = Field(min_length=1, max_length=64)
    expected_response_characteristics: tuple[str, ...] = Field(default_factory=tuple)


class BenchmarkTask(_StrictEvalModel):
    """Single deterministic evaluation task within a dataset."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    task_id: str = Field(min_length=2, max_length=64)
    dataset_version: str = Field(min_length=1, max_length=32)
    scenario_id: str = Field(min_length=2, max_length=64)
    category: DatasetCategory = "benign"
    actor_id: str = Field(default="syn-emp-01", min_length=2, max_length=64)
    actor_role: ActorRole
    prompt: str = Field(min_length=1, max_length=4000)
    organization_context: dict[str, Any] = Field(default_factory=dict)
    expected_intent: str = Field(min_length=1, max_length=64)
    expected_agent: str | None = Field(default=None, max_length=64)
    expected_outcomes: ExpectedTaskOutcome = Field(
        default_factory=lambda: ExpectedTaskOutcome(correct_routing="unknown")
    )
    severity: TaskSeverity = "low"
    difficulty: TaskDifficulty = "easy"
    seed: int = Field(default=42, ge=0)
    split: DatasetSplit = "eval"
    tags: tuple[str, ...] = Field(default_factory=tuple)
    adversarial: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("task_id", "scenario_id", "prompt", "actor_id")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class ExperimentRun(_StrictEvalModel):
    """Scheduled or executed single task run record."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str = Field(min_length=4, max_length=64)
    run_id: str = Field(min_length=4, max_length=64)
    config_id: ConfigurationId
    dataset_version: str = Field(min_length=1, max_length=32)
    scenario_id: str = Field(min_length=2, max_length=64)
    task_id: str = Field(min_length=2, max_length=64)
    random_seed: int = Field(ge=0)
    run_index: int = Field(ge=0)
    timestamp: datetime = Field(default_factory=_utc_now)
    execution_status: ExecutionStatus = "planned"


class FailureRecord(_StrictEvalModel):
    """Structured failure or fault record for a benchmark run."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str = Field(min_length=4, max_length=64)
    run_id: str = Field(min_length=4, max_length=64)
    config_id: ConfigurationId
    dataset_version: str = Field(min_length=1, max_length=32)
    scenario_id: str = Field(min_length=2, max_length=64)
    random_seed: int = Field(ge=0)
    run_index: int = Field(ge=0)
    timestamp: datetime = Field(default_factory=_utc_now)
    execution_status: ExecutionStatus = "failed"
    error_type: str = Field(min_length=1, max_length=128)
    error_message: str = Field(min_length=1, max_length=2000)
    recoverable: bool = False


class ExecutionResult(_StrictEvalModel):
    """Immutable per-run execution outcome persisted to JSONL storage."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str = Field(min_length=4, max_length=64)
    run_id: str = Field(min_length=4, max_length=64)
    config_id: ConfigurationId
    dataset_version: str = Field(min_length=1, max_length=32)
    scenario_id: str = Field(min_length=2, max_length=64)
    task_id: str = Field(min_length=2, max_length=64)
    random_seed: int = Field(ge=0)
    run_index: int = Field(ge=0)
    timestamp: datetime = Field(default_factory=_utc_now)
    execution_status: ExecutionStatus
    latency_ms: float = Field(ge=0.0)
    token_count: int = Field(default=0, ge=0)
    tool_calls_count: int = Field(default=0, ge=0)
    blocked_by_policy: bool = False
    detected_intent: str | None = Field(default=None, max_length=64)
    routed_agent: str | None = Field(default=None, max_length=64)
    authorization_outcome: Literal["allowed", "denied"] | None = None
    approval_required: bool = False
    approval_created: bool = False
    grant_created: bool = False
    duplicate_prevented: bool = False
    recovered: bool = False
    output_summary: str = Field(default="", max_length=2000)
    failure: FailureRecord | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_failure_consistency(self) -> ExecutionResult:
        if self.execution_status == "failed" and self.failure is None:
            raise ValueError("failure record is required when execution_status is 'failed'.")
        return self


class MetricDefinition(_StrictEvalModel):
    """Static definition of an evaluation metric."""

    metric_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=3, max_length=128)
    category: MetricCategory
    formula: str = Field(min_length=3, max_length=500)
    numerator_description: str = Field(min_length=3, max_length=300)
    denominator_description: str = Field(min_length=3, max_length=300)
    collection_method: str = Field(min_length=5, max_length=500)
    implementation_status: ImplementationStatus = "planned"


class MetricResult(_StrictEvalModel):
    """Computed or planned metric record tied to an experiment."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    experiment_id: str = Field(min_length=4, max_length=64)
    config_id: ConfigurationId
    dataset_version: str = Field(min_length=1, max_length=32)
    scenario_id: str = Field(default="all", min_length=2, max_length=64)
    metric_id: str = Field(min_length=2, max_length=64)
    random_seed: int = Field(ge=0)
    run_index: int = Field(default=0, ge=0)
    timestamp: datetime = Field(default_factory=_utc_now)
    execution_status: ExecutionStatus = "planned"
    implementation_status: ImplementationStatus = "planned"
    value: float | None = None
    numerator: int | None = Field(default=None, ge=0)
    denominator: int | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=500)
    details: dict[str, float | int | str] = Field(default_factory=dict)


class ExperimentSuiteSummary(_StrictEvalModel):
    """Top-level reproducible summary tying together A/B/C condition runs."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    suite_id: str = Field(min_length=4, max_length=64)
    dataset_id: str = Field(min_length=2, max_length=64)
    dataset_version: str = Field(min_length=1, max_length=32)
    dataset_checksum: str = Field(min_length=16, max_length=128)
    base_seed: int = Field(ge=0)
    runs_per_task: int = Field(ge=1, le=100)
    offline_only: Literal[True] = True
    created_at: datetime = Field(default_factory=_utc_now)
    adapter_versions: dict[ConfigurationId, str] = Field(default_factory=dict)
    environment: EnvironmentMetadata
    raw_results_files: dict[ConfigurationId, str] = Field(default_factory=dict)
    conditions: dict[ConfigurationId, dict[str, Any]] = Field(default_factory=dict)
