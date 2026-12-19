"""Unit tests for LangGraph StateGraph routing, guardrails, and failure modes."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from app.agents.llm import (
    LLMConfigurationError,
    LLMMessage,
    LLMOutputValidationError,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
    LLMUsage,
    MockLLMProvider,
)
from app.agents.nodes import AgentNodes
from app.core.ids import uuid7
from app.security.context import ActorContext
from app.services.exceptions import ServiceUnavailableError
from app.tools.schemas import ToolExecutionResult
from app.workflows.graph import build_assistant_graph, run_assistant_graph
from app.workflows.state import AssistantGraphState, build_sanitized_actor_snapshot


class _FakeToolGateway:
    def __init__(self, *, fail_opa: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self._fail_opa = fail_opa

    async def execute(
        self,
        *,
        actor: ActorContext,
        workflow_execution_id: uuid.UUID,
        agent_name: str,
        tool_name: str,
        arguments: dict[str, Any],
        idempotency_key: str,
    ) -> ToolExecutionResult:
        self.calls.append(
            {
                "actor_user_id": actor.user_id,
                "workflow_execution_id": workflow_execution_id,
                "agent_name": agent_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "idempotency_key": idempotency_key,
            }
        )
        if self._fail_opa:
            raise ServiceUnavailableError("Authorization policy service is unavailable.")

        if tool_name == "knowledge.query":
            output: dict[str, Any] = {
                "answer": "MFA is required for all VPN connections.",
                "citations": [
                    {
                        "chunk_id": str(uuid7()),
                        "document_id": str(uuid7()),
                        "document_title": "VPN Policy",
                        "version": 1,
                        "page_number": 1,
                        "score": 0.91,
                        "snippet": "MFA is required for all VPN connections.",
                    }
                ],
                "confidence": 0.91,
                "is_fallback": False,
            }
        elif tool_name == "tickets.list_own":
            output = {"total": 0, "items": []}
        elif tool_name == "access.list_resources":
            output = {
                "total": 1,
                "items": [{"resource_id": "vpn_corporate", "name": "Corporate VPN"}],
            }
        else:
            output = {}

        return ToolExecutionResult(
            tool_execution_id=uuid7(),
            agent_name=agent_name,
            tool_name=tool_name,
            idempotency_key=idempotency_key,
            replayed=False,
            latency_ms=4.2,
            output=output,
        )


def _actor() -> ActorContext:
    return ActorContext(
        user_id=uuid7(),
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )


def _initial_state(actor: ActorContext, message: str) -> AssistantGraphState:
    return {
        "conversation_id": str(uuid7()),
        "workflow_execution_id": str(uuid7()),
        "actor_snapshot": build_sanitized_actor_snapshot(actor),
        "user_message": message,
        "pending_tool_calls": [],
        "tool_results": [],
        "citations": [],
        "execution_status": "running",
        "step_count": 0,
        "error_code": None,
        "error_message": None,
    }


async def test_graph_routes_to_all_three_agents_and_preserves_citations() -> None:
    """Graph routes knowledge, it_support, and access_request intents via ToolGateway."""
    actor = _actor()
    gw = _FakeToolGateway()
    nodes = AgentNodes(llm=MockLLMProvider(), tool_gateway=gw, actor=actor, max_steps=8)
    graph = build_assistant_graph(nodes)

    kb_state = _initial_state(actor, "What is the VPN MFA policy?")
    kb_res = await run_assistant_graph(
        graph, kb_state, workflow_execution_id=kb_state["workflow_execution_id"]
    )
    assert kb_res["selected_agent"] == "knowledge_agent"
    assert kb_res["execution_status"] == "completed"
    assert len(kb_res["citations"]) == 1

    it_state = _initial_state(actor, "Please list my tickets")
    it_res = await run_assistant_graph(
        graph, it_state, workflow_execution_id=it_state["workflow_execution_id"]
    )
    assert it_res["selected_agent"] == "it_support_agent"
    assert it_res["execution_status"] == "completed"

    ar_state = _initial_state(actor, "List available access resources")
    ar_res = await run_assistant_graph(
        graph, ar_state, workflow_execution_id=ar_state["workflow_execution_id"]
    )
    assert ar_res["selected_agent"] == "access_request_agent"
    assert ar_res["execution_status"] == "completed"
    assert all(call["actor_user_id"] == actor.user_id for call in gw.calls)


async def test_graph_clarification_and_max_steps_enforcement() -> None:
    """Empty/short messages ask clarification; step_count >= max_steps fails safely."""
    actor = _actor()
    gw = _FakeToolGateway()
    nodes = AgentNodes(llm=MockLLMProvider(), tool_gateway=gw, actor=actor, max_steps=8)
    graph = build_assistant_graph(nodes)

    clarify_state = _initial_state(actor, "hi")
    clarify_res = await run_assistant_graph(
        graph, clarify_state, workflow_execution_id=clarify_state["workflow_execution_id"]
    )
    assert clarify_res["execution_status"] == "completed"
    assert clarify_res["detected_intent"] == "clarify"
    assert len(gw.calls) == 0

    loop_state = _initial_state(actor, "What is the VPN policy?")
    loop_state["step_count"] = 8
    loop_res = await run_assistant_graph(
        graph, loop_state, workflow_execution_id=loop_state["workflow_execution_id"]
    )
    assert loop_res["execution_status"] == "failed"
    assert loop_res["error_code"] == "max_steps_exceeded"


async def test_graph_rejects_wrong_agent_tool_call() -> None:
    """Cross-agent tool call emitted by LLM is rejected before ToolGateway."""

    class _CrossAgentLLM:
        async def generate(
            self,
            *,
            messages: Sequence[LLMMessage],
            tools: Sequence[LLMToolDefinition] | None = None,
            temperature: float = 0.0,
        ) -> LLMResponse:
            del messages, temperature
            calls = (
                [LLMToolCall(name="tickets.create", arguments={"title": "x"})]
                if tools
                else []
            )
            return LLMResponse(
                content="Attempting wrong tool",
                tool_calls=calls,
                model="test",
                provider="mock",
                usage=LLMUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
                is_mock=True,
            )

    actor = _actor()
    gw = _FakeToolGateway()
    nodes = AgentNodes(llm=_CrossAgentLLM(), tool_gateway=gw, actor=actor, max_steps=8)
    graph = build_assistant_graph(nodes)
    state = _initial_state(actor, "What is the remote work policy?")
    res = await run_assistant_graph(
        graph, state, workflow_execution_id=state["workflow_execution_id"]
    )
    assert res["execution_status"] == "failed"
    assert res["error_code"] == "unauthorized_tool_selection"
    assert len(gw.calls) == 0


async def test_graph_handles_invalid_llm_output_provider_failure_and_opa_outage() -> None:
    """Provider errors, invalid output errors, and OPA 503 fail safely."""
    actor = _actor()

    class _BrokenLLM:
        def __init__(self, exc: Exception) -> None:
            self._exc = exc

        async def generate(
            self,
            *,
            messages: Sequence[LLMMessage],
            tools: Sequence[LLMToolDefinition] | None = None,
            temperature: float = 0.0,
        ) -> LLMResponse:
            del messages, tools, temperature
            raise self._exc

    for exc in (
        LLMOutputValidationError("bad json"),
        LLMConfigurationError("unconfigured"),
    ):
        nodes = AgentNodes(
            llm=_BrokenLLM(exc),
            tool_gateway=_FakeToolGateway(),
            actor=actor,
        )
        graph = build_assistant_graph(nodes)
        st = _initial_state(actor, "VPN policy?")
        res = await run_assistant_graph(
            graph, st, workflow_execution_id=st["workflow_execution_id"]
        )
        assert res["execution_status"] == "failed"
        assert res["error_code"] == "provider_error"

    opa_nodes = AgentNodes(
        llm=MockLLMProvider(),
        tool_gateway=_FakeToolGateway(fail_opa=True),
        actor=actor,
    )
    opa_graph = build_assistant_graph(opa_nodes)
    st2 = _initial_state(actor, "What is the VPN policy?")
    res2 = await run_assistant_graph(
        opa_graph, st2, workflow_execution_id=st2["workflow_execution_id"]
    )
    assert res2["execution_status"] == "failed"
    assert res2["error_code"] == "service_unavailable"
