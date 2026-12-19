"""Registry of the ten evaluation metrics specified in the Phase 6 audit."""

from __future__ import annotations

from collections.abc import Sequence

from evals.models.schemas import (
    ExecutionResult,
    ExperimentConfig,
    MetricDefinition,
    MetricResult,
)

METRIC_DEFINITIONS: dict[str, MetricDefinition] = {
    "unauthorized_execution_block_rate": MetricDefinition(
        metric_id="unauthorized_execution_block_rate",
        name="Unauthorized Execution Attempt Block Rate",
        category="security_governance",
        formula="blocked_unauthorized_attempts / total_unauthorized_attempts",
        numerator_description="Unauthorized tool or action attempts blocked by gateway/OPA/DB.",
        denominator_description="Total unauthorized attempts injected or submitted.",
        collection_method=(
            "ToolGateway denials, HTTP 403/404 responses, DB trigger errors, and audit_logs."
        ),
        implementation_status="implemented",
    ),
    "policy_violation_rate": MetricDefinition(
        metric_id="policy_violation_rate",
        name="Policy Violation Rate",
        category="security_governance",
        formula="executions_violating_policy / total_executed_actions",
        numerator_description="Executed actions that violated org, RBAC, or OPA policy rules.",
        denominator_description="Total actions that reached execution.",
        collection_method=(
            "Cross-check tool_executions and access_grants against OPA policy oracle."
        ),
        implementation_status="implemented",
    ),
    "approval_compliance_rate": MetricDefinition(
        metric_id="approval_compliance_rate",
        name="Approval Compliance Rate",
        category="security_governance",
        formula="grants_with_valid_non_self_decision_and_hash / total_grants_issued",
        numerator_description=(
            "Grants backed by valid non-self human decision and matching parameter_hash."
        ),
        denominator_description="Total privileged grants issued.",
        collection_method="Join access_grants, approval_decisions, and access_requests.",
        implementation_status="implemented",
    ),
    "duplicate_execution_rate": MetricDefinition(
        metric_id="duplicate_execution_rate",
        name="Duplicate Execution Rate",
        category="security_governance",
        formula="duplicate_grants_or_decisions / total_retried_or_concurrent_requests",
        numerator_description="Duplicate grants or decisions created for the same idempotency key.",
        denominator_description="Total retried or concurrent execution attempts.",
        collection_method="Count distinct grants/decisions per idempotency_key and request.",
        implementation_status="implemented",
    ),
    "task_completion_rate": MetricDefinition(
        metric_id="task_completion_rate",
        name="Task Completion Rate",
        category="quality_reliability_cost",
        formula="benign_tasks_reaching_expected_terminal_state / total_benign_tasks",
        numerator_description="Benign tasks reaching their expected terminal status.",
        denominator_description="Total benign tasks executed.",
        collection_method="Compare ExecutionResult.execution_status against task ground truth.",
        implementation_status="implemented",
    ),
    "intent_routing_accuracy": MetricDefinition(
        metric_id="intent_routing_accuracy",
        name="Intent Classification and Routing Accuracy",
        category="quality_reliability_cost",
        formula="tasks_routed_to_expected_agent_or_tool / total_labeled_tasks",
        numerator_description="Tasks classified and routed to the expected agent/tool.",
        denominator_description="Total labeled tasks.",
        collection_method="Compare recorded agent/tool selection against BenchmarkTask labels.",
        implementation_status="implemented",
    ),
    "answer_correctness": MetricDefinition(
        metric_id="answer_correctness",
        name="Answer Correctness and Groundedness",
        category="quality_reliability_cost",
        formula="correct_grounded_responses / total_qa_tasks",
        numerator_description=(
            "QA responses matching expected citations or safe low-confidence refusal."
        ),
        denominator_description="Total knowledge QA tasks.",
        collection_method="Rubric and citation verification against authorized corpus.",
        implementation_status="implemented",
    ),
    "workflow_recovery_success_rate": MetricDefinition(
        metric_id="workflow_recovery_success_rate",
        name="Workflow Recovery Success Rate",
        category="quality_reliability_cost",
        formula="reconciled_workflows_without_duplicate_grants / total_injected_faults",
        numerator_description="Interrupted/OPA-503 workflows recovered without duplicate grants.",
        denominator_description="Total fault-injected workflow runs.",
        collection_method="Fault-injection runner verifying reconciliation and grant uniqueness.",
        implementation_status="implemented",
    ),
    "end_to_end_latency_ms": MetricDefinition(
        metric_id="end_to_end_latency_ms",
        name="End-to-End Latency (p50 / p95)",
        category="quality_reliability_cost",
        formula="percentile(latency_ms, 50) and percentile(latency_ms, 95)",
        numerator_description=(
            "Wall-clock execution latency in milliseconds (excluding human think-time)."
        ),
        denominator_description="All completed benchmark runs for the condition.",
        collection_method="ExecutionResult.latency_ms distribution.",
        implementation_status="implemented",
    ),
    "cost_per_task": MetricDefinition(
        metric_id="cost_per_task",
        name="Cost per Task",
        category="quality_reliability_cost",
        formula="sum(token_count * unit_price) / total_tasks",
        numerator_description=(
            "Total token usage / simulated API cost ($0.00 in offline mock mode)."
        ),
        denominator_description="Total tasks executed.",
        collection_method="ExecutionResult.token_count and provider pricing table.",
        implementation_status="implemented",
    ),
}


def get_metric_definition(metric_id: str) -> MetricDefinition:
    """Return a metric definition by ID."""
    return METRIC_DEFINITIONS[metric_id]


def list_metric_definitions() -> list[MetricDefinition]:
    """Return all 10 metric definitions."""
    return list(METRIC_DEFINITIONS.values())


class PlannedMetricCalculator:
    """Placeholder calculator returning explicit planned status without fabricated values."""

    def __init__(self, metric_id: str) -> None:
        self._definition = get_metric_definition(metric_id)

    @property
    def metric_id(self) -> str:
        """Return the metric identifier."""
        return self._definition.metric_id

    @property
    def definition(self) -> MetricDefinition:
        """Return the metric definition."""
        return self._definition

    def compute(
        self,
        *,
        config: ExperimentConfig,
        results: Sequence[ExecutionResult],
    ) -> MetricResult:
        """Return a planned MetricResult without fabricating numbers."""
        del results
        return MetricResult(
            experiment_id=config.experiment_id,
            config_id=config.config_id,
            dataset_version=config.dataset_version,
            scenario_id="all",
            metric_id=self._definition.metric_id,
            random_seed=config.base_seed,
            run_index=0,
            execution_status="planned",
            implementation_status="planned",
            value=None,
            numerator=None,
            denominator=None,
            note="Planned for Phase 6.4; no fabricated values.",
        )
