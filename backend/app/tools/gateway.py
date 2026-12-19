"""Secure Tool Gateway: single governed boundary between agents and domain services."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.workflows import ToolExecution
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.access_request import AccessRequestCreateInput
from app.schemas.knowledge import RAGQueryRequest
from app.schemas.ticket import TicketCreateRequest, TicketListQuery, TicketSource
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.services.access_request_service import AccessRequestService
from app.services.audit_service import AuditService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    DomainError,
    ServiceUnavailableError,
    ValidationError,
)
from app.services.rag_service import RAGService
from app.services.ticket_service import TicketService
from app.tools.registry import ToolDefinition, get_tool_definition
from app.tools.schemas import (
    AccessCreateRequestToolInput,
    KnowledgeQueryToolInput,
    TicketsCreateToolInput,
    TicketsGetOwnToolInput,
    TicketsListOwnToolInput,
    TicketsListToolOutput,
    ToolExecutionResult,
    ToolName,
)

_FORBIDDEN_IDENTITY_KEYS: frozenset[str] = frozenset(
    {
        "user_id",
        "actor_user_id",
        "requester_id",
        "requester_user_id",
        "roles",
        "role_names",
        "department_ids",
        "is_service_account",
        "must_change_password",
        "actor_type",
        "approval_provenance",
        "execution_context",
        "initiated_by",
    }
)


class ToolGateway:
    """Governed execution boundary enforcing OPA, allowlists, idempotency, and audit."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        opa_client: OPAClient | None = None,
        auto_commit: bool = True,
    ) -> None:
        self._session = session
        self._opa = opa_client or OPAClient()
        self._auto_commit = auto_commit
        self._workflows = WorkflowRepository(session)
        self._audit = AuditService(session)

    async def _persist(self) -> None:
        if self._auto_commit:
            await self._session.commit()
        else:
            await self._session.flush()

    @staticmethod
    def _reject_forged_identity(arguments: dict[str, Any]) -> None:
        forged = sorted(_FORBIDDEN_IDENTITY_KEYS.intersection(arguments.keys()))
        if forged:
            raise AuthorizationError(
                "Forged actor identity fields are not permitted in tool arguments."
            )

    @staticmethod
    def _replay_or_conflict(
        existing: ToolExecution,
        *,
        agent_name: str,
        tool_name: str,
        idempotency_key: str,
    ) -> ToolExecutionResult:
        if existing.outcome == "succeeded":
            cached_output = (
                existing.metadata_json.get("output", {})
                if isinstance(existing.metadata_json, dict)
                else {}
            )
            return ToolExecutionResult(
                tool_execution_id=existing.id,
                agent_name=agent_name,
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                replayed=True,
                latency_ms=float(existing.latency_ms or 0.0),
                output=cached_output,
            )
        if existing.outcome == "pending":
            raise ConflictError(
                "A tool execution with this idempotency key is already in progress."
            )
        raise ConflictError(
            "A tool execution with this idempotency key previously failed or was denied."
        )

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
        """Validate, authorize via OPA, execute domain service, and record audit/outcome."""
        if not idempotency_key or len(idempotency_key.strip()) < 8:
            raise ValidationError("idempotency_key must be at least 8 characters.")
        normalized_key = idempotency_key.strip()

        if not isinstance(arguments, dict):
            raise ValidationError("Tool arguments must be a JSON object.")
        self._reject_forged_identity(arguments)

        tool_def = get_tool_definition(agent_name, tool_name)

        try:
            parsed_input = tool_def.input_model.model_validate(arguments)
        except PydanticValidationError as exc:
            raise ValidationError(
                f"Invalid input arguments for tool '{tool_def.name.value}'."
            ) from exc

        existing = await self._workflows.get_tool_by_idempotency(
            workflow_execution_id,
            normalized_key,
        )
        if existing is not None:
            return self._replay_or_conflict(
                existing,
                agent_name=tool_def.agent.value,
                tool_name=tool_def.name.value,
                idempotency_key=normalized_key,
            )

        tool_exec = ToolExecution(
            id=uuid7(),
            workflow_execution_id=workflow_execution_id,
            agent_name=tool_def.agent.value,
            tool_name=tool_def.name.value,
            outcome="pending",
            idempotency_key=normalized_key,
            metadata_json={"action": tool_def.action},
        )
        try:
            await self._workflows.create_tool_execution(tool_exec)
        except IntegrityError as exc:
            await self._session.rollback()
            concurrent = await self._workflows.get_tool_by_idempotency(
                workflow_execution_id,
                normalized_key,
            )
            if concurrent is not None:
                return self._replay_or_conflict(
                    concurrent,
                    agent_name=tool_def.agent.value,
                    tool_name=tool_def.name.value,
                    idempotency_key=normalized_key,
                )
            raise ConflictError("Duplicate tool execution conflict.") from exc

        started = time.perf_counter()
        try:
            await self._opa.authorize_tool(
                actor=actor,
                agent=tool_def.agent.value,
                tool=tool_def.name.value,
                action=tool_def.action,
                resource={"type": tool_def.resource_type},
                context={
                    "workflow_execution_id": str(workflow_execution_id),
                    "idempotency_key": normalized_key,
                },
            )
        except (AuthorizationError, ServiceUnavailableError) as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            await self._workflows.update_tool_outcome(
                tool_exec.id,
                outcome="denied",
                latency_ms=latency_ms,
                completed_at=datetime.now(UTC),
                metadata_json={"action": tool_def.action, "error_code": exc.error_code},
            )
            await self._audit.log_event(
                actor_user_id=actor.user_id,
                actor_type="agent",
                category="tool",
                action=f"tool.{tool_def.name.value}",
                outcome="denied",
                resource_type=tool_def.resource_type,
                resource_id=str(tool_exec.id),
                details={
                    "agent": tool_def.agent.value,
                    "workflow_execution_id": str(workflow_execution_id),
                    "error_code": exc.error_code,
                },
            )
            await self._persist()
            raise

        try:
            raw_output = await asyncio.wait_for(
                self._dispatch(
                    actor=actor,
                    workflow_execution_id=workflow_execution_id,
                    idempotency_key=normalized_key,
                    tool_def=tool_def,
                    parsed_input=parsed_input,
                ),
                timeout=tool_def.timeout_seconds,
            )
            validated_output = tool_def.output_model.model_validate(raw_output)
        except TimeoutError as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            await self._record_failure(
                actor=actor,
                workflow_execution_id=workflow_execution_id,
                tool_exec_id=tool_exec.id,
                tool_def=tool_def,
                latency_ms=latency_ms,
                error_code="tool_timeout",
            )
            raise ServiceUnavailableError(
                f"Tool '{tool_def.name.value}' timed out."
            ) from exc
        except PydanticValidationError as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            await self._record_failure(
                actor=actor,
                workflow_execution_id=workflow_execution_id,
                tool_exec_id=tool_exec.id,
                tool_def=tool_def,
                latency_ms=latency_ms,
                error_code="invalid_tool_output",
            )
            raise ServiceUnavailableError(
                f"Tool '{tool_def.name.value}' returned an invalid response."
            ) from exc
        except DomainError as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            await self._record_failure(
                actor=actor,
                workflow_execution_id=workflow_execution_id,
                tool_exec_id=tool_exec.id,
                tool_def=tool_def,
                latency_ms=latency_ms,
                error_code=exc.error_code,
            )
            raise
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            await self._record_failure(
                actor=actor,
                workflow_execution_id=workflow_execution_id,
                tool_exec_id=tool_exec.id,
                tool_def=tool_def,
                latency_ms=latency_ms,
                error_code="tool_execution_error",
            )
            raise ServiceUnavailableError(
                f"Tool '{tool_def.name.value}' execution failed."
            ) from exc

        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        output_dict = validated_output.model_dump(mode="json")

        # Note: TicketService.create_ticket commits internally; re-ensure our outcome
        # and audit record are persisted on the session afterwards.
        await self._workflows.update_tool_outcome(
            tool_exec.id,
            outcome="succeeded",
            latency_ms=latency_ms,
            completed_at=datetime.now(UTC),
            metadata_json={"action": tool_def.action, "output": output_dict},
        )
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            actor_type="agent",
            category="tool",
            action=f"tool.{tool_def.name.value}",
            outcome="success",
            resource_type=tool_def.resource_type,
            resource_id=str(tool_exec.id),
            details={
                "agent": tool_def.agent.value,
                "workflow_execution_id": str(workflow_execution_id),
                "latency_ms": latency_ms,
            },
        )
        await self._persist()

        return ToolExecutionResult(
            tool_execution_id=tool_exec.id,
            agent_name=tool_def.agent.value,
            tool_name=tool_def.name.value,
            idempotency_key=normalized_key,
            replayed=False,
            latency_ms=latency_ms,
            output=output_dict,
        )

    async def _record_failure(
        self,
        *,
        actor: ActorContext,
        workflow_execution_id: uuid.UUID,
        tool_exec_id: uuid.UUID,
        tool_def: ToolDefinition,
        latency_ms: float,
        error_code: str,
    ) -> None:
        await self._workflows.update_tool_outcome(
            tool_exec_id,
            outcome="failed",
            latency_ms=latency_ms,
            completed_at=datetime.now(UTC),
            metadata_json={"action": tool_def.action, "error_code": error_code},
        )
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            actor_type="agent",
            category="tool",
            action=f"tool.{tool_def.name.value}",
            outcome="failure",
            resource_type=tool_def.resource_type,
            resource_id=str(tool_exec_id),
            details={
                "agent": tool_def.agent.value,
                "workflow_execution_id": str(workflow_execution_id),
                "error_code": error_code,
            },
        )
        await self._persist()

    async def _dispatch(
        self,
        *,
        actor: ActorContext,
        workflow_execution_id: uuid.UUID,
        idempotency_key: str,
        tool_def: ToolDefinition,
        parsed_input: BaseModel,
    ) -> BaseModel:
        if tool_def.name == ToolName.KNOWLEDGE_QUERY and isinstance(
            parsed_input, KnowledgeQueryToolInput
        ):
            return await RAGService(self._session).answer_query(
                actor,
                RAGQueryRequest(
                    query=parsed_input.query,
                    top_k=parsed_input.top_k,
                    department_id=parsed_input.department_id,
                    access_level=parsed_input.access_level,
                ),
            )

        if tool_def.name == ToolName.TICKETS_CREATE and isinstance(
            parsed_input, TicketsCreateToolInput
        ):
            return await TicketService(self._session).create_ticket(
                actor,
                TicketCreateRequest(
                    title=parsed_input.title,
                    description=parsed_input.description,
                    category=parsed_input.category,
                    priority=parsed_input.priority,
                    source=TicketSource.ASSISTANT,
                    idempotency_key=idempotency_key,
                ),
            )

        if tool_def.name == ToolName.TICKETS_LIST_OWN and isinstance(
            parsed_input, TicketsListOwnToolInput
        ):
            page = await TicketService(self._session).list_tickets(
                actor,
                TicketListQuery(
                    limit=parsed_input.limit,
                    offset=parsed_input.offset,
                    status=parsed_input.status,
                    priority=parsed_input.priority,
                    category=parsed_input.category,
                ),
            )
            return TicketsListToolOutput(
                items=page.items,
                total=page.total,
                limit=page.limit,
                offset=page.offset,
            )

        if tool_def.name == ToolName.TICKETS_GET_OWN and isinstance(
            parsed_input, TicketsGetOwnToolInput
        ):
            return await TicketService(self._session).get_ticket(
                actor,
                parsed_input.ticket_id,
            )

        if tool_def.name == ToolName.ACCESS_LIST_RESOURCES:
            return await AccessRequestService(self._session).list_resources(actor)

        if tool_def.name == ToolName.ACCESS_CREATE_REQUEST and isinstance(
            parsed_input, AccessCreateRequestToolInput
        ):
            return await AccessRequestService(self._session).create_pending_request(
                actor,
                AccessRequestCreateInput(
                    resource_id=parsed_input.resource_id,
                    requested_access_level=parsed_input.requested_access_level,
                    justification=parsed_input.justification,
                    idempotency_key=idempotency_key,
                ),
                workflow_execution_id=workflow_execution_id,
                commit=False,
            )

        raise AuthorizationError(f"Unsupported tool '{tool_def.name.value}'.")
