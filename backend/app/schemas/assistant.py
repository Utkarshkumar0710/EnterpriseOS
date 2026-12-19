"""Pydantic v2 request and response schemas for synchronous Assistant APIs."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import Field, field_validator

from app.schemas.common import StrictRequestModel, StrictResponseModel


class AssistantMessageRequest(StrictRequestModel):
    """Request payload for sending a message to the EnterpriseOS Assistant."""

    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=4000)
    idempotency_key: str = Field(min_length=8, max_length=128)

    @field_validator("message", "idempotency_key")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class AssistantMessageResponse(StrictResponseModel):
    """Serialized conversation message."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: list[dict[str, Any]] | None = None
    created_at: datetime


class AssistantTurnResponse(StrictResponseModel):
    """Synchronous response returned after completing a workflow turn."""

    conversation_id: uuid.UUID
    workflow_execution_id: uuid.UUID
    status: str
    selected_agent: str | None = None
    replayed: bool = False
    assistant_message: AssistantMessageResponse
    citations: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None = None


class ConversationSummaryResponse(StrictResponseModel):
    """Owner-scoped conversation summary."""

    id: uuid.UUID
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversationMessagesResponse(StrictResponseModel):
    """Owner-scoped message history for a conversation."""

    conversation_id: uuid.UUID
    items: list[AssistantMessageResponse]


class ToolExecutionSummaryResponse(StrictResponseModel):
    """Sanitized tool execution summary for workflow status inspection."""

    id: uuid.UUID
    agent_name: str
    tool_name: str
    outcome: str
    latency_ms: float | None = None
    created_at: datetime
    completed_at: datetime | None = None


class WorkflowStatusResponse(StrictResponseModel):
    """Actor-scoped workflow execution status and tool execution summary."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    status: str
    selected_agent: str | None = None
    error_code: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
    tool_executions: list[ToolExecutionSummaryResponse] = Field(default_factory=list)
