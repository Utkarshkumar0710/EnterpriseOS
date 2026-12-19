"""LangGraph StateGraph builder and bounded execution runner."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph

from app.agents.nodes import AgentNodes
from app.workflows.state import AssistantGraphState


def _route_after_classify(state: AssistantGraphState) -> str:
    if state.get("execution_status") == "failed":
        return "handle_failure"
    intent = state.get("detected_intent")
    if intent == "knowledge":
        return "knowledge_agent"
    if intent == "it_support":
        return "it_support_agent"
    if intent == "access_request":
        return "access_request_agent"
    return "generate_response"


def _route_after_agent(state: AssistantGraphState) -> str:
    if state.get("execution_status") == "failed":
        return "handle_failure"
    if state.get("pending_tool_calls"):
        return "execute_tools"
    return "generate_response"


def _route_after_tools(state: AssistantGraphState) -> str:
    if state.get("execution_status") == "failed":
        return "handle_failure"
    return "generate_response"


def _route_after_response(state: AssistantGraphState) -> str:
    if state.get("execution_status") == "failed":
        return "handle_failure"
    return "complete_workflow"


def build_assistant_graph(
    nodes: AgentNodes,
    *,
    checkpointer: AsyncPostgresSaver | None = None,
) -> Any:
    """Compile the multi-agent Assistant StateGraph with optional PostgreSQL checkpointer."""
    builder = StateGraph(AssistantGraphState)

    builder.add_node("classify_intent", nodes.classify_intent)
    builder.add_node("knowledge_agent", nodes.knowledge_agent_node)
    builder.add_node("it_support_agent", nodes.it_support_agent_node)
    builder.add_node("access_request_agent", nodes.access_request_agent_node)
    builder.add_node("execute_tools", nodes.execute_tools_node)
    builder.add_node("generate_response", nodes.generate_response_node)
    builder.add_node("complete_workflow", nodes.complete_workflow_node)
    builder.add_node("handle_failure", nodes.handle_failure_node)

    builder.add_edge(START, "classify_intent")
    builder.add_conditional_edges(
        "classify_intent",
        _route_after_classify,
        {
            "knowledge_agent": "knowledge_agent",
            "it_support_agent": "it_support_agent",
            "access_request_agent": "access_request_agent",
            "generate_response": "generate_response",
            "handle_failure": "handle_failure",
        },
    )

    for agent_node in ("knowledge_agent", "it_support_agent", "access_request_agent"):
        builder.add_conditional_edges(
            agent_node,
            _route_after_agent,
            {
                "execute_tools": "execute_tools",
                "generate_response": "generate_response",
                "handle_failure": "handle_failure",
            },
        )

    builder.add_conditional_edges(
        "execute_tools",
        _route_after_tools,
        {
            "generate_response": "generate_response",
            "handle_failure": "handle_failure",
        },
    )

    builder.add_conditional_edges(
        "generate_response",
        _route_after_response,
        {
            "complete_workflow": "complete_workflow",
            "handle_failure": "handle_failure",
        },
    )

    builder.add_edge("complete_workflow", END)
    builder.add_edge("handle_failure", END)

    return builder.compile(checkpointer=checkpointer)


async def run_assistant_graph(
    graph: Any,
    initial_state: AssistantGraphState,
    *,
    workflow_execution_id: str,
    max_steps: int = 8,
) -> AssistantGraphState:
    """Invoke compiled StateGraph with thread_id=workflow_execution_id and recursion cap."""
    config = {
        "configurable": {"thread_id": workflow_execution_id},
        "recursion_limit": max(16, max_steps * 2 + 4),
    }
    result: AssistantGraphState = await graph.ainvoke(initial_state, config=config)
    return result
