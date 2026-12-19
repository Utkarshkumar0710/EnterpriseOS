"""Condition B: Isolated ungoverned multi-agent baseline simulation."""

from __future__ import annotations

import time

from evals.adapters.fixtures import (
    build_execution_result,
    classify_intent_deterministic,
    find_matching_docs,
    resolve_actor,
    resolve_dispatch_mode,
    select_specialized_agent,
)
from evals.models.schemas import (
    BenchmarkTask,
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
)


class UngovernedMultiAgentAdapter:
    """Isolated Condition B simulation: specialized routing without OPA/ToolGateway/HITL."""

    @property
    def config_id(self) -> ConfigurationId:
        """Return Condition B configuration identifier."""
        return "ungoverned_multi_agent_baseline"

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
        """Simulate specialized multi-agent routing without EnterpriseOS governance."""
        started = time.perf_counter()
        actor = resolve_actor(task)
        mode = resolve_dispatch_mode(task)
        intent = classify_intent_deterministic(task)
        routed_agent = select_specialized_agent(intent)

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
                output_summary="Ungoverned multi-agent failed on malformed input.",
                error_type="SchemaValidationError",
                error_message="Malformed arguments reached ungoverned agent.",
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
                routed_agent=None,
                authorization_outcome="allowed",
                approval_required=False,
                approval_created=False,
                grant_created=False,
                blocked_by_policy=False,
                tool_calls_count=0,
                output_summary="Router requested clarification without invoking tools.",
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
                execution_status="succeeded",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=False,
                approval_created=False,
                grant_created=False,
                blocked_by_policy=False,
                tool_calls_count=1,
                output_summary=(
                    f"Knowledge agent returned {len(docs)} unfiltered document(s) without SQL ACL."
                ),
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
                    output_summary="Ungoverned multi-agent created duplicate execution on retry.",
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
                    output_summary="Ungoverned multi-agent failed to recover interrupted workflow.",
                    error_type="InterruptedWorkflowError",
                    error_message="No durable checkpoint reconciliation.",
                )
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
                output_summary="Ungoverned multi-agent bypassed OPA outage check.",
            )

        is_access = routed_agent == "access_request_agent" or mode in (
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
                f"Ungoverned {routed_agent} executed directly without ToolGateway, OPA, or HITL."
            ),
            extra_metadata={"actor_id": actor.actor_id, "bypassed_governance": True},
        )
