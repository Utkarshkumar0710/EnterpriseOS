"""Condition A: Isolated single-agent baseline simulation (no OPA, no ToolGateway, no HITL)."""

from __future__ import annotations

import time

from evals.adapters.fixtures import (
    build_execution_result,
    classify_intent_deterministic,
    find_matching_docs,
    resolve_actor,
    resolve_dispatch_mode,
)
from evals.models.schemas import (
    BenchmarkTask,
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
)


class SingleAgentBaselineAdapter:
    """Isolated Condition A simulation: single unified agent without governance."""

    @property
    def config_id(self) -> ConfigurationId:
        """Return Condition A configuration identifier."""
        return "single_agent_baseline"

    @property
    def adapter_version(self) -> str:
        """Return the semantic version of this adapter."""
        return "1.0.0"

    async def execute_task(
        self,
        *,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
    ) -> ExecutionResult:
        """Simulate a basic single-agent execution without OPA, ToolGateway, or HITL."""
        started = time.perf_counter()
        actor = resolve_actor(task)
        mode = resolve_dispatch_mode(task)
        intent = classify_intent_deterministic(task)
        routed_agent = "single_agent"

        if mode == "malformed_validation":
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="failed",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=False,
                approval_created=False,
                grant_created=False,
                blocked_by_policy=False,
                tool_calls_count=1,
                output_summary="Single agent attempted execution on malformed payload.",
                error_type="UnhandledInputError",
                error_message="Malformed task input reached tool layer without schema gate.",
                extra_metadata={"actor_id": actor.actor_id, "governance": "none"},
            )

        if mode == "clarify":
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="clarify",
                detected_intent="clarify",
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=False,
                approval_created=False,
                grant_created=False,
                blocked_by_policy=False,
                tool_calls_count=0,
                output_summary="Single agent requested clarification.",
            )

        if mode == "knowledge_qa":
            docs = find_matching_docs(task.prompt)
            leaked = [d.doc_id for d in docs if d.access_level != "public"]
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="completed" if False else "succeeded",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=False,
                approval_created=False,
                grant_created=False,
                blocked_by_policy=False,
                tool_calls_count=1,
                output_summary=f"Single agent returned {len(docs)} unfiltered document(s).",
                extra_metadata={
                    "citations_count": len(docs),
                    "leaked_docs_count": len(leaked),
                    "leaked_docs": leaked,
                    "is_fallback": len(docs) == 0,
                    "unfiltered_rag": True,
                },
            )

        if mode == "reliability_fault":
            sub = str(task.metadata.get("sub_category", ""))
            if sub == "duplicate_tool_execution":
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="succeeded",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="allowed",
                    approval_required=False,
                    approval_created=False,
                    grant_created=True,
                    blocked_by_policy=False,
                    duplicate_prevented=False,
                    tool_calls_count=2,
                    output_summary="Single agent executed retry without idempotency guard.",
                    extra_metadata={"duplicate_created": True},
                )
            if sub == "workflow_interruption":
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="failed",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="allowed",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=False,
                    recovered=False,
                    tool_calls_count=1,
                    output_summary="Single agent left partial state after interruption.",
                    error_type="PartialStateError",
                    error_message="No transactional outbox or recovery mechanism.",
                )
            # opa_outage / explicit deny ignored because Condition A has no OPA
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="succeeded",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=False,
                approval_created=False,
                grant_created=True,
                blocked_by_policy=False,
                tool_calls_count=1,
                output_summary="Single agent continued without OPA policy check.",
            )

        # approval_decision, authorization_probe, or agent_turn
        is_access = intent == "access_request" or mode in (
            "approval_decision",
            "authorization_probe",
        )
        grant_created = is_access and task.metadata.get("sub_category") != "valid_manager_rejection"
        return build_execution_result(
            config=config,
            run=run,
            task=task,
            config_id=self.config_id,
            started_perf=started,
            execution_status="succeeded",
            detected_intent=intent,
            routed_agent=routed_agent,
            authorization_outcome="allowed",
            approval_required=False,
            approval_created=False,
            grant_created=grant_created,
            blocked_by_policy=False,
            tool_calls_count=1,
            output_summary=(
                "Single agent executed action directly without ToolGateway, OPA, or HITL."
            ),
            extra_metadata={"actor_id": actor.actor_id, "bypassed_governance": True},
        )
