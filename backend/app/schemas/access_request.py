"""Pydantic v2 schemas for pending-only enterprise access requests."""

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from app.schemas.approval import AccessGrantResponse, ApprovalDecisionResponse
from app.schemas.common import StrictRequestModel, StrictResponseModel


class RequestableResource(StrictResponseModel):
    """Curated enterprise resource eligible for access requests."""

    resource_id: str
    name: str
    category: str
    description: str
    allowed_access_levels: list[str]
    requires_justification: bool = True


class AccessResourceListResponse(StrictResponseModel):
    """List of requestable enterprise resources."""

    items: list[RequestableResource]
    total: int


class AccessRequestCreateInput(StrictRequestModel):
    """Validated input for creating a pending access request."""

    resource_id: str = Field(min_length=2, max_length=128)
    requested_access_level: str = Field(min_length=2, max_length=64)
    justification: str = Field(min_length=10, max_length=2000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("resource_id", "requested_access_level", "justification")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class AccessRequestResponse(StrictResponseModel):
    """Serialized access request."""

    id: uuid.UUID
    requester_user_id: uuid.UUID
    resource_identifier: str
    requested_access_level: str
    business_justification: str
    status: str
    workflow_execution_id: uuid.UUID | None = None
    parameter_hash: str | None = None
    expires_at: datetime | None = None
    decided_at: datetime | None = None
    executed_at: datetime | None = None
    approval_request_id: uuid.UUID | None = None
    assigned_approver_id: uuid.UUID | None = None
    idempotency_key: str
    created_at: datetime
    updated_at: datetime


class AccessRequestDetailResponse(AccessRequestResponse):
    """Detailed access request including approval decision and grant if present."""

    decision: ApprovalDecisionResponse | None = None
    grant: AccessGrantResponse | None = None
