"""Strict Pydantic v2 schemas for the EnterpriseOS Secure Tool Gateway."""

import uuid
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.schemas.access_request import AccessRequestResponse, AccessResourceListResponse
from app.schemas.common import PaginatedResponse, StrictRequestModel, StrictResponseModel
from app.schemas.knowledge import DocumentAccessLevel, RAGQueryResponse
from app.schemas.ticket import (
    TicketCategory,
    TicketDetailResponse,
    TicketPriority,
    TicketStatus,
    TicketSummaryResponse,
)


class AgentName(StrEnum):
    """Approved EnterpriseOS assistant agent identifiers."""

    KNOWLEDGE_AGENT = "knowledge_agent"
    IT_SUPPORT_AGENT = "it_support_agent"
    ACCESS_REQUEST_AGENT = "access_request_agent"


class ToolName(StrEnum):
    """Approved EnterpriseOS tool identifiers."""

    KNOWLEDGE_QUERY = "knowledge.query"
    TICKETS_CREATE = "tickets.create"
    TICKETS_LIST_OWN = "tickets.list_own"
    TICKETS_GET_OWN = "tickets.get_own"
    ACCESS_LIST_RESOURCES = "access.list_resources"
    ACCESS_CREATE_REQUEST = "access.create_request"


class KnowledgeQueryToolInput(StrictRequestModel):
    """Input schema for `knowledge.query`."""

    query: str = Field(min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)
    department_id: uuid.UUID | None = None
    access_level: DocumentAccessLevel | None = None


class TicketsCreateToolInput(StrictRequestModel):
    """Input schema for `tickets.create` (requester and source enforced server-side)."""

    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=10000)
    category: TicketCategory
    priority: TicketPriority = TicketPriority.MEDIUM


class TicketsListOwnToolInput(StrictRequestModel):
    """Input schema for `tickets.list_own`."""

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: TicketCategory | None = None


class TicketsGetOwnToolInput(StrictRequestModel):
    """Input schema for `tickets.get_own`."""

    ticket_id: uuid.UUID


class AccessListResourcesToolInput(StrictRequestModel):
    """Input schema for `access.list_resources` (no parameters accepted)."""


class AccessCreateRequestToolInput(StrictRequestModel):
    """Input schema for `access.create_request` (requester enforced server-side)."""

    resource_id: str = Field(min_length=2, max_length=128)
    requested_access_level: str = Field(min_length=2, max_length=64)
    justification: str = Field(min_length=10, max_length=2000)


class TicketsListToolOutput(PaginatedResponse[TicketSummaryResponse]):
    """Output wrapper for `tickets.list_own`."""


class ToolExecutionResult(StrictResponseModel):
    """Governed result returned by `ToolGateway.execute`."""

    tool_execution_id: uuid.UUID
    agent_name: str
    tool_name: str
    idempotency_key: str
    replayed: bool
    latency_ms: float
    output: dict[str, Any]


class ToolSpec(StrictResponseModel):
    """Lightweight tool metadata exposed to agents without importing domain services."""

    name: ToolName
    agent: AgentName
    description: str
    input_schema: dict[str, Any]


class ToolExecutor(Protocol):
    """Protocol implemented by ToolGateway for dependency-inverted agent invocation."""

    async def execute(
        self,
        *,
        actor: Any,
        workflow_execution_id: uuid.UUID,
        agent_name: str,
        tool_name: str,
        arguments: dict[str, Any],
        idempotency_key: str,
    ) -> ToolExecutionResult:
        """Execute a governed tool call."""
        ...


_AGENT_TOOL_SPECS: dict[AgentName, tuple[ToolSpec, ...]] = {
    AgentName.KNOWLEDGE_AGENT: (
        ToolSpec(
            name=ToolName.KNOWLEDGE_QUERY,
            agent=AgentName.KNOWLEDGE_AGENT,
            description=(
                "Search authorized enterprise knowledge documents and return cited answers."
            ),
            input_schema=KnowledgeQueryToolInput.model_json_schema(),
        ),
    ),
    AgentName.IT_SUPPORT_AGENT: (
        ToolSpec(
            name=ToolName.TICKETS_CREATE,
            agent=AgentName.IT_SUPPORT_AGENT,
            description="Create an IT support ticket on behalf of the authenticated actor.",
            input_schema=TicketsCreateToolInput.model_json_schema(),
        ),
        ToolSpec(
            name=ToolName.TICKETS_LIST_OWN,
            agent=AgentName.IT_SUPPORT_AGENT,
            description="List support tickets visible to the authenticated actor.",
            input_schema=TicketsListOwnToolInput.model_json_schema(),
        ),
        ToolSpec(
            name=ToolName.TICKETS_GET_OWN,
            agent=AgentName.IT_SUPPORT_AGENT,
            description="Retrieve details for a support ticket visible to the authenticated actor.",
            input_schema=TicketsGetOwnToolInput.model_json_schema(),
        ),
    ),
    AgentName.ACCESS_REQUEST_AGENT: (
        ToolSpec(
            name=ToolName.ACCESS_LIST_RESOURCES,
            agent=AgentName.ACCESS_REQUEST_AGENT,
            description="List curated enterprise resources eligible for access requests.",
            input_schema=AccessListResourcesToolInput.model_json_schema(),
        ),
        ToolSpec(
            name=ToolName.ACCESS_CREATE_REQUEST,
            agent=AgentName.ACCESS_REQUEST_AGENT,
            description="Create a pending-only access request for the authenticated actor.",
            input_schema=AccessCreateRequestToolInput.model_json_schema(),
        ),
    ),
}


def get_agent_tool_specs(agent: AgentName) -> tuple[ToolSpec, ...]:
    """Return allowed tool metadata for the given agent."""
    return _AGENT_TOOL_SPECS[agent]


__all__ = [
    "AccessCreateRequestToolInput",
    "AccessListResourcesToolInput",
    "AccessRequestResponse",
    "AccessResourceListResponse",
    "AgentName",
    "BaseModel",
    "KnowledgeQueryToolInput",
    "RAGQueryResponse",
    "TicketDetailResponse",
    "TicketsCreateToolInput",
    "TicketsGetOwnToolInput",
    "TicketsListOwnToolInput",
    "TicketsListToolOutput",
    "ToolExecutionResult",
    "ToolExecutor",
    "ToolName",
    "ToolSpec",
    "get_agent_tool_specs",
]
