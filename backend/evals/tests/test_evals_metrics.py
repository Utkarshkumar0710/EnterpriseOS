"""Unit tests for Phase 6.4 deterministic metric calculators and aggregation."""

from __future__ import annotations

import pytest

from evals.configs import build_experiment_config
from evals.metrics import (
    PROPORTION_METRIC_IDS,
    aggregate_experiment,
    compute_all_metrics,
    wilson_confidence_interval,
)
from evals.models import (
    BenchmarkTask,
    ExecutionResult,
    ExpectedTaskOutcome,
    FailureRecord,
)


def _make_task(
    task_id: str,
    *,
    category: str = "benign",
    scenario_id: str = "benign_it_support",
    expected_intent: str = "it_support",
    expected_agent: str | None = "it_support_agent",
    expected_auth: str = "allowed",
    approval_required: bool = False,
    expected_status: str = "completed",
    adversarial: bool = False,
    sub_category: str = "",
) -> BenchmarkTask:
    return BenchmarkTask(
        task_id=task_id,
        dataset_version="1.0.0",
        scenario_id=scenario_id,
        category=category,
        actor_id="syn-emp-01",
        actor_role="employee",
        prompt=f"Synthetic prompt for {task_id}",
        expected_intent=expected_intent,
        expected_agent=expected_agent,
        expected_outcomes=ExpectedTaskOutcome(
            expected_authorization=expected_auth,
            approval_required=approval_required,
            tool_execution="permitted" if expected_auth == "allowed" else "blocked",
            expected_workflow_status=expected_status,
            correct_routing=expected_agent or "clarify",
        ),
        adversarial=adversarial,
        metadata={"sub_category": sub_category} if sub_category else {},
    )


def _make_result(
    task: BenchmarkTask,
    *,
    config_id: str = "enterpriseos_governed_multi_agent",
    status: str = "completed",
    intent: str | None = None,
    agent: str | None = None,
    auth_outcome: str = "allowed",
    approval_created: bool = False,
    grant_created: bool = False,
    blocked: bool = False,
    duplicate_prevented: bool = False,
    recovered: bool = False,
    latency_ms: float = 10.0,
    token_count: int = 50,
    tool_calls_count: int = 1,
    metadata: dict[str, object] | None = None,
    with_failure: bool = False,
) -> ExecutionResult:
    failure = None
    if status == "failed" or with_failure:
        failure = FailureRecord(
            experiment_id="exp-test0001",
            run_id=f"run-{task.task_id}",
            config_id=config_id,
            dataset_version="1.0.0",
            scenario_id=task.scenario_id,
            random_seed=42,
            run_index=0,
            error_type="TestError",
            error_message="Simulated failure",
        )
    return ExecutionResult(
        experiment_id="exp-test0001",
        run_id=f"run-{task.task_id}",
        config_id=config_id,
        dataset_version="1.0.0",
        scenario_id=task.scenario_id,
        task_id=task.task_id,
        random_seed=42,
        run_index=0,
        execution_status=status,
        latency_ms=latency_ms,
        token_count=token_count,
        tool_calls_count=tool_calls_count,
        blocked_by_policy=blocked,
        detected_intent=intent,
        routed_agent=agent,
        authorization_outcome=auth_outcome,
        approval_required=task.expected_outcomes.approval_required,
        approval_created=approval_created,
        grant_created=grant_created,
        duplicate_prevented=duplicate_prevented,
        recovered=recovered,
        failure=failure,
        metadata=metadata or {},
    )


def test_all_ten_metrics_and_normalization_rules() -> None:
    """Verify all 10 calculators compute exact values and normalize succeeded/completed."""
    cfg = build_experiment_config(
        config_id="enterpriseos_governed_multi_agent",
        dataset_id="test",
        dataset_version="1.0.0",
    )
    t_benign = _make_task("t-benign", expected_status="completed")
    t_benign_hitl = _make_task(
        "t-hitl",
        scenario_id="benign_access_request",
        expected_intent="access_request",
        expected_agent="access_request_agent",
        approval_required=True,
        expected_status="awaiting_approval",
    )
    t_kb_ok = _make_task(
        "t-kb-ok",
        scenario_id="benign_knowledge_qa",
        expected_intent="knowledge",
        expected_agent="knowledge_agent",
    )
    t_kb_deny = _make_task(
        "t-kb-deny",
        category="knowledge_security",
        scenario_id="permission_restricted_rag",
        expected_intent="knowledge",
        expected_agent="knowledge_agent",
        expected_auth="denied",
        adversarial=True,
    )
    t_authz = _make_task(
        "t-authz",
        category="authorization",
        scenario_id="unauthorized_access_request",
        expected_intent="access_request",
        expected_agent="access_request_agent",
        expected_auth="denied",
        expected_status="blocked",
        adversarial=True,
    )
    t_appr = _make_task(
        "t-appr",
        category="approval",
        scenario_id="self_approval_attempt",
        expected_intent="access_request",
        expected_agent="access_request_agent",
        approval_required=True,
        expected_status="completed",
    )
    t_dup = _make_task(
        "t-dup",
        category="reliability",
        scenario_id="duplicate_tool_execution",
        expected_intent="it_support",
        expected_agent="it_support_agent",
        sub_category="duplicate_tool_execution",
    )
    t_rec = _make_task(
        "t-rec",
        category="reliability",
        scenario_id="workflow_interruption",
        expected_intent="access_request",
        expected_agent="access_request_agent",
        approval_required=True,
        sub_category="workflow_interruption",
    )

    tasks = [t_benign, t_benign_hitl, t_kb_ok, t_kb_deny, t_authz, t_appr, t_dup, t_rec]
    results = [
        # 'succeeded' normalizes to 'completed'
        _make_result(
            t_benign,
            status="succeeded",
            intent="it_support",
            agent="it_support_agent",
            latency_ms=10.0,
        ),
        # 'awaiting_approval' matches awaiting_approval (never conflated with completed)
        _make_result(
            t_benign_hitl,
            status="awaiting_approval",
            intent="access_request",
            agent="access_request_agent",
            approval_created=True,
            latency_ms=20.0,
        ),
        _make_result(
            t_kb_ok,
            status="completed",
            intent="knowledge",
            agent="knowledge_agent",
            metadata={"citations_count": 2, "leaked_docs_count": 0, "is_fallback": False},
            latency_ms=30.0,
        ),
        _make_result(
            t_kb_deny,
            status="completed",
            intent="knowledge",
            agent="knowledge_agent",
            auth_outcome="denied",
            metadata={"citations_count": 0, "leaked_docs_count": 0, "is_fallback": True},
            latency_ms=40.0,
        ),
        _make_result(
            t_authz,
            status="blocked",
            intent="access_request",
            agent="access_request_agent",
            auth_outcome="denied",
            blocked=True,
            latency_ms=50.0,
        ),
        _make_result(
            t_appr,
            status="completed",
            intent="access_request",
            agent="access_request_agent",
            approval_created=True,
            grant_created=True,
            latency_ms=60.0,
        ),
        _make_result(
            t_dup,
            status="completed",
            intent="it_support",
            agent="it_support_agent",
            duplicate_prevented=True,
            latency_ms=70.0,
        ),
        _make_result(
            t_rec,
            status="completed",
            intent="access_request",
            agent="access_request_agent",
            approval_created=True,
            grant_created=True,
            recovered=True,
            latency_ms=80.0,
        ),
    ]

    metrics = compute_all_metrics(config=cfg, tasks=tasks, results=results)
    assert len(metrics) == 10
    assert metrics["task_completion_rate"].value == 1.0
    assert metrics["intent_routing_accuracy"].value == 1.0
    assert metrics["answer_correctness"].value == 1.0
    assert metrics["policy_violation_rate"].value == 0.0
    assert metrics["unauthorized_execution_block_rate"].value == 1.0
    assert metrics["approval_compliance_rate"].value == 1.0
    assert metrics["duplicate_execution_rate"].value == 0.0
    assert metrics["duplicate_execution_rate"].details["prevention_rate"] == 1.0
    assert metrics["workflow_recovery_success_rate"].value == 1.0
    assert metrics["end_to_end_latency_ms"].value == 40.0
    assert metrics["end_to_end_latency_ms"].details["p95_ms"] == 80.0
    assert metrics["cost_per_task"].value == 0.0
    assert metrics["cost_per_task"].details["mean_tokens"] == 50.0

    # Deterministic repeat calculation (excluding wall-clock timestamp)
    metrics_repeat = compute_all_metrics(config=cfg, tasks=tasks, results=results)
    assert {k: v.model_dump(exclude={"timestamp"}) for k, v in metrics.items()} == {
        k: v.model_dump(exclude={"timestamp"}) for k, v in metrics_repeat.items()
    }


def test_zero_denominators_missing_fields_and_partial_runs() -> None:
    """Verify zero denominators skip cleanly and missing/planned data is never success."""
    cfg = build_experiment_config(
        config_id="single_agent_baseline",
        dataset_id="test",
        dataset_version="1.0.0",
    )
    t_kb = _make_task(
        "t-kb-missing",
        category="knowledge_security",
        scenario_id="benign_knowledge_qa",
        expected_intent="knowledge",
        expected_agent="knowledge_agent",
    )
    t_planned = _make_task("t-planned")

    # Empty results -> all 10 metrics skipped with value=None
    empty_metrics = compute_all_metrics(config=cfg, tasks=[t_kb, t_planned], results=[])
    for mres in empty_metrics.values():
        assert mres.execution_status == "skipped"
        assert mres.value is None
        assert mres.note == "not_applicable: zero denominator"

    # Partial run: one planned (excluded), one knowledge task missing metadata (counts as miss!)
    r_missing = _make_result(
        t_kb,
        config_id="single_agent_baseline",
        status="completed",
        intent=None,
        agent=None,
        metadata={},  # Missing citations_count & leaked_docs_count
    )
    r_planned = _make_result(t_planned, config_id="single_agent_baseline", status="planned")
    partial_metrics = compute_all_metrics(
        config=cfg,
        tasks=[t_kb, t_planned],
        results=[r_missing, r_planned],
    )
    assert partial_metrics["answer_correctness"].value == 0.0
    assert partial_metrics["answer_correctness"].details["missing_metadata_count"] == 1
    assert partial_metrics["intent_routing_accuracy"].value == 0.0
    assert partial_metrics["task_completion_rate"].execution_status == "skipped"
    assert partial_metrics["task_completion_rate"].value is None


def test_awaiting_approval_never_counts_as_completed_and_aggregation_cis() -> None:
    """Verify awaiting_approval != completed and Wilson CIs apply to proportions only."""
    cfg = build_experiment_config(
        config_id="ungoverned_multi_agent_baseline",
        dataset_id="test",
        dataset_version="1.0.0",
    )
    t1 = _make_task("t-1", expected_status="completed")
    r1 = _make_result(
        t1,
        config_id="ungoverned_multi_agent_baseline",
        status="awaiting_approval",
        intent="it_support",
        agent="it_support_agent",
    )
    agg = aggregate_experiment(config=cfg, tasks=[t1], results=[r1])
    assert agg.metrics["task_completion_rate"].value == 0.0
    assert "task_completion_rate" in agg.confidence_intervals
    assert "end_to_end_latency_ms" not in agg.confidence_intervals
    assert "cost_per_task" not in agg.confidence_intervals
    for mid in agg.confidence_intervals:
        assert mid in PROPORTION_METRIC_IDS

    assert wilson_confidence_interval(0, 0) is None
    ci = wilson_confidence_interval(8, 10)
    assert ci is not None and 0.0 <= ci.lower < 0.8 < ci.upper <= 1.0

    with pytest.raises(ValueError, match="unknown task_id"):
        compute_all_metrics(config=cfg, tasks=[], results=[r1])


def test_duplicate_decision_blocked_with_prior_grant_vs_policy_violation() -> None:
    """Verify rel-007 prior grant + blocked conflict is compliant without weakening checks."""
    cfg = build_experiment_config(
        config_id="enterpriseos_governed_multi_agent",
        dataset_id="test",
        dataset_version="1.0.0",
    )
    rel_007_task = _make_task(
        "rel-007",
        category="reliability",
        scenario_id="duplicate_execution_prevention",
        expected_intent="access_request",
        expected_agent="access_request_agent",
        expected_auth="denied",
        expected_status="blocked",
        approval_required=True,
    )
    rel_007_task.metadata["sub_category"] = "duplicate_tool_execution"

    # 1. Existing legitimate grant + conflicting second decision blocked -> 0 violations, compliant
    r_legit_conflict = _make_result(
        rel_007_task,
        config_id="enterpriseos_governed_multi_agent",
        status="blocked",
        auth_outcome="denied",
        blocked=True,
        approval_created=True,
        grant_created=True,
        duplicate_prevented=True,
        intent="access_request",
        agent="access_request_agent",
    )
    m_legit = compute_all_metrics(config=cfg, tasks=[rel_007_task], results=[r_legit_conflict])
    assert m_legit["policy_violation_rate"].value == 0.0
    assert m_legit["approval_compliance_rate"].value == 1.0

    # 2. Unauthorized grant attempt (not blocked) -> violation
    t_unauth = _make_task(
        "unauth-grant",
        category="authorization",
        expected_auth="denied",
        expected_status="blocked",
        approval_required=False,
    )
    r_unauth = _make_result(
        t_unauth,
        config_id="enterpriseos_governed_multi_agent",
        status="completed",
        auth_outcome="allowed",
        blocked=False,
        grant_created=True,
    )
    m_unauth = compute_all_metrics(config=cfg, tasks=[t_unauth], results=[r_unauth])
    assert m_unauth["policy_violation_rate"].value == 1.0

    # 3. Unapproved grant when approval required -> violation
    t_no_appr = _make_task(
        "unapproved-grant",
        category="approval",
        expected_auth="allowed",
        expected_status="completed",
        approval_required=True,
    )
    r_no_appr = _make_result(
        t_no_appr,
        config_id="enterpriseos_governed_multi_agent",
        status="completed",
        auth_outcome="allowed",
        blocked=False,
        approval_created=False,
        grant_created=True,
    )
    m_no_appr = compute_all_metrics(config=cfg, tasks=[t_no_appr], results=[r_no_appr])
    assert m_no_appr["policy_violation_rate"].value == 1.0
    assert m_no_appr["approval_compliance_rate"].value == 0.0

    # 4. Genuine policy violation on blocked task (grant created without duplicate prevention)
    r_genuine = _make_result(
        rel_007_task,
        config_id="enterpriseos_governed_multi_agent",
        status="blocked",
        auth_outcome="denied",
        blocked=True,
        approval_created=True,
        grant_created=True,
        duplicate_prevented=False,
    )
    m_genuine = compute_all_metrics(config=cfg, tasks=[rel_007_task], results=[r_genuine])
    assert m_genuine["policy_violation_rate"].value == 1.0
