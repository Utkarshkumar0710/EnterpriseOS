"""Per-agent tool registry and strict allowlist definitions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.services.exceptions import AuthorizationError
from app.tools.schemas import (
    AccessCreateRequestToolInput,
    AccessListResourcesToolInput,
    AccessRequestResponse,
    AccessResourceListResponse,
    AgentName,
    KnowledgeQueryToolInput,
    RAGQueryResponse,
    TicketDetailResponse,
    TicketsCreateToolInput,
    TicketsGetOwnToolInput,
    TicketsListOwnToolInput,
    TicketsListToolOutput,
    ToolName,
)


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """Registered tool specification including schema, timeout, and resource metadata."""

    name: ToolName
    agent: AgentName
    action: Literal["read", "write"]
    resource_type: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    timeout_seconds: float = 5.0


_TOOL_DEFINITIONS: dict[tuple[AgentName, ToolName], ToolDefinition] = {
    (AgentName.KNOWLEDGE_AGENT, ToolName.KNOWLEDGE_QUERY): ToolDefinition(
        name=ToolName.KNOWLEDGE_QUERY,
        agent=AgentName.KNOWLEDGE_AGENT,
        action="read",
        resource_type="knowledge_base",
        description="Search authorized enterprise knowledge documents and return cited answers.",
        input_model=KnowledgeQueryToolInput,
        output_model=RAGQueryResponse,
        timeout_seconds=10.0,
    ),
    (AgentName.IT_SUPPORT_AGENT, ToolName.TICKETS_CREATE): ToolDefinition(
        name=ToolName.TICKETS_CREATE,
        agent=AgentName.IT_SUPPORT_AGENT,
        action="write",
        resource_type="ticket",
        description="Create an IT support ticket on behalf of the authenticated actor.",
        input_model=TicketsCreateToolInput,
        output_model=TicketDetailResponse,
        timeout_seconds=5.0,
    ),
    (AgentName.IT_SUPPORT_AGENT, ToolName.TICKETS_LIST_OWN): ToolDefinition(
        name=ToolName.TICKETS_LIST_OWN,
        agent=AgentName.IT_SUPPORT_AGENT,
        action="read",
        resource_type="ticket",
        description="List support tickets visible to the authenticated actor.",
        input_model=TicketsListOwnToolInput,
        output_model=TicketsListToolOutput,
        timeout_seconds=5.0,
    ),
    (AgentName.IT_SUPPORT_AGENT, ToolName.TICKETS_GET_OWN): ToolDefinition(
        name=ToolName.TICKETS_GET_OWN,
        agent=AgentName.IT_SUPPORT_AGENT,
        action="read",
        resource_type="ticket",
        description="Retrieve details for a support ticket visible to the authenticated actor.",
        input_model=TicketsGetOwnToolInput,
        output_model=TicketDetailResponse,
        timeout_seconds=5.0,
    ),
    (AgentName.ACCESS_REQUEST_AGENT, ToolName.ACCESS_LIST_RESOURCES): ToolDefinition(
        name=ToolName.ACCESS_LIST_RESOURCES,
        agent=AgentName.ACCESS_REQUEST_AGENT,
        action="read",
        resource_type="access_resource_catalog",
        description="List curated enterprise resources eligible for access requests.",
        input_model=AccessListResourcesToolInput,
        output_model=AccessResourceListResponse,
        timeout_seconds=5.0,
    ),
    (AgentName.ACCESS_REQUEST_AGENT, ToolName.ACCESS_CREATE_REQUEST): ToolDefinition(
        name=ToolName.ACCESS_CREATE_REQUEST,
        agent=AgentName.ACCESS_REQUEST_AGENT,
        action="write",
        resource_type="access_request",
        description="Create a pending-only access request for the authenticated actor.",
        input_model=AccessCreateRequestToolInput,
        output_model=AccessRequestResponse,
        timeout_seconds=5.0,
    ),
}

AGENT_TOOL_ALLOWLIST: dict[AgentName, frozenset[ToolName]] = {
    agent: frozenset(tool for (a, tool) in _TOOL_DEFINITIONS if a == agent)
    for agent in AgentName
}


def get_tool_definition(agent_name: str, tool_name: str) -> ToolDefinition:
    """Resolve and validate an (agent, tool) pair against the strict allowlist."""
    try:
        agent = AgentName(agent_name)
    except ValueError as exc:
        raise AuthorizationError(f"Unknown agent '{agent_name}'.") from exc

    try:
        tool = ToolName(tool_name)
    except ValueError as exc:
        raise AuthorizationError(f"Unknown or forbidden tool '{tool_name}'.") from exc

    tool_def = _TOOL_DEFINITIONS.get((agent, tool))
    if tool_def is None:
        raise AuthorizationError(
            f"Agent '{agent.value}' is not permitted to invoke tool '{tool.value}'."
        )
    return tool_def


def list_tool_definitions() -> list[ToolDefinition]:
    """Return all registered tool definitions sorted by agent and tool name."""
    return sorted(
        _TOOL_DEFINITIONS.values(),
        key=lambda item: (item.agent.value, item.name.value),
    )
