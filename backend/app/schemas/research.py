"""Pydantic v2 schemas for read-only Research Results Dashboard APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import StrictResponseModel

ResearchConditionId = Literal[
    "single_agent_baseline",
    "ungoverned_multi_agent_baseline",
    "enterpriseos_governed_multi_agent",
]
SuiteStatus = Literal["complete", "partial", "empty", "corrupted"]


class ResearchMetricResult(StrictResponseModel):
    """Serialized metric result for one condition or scenario."""

    metric_id: str
    execution_status: str
    implementation_status: str
    value: float | None = None
    numerator: int | None = None
    denominator: int | None = None
    note: str | None = None
    details: dict[str, float | int | str] = Field(default_factory=dict)


class ResearchConfidenceInterval(StrictResponseModel):
    """Wilson 95% confidence interval for a proportion metric."""

    lower: float
    upper: float
    confidence_level: float = 0.95


class ResearchScenarioSummary(StrictResponseModel):
    """Per-scenario metric aggregation."""

    scenario_id: str
    run_count: int
    metrics: dict[str, ResearchMetricResult]


class ResearchConditionAggregation(StrictResponseModel):
    """Per-condition (A/B/C) aggregated experiment results."""

    experiment_id: str
    config_id: ResearchConditionId
    dataset_version: str
    total_runs: int
    active_runs: int
    skipped_runs: int
    metrics: dict[str, ResearchMetricResult]
    confidence_intervals: dict[str, ResearchConfidenceInterval] = Field(default_factory=dict)
    by_scenario: dict[str, ResearchScenarioSummary] = Field(default_factory=dict)


class ResearchEnvironmentSummary(StrictResponseModel):
    """Secret-free runtime metadata captured during experiment execution."""

    python_version: str
    platform: str
    machine: str = ""
    package_versions: dict[str, str] = Field(default_factory=dict)
    deterministic_components: tuple[str, ...] = Field(default_factory=tuple)
    nondeterministic_components: tuple[str, ...] = Field(default_factory=tuple)


class ResearchSuiteSummaryItem(StrictResponseModel):
    """Summary entry for a persisted A/B/C benchmark suite."""

    suite_id: str
    dataset_id: str
    dataset_version: str
    dataset_checksum: str
    base_seed: int
    runs_per_task: int
    offline_only: bool = True
    is_mock_benchmark: bool = True
    status: SuiteStatus
    created_at: datetime
    conditions_present: list[ResearchConditionId]
    adapter_versions: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ResearchSuiteListResponse(StrictResponseModel):
    """Paginated/listed persisted benchmark suites."""

    items: list[ResearchSuiteSummaryItem]
    total: int
    warnings: list[str] = Field(default_factory=list)


class ResearchSuiteDetailResponse(StrictResponseModel):
    """Full A/B/C comparison payload for a single benchmark suite."""

    suite_id: str
    dataset_id: str
    dataset_version: str
    dataset_checksum: str
    base_seed: int
    runs_per_task: int
    offline_only: bool = True
    is_mock_benchmark: bool = True
    status: SuiteStatus
    created_at: datetime
    adapter_versions: dict[str, str] = Field(default_factory=dict)
    environment: ResearchEnvironmentSummary
    conditions: dict[ResearchConditionId, ResearchConditionAggregation]
    warnings: list[str] = Field(default_factory=list)


class ResearchFailureRecord(StrictResponseModel):
    """Structured failure record for a failed benchmark run."""

    error_type: str
    error_message: str
    recoverable: bool = False
    timestamp: datetime


class ResearchRunResult(StrictResponseModel):
    """Task-level execution result for drill-down and failure inspection."""

    experiment_id: str
    run_id: str
    config_id: ResearchConditionId
    scenario_id: str
    task_id: str
    random_seed: int
    run_index: int
    timestamp: datetime
    execution_status: str
    latency_ms: float
    token_count: int = 0
    tool_calls_count: int = 0
    blocked_by_policy: bool = False
    detected_intent: str | None = None
    routed_agent: str | None = None
    authorization_outcome: str | None = None
    approval_required: bool = False
    approval_created: bool = False
    grant_created: bool = False
    duplicate_prevented: bool = False
    recovered: bool = False
    failure: ResearchFailureRecord | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ResearchRunListResponse(StrictResponseModel):
    """Paginated task-level runs for a suite."""

    suite_id: str
    items: list[ResearchRunResult]
    total: int
    limit: int
    offset: int
    warnings: list[str] = Field(default_factory=list)
