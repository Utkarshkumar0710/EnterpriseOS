"""Orchestration service coordinating LangGraph, repositories, recovery, and retention."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.ids import uuid7
from app.models.workflows import Conversation, WorkflowExecution
from app.repositories.ticket_repository import TicketRepository
from app.repositories.workflow_repository import (
    AccessRequestRepository,
    ConversationRepository,
    WorkflowRepository,
)
from app.schemas.assistant import (
    AssistantMessageRequest,
    AssistantMessageResponse,
    AssistantTurnResponse,
    ConversationMessagesResponse,
    ConversationSummaryResponse,
    ToolExecutionSummaryResponse,
    WorkflowStatusResponse,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.services.audit_service import AuditService
from app.services.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.workflows.state import AssistantGraphState, build_sanitized_actor_snapshot

logger = logging.getLogger(__name__)


class WorkflowRunner(Protocol):
    """Dependency-inverted runner executing the compiled workflow graph."""

    async def run(
        self,
        *,
        actor: ActorContext,
        session: AsyncSession,
        checkpointer: AsyncPostgresSaver,
        initial_state: AssistantGraphState,
        workflow_execution_id: str,
        max_steps: int,
        node_timeout_seconds: float,
    ) -> AssistantGraphState:
        """Execute one persistent workflow turn and return final graph state."""
        ...


class WorkflowService:
    """Coordinates conversations, persistent LangGraph workflows, recovery, and retention."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        checkpointer: AsyncPostgresSaver | None,
        runner: WorkflowRunner | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._checkpointer = checkpointer
        self._runner = runner
        self._settings = settings or get_settings()
        self._conversations = ConversationRepository(session)
        self._workflows = WorkflowRepository(session)
        self._tickets = TicketRepository(session)
        self._access_requests = AccessRequestRepository(session)
        self._audit = AuditService(session)

    async def _build_replayed_turn(
        self,
        existing: WorkflowExecution,
        *,
        actor: ActorContext,
    ) -> AssistantTurnResponse:
        if existing.status == "completed":
            messages = await self._conversations.list_messages_for_owner(
                existing.conversation_id,
                owner_user_id=actor.user_id,
                limit=50,
            )
            assistant_msg = None
            if messages:
                for msg in reversed(messages):
                    if msg.role == "assistant":
                        assistant_msg = msg
                        break
            if assistant_msg is None:
                raise ConflictError("Completed workflow response is unavailable.")
            citations = assistant_msg.citations_json or []
            return AssistantTurnResponse(
                conversation_id=existing.conversation_id,
                workflow_execution_id=existing.id,
                status=existing.status,
                selected_agent=existing.selected_agent,
                replayed=True,
                assistant_message=AssistantMessageResponse(
                    id=assistant_msg.id,
                    conversation_id=assistant_msg.conversation_id,
                    role=assistant_msg.role,
                    content=assistant_msg.content,
                    citations=assistant_msg.citations_json,
                    created_at=assistant_msg.created_at,
                ),
                citations=citations,
                error_code=existing.error_code,
            )
        if existing.status in ("pending", "running", "awaiting_approval"):
            raise ConflictError(
                "A workflow execution with this idempotency key is already in progress."
            )
        raise ConflictError(
            "A workflow execution with this idempotency key previously failed or was cancelled."
        )

    async def send_message(
        self,
        actor: ActorContext,
        payload: AssistantMessageRequest,
    ) -> AssistantTurnResponse:
        """Persist user message, run persistent LangGraph workflow, and return turn response."""
        existing = await self._workflows.get_by_idempotency(
            actor.user_id,
            payload.idempotency_key,
        )
        if existing is not None:
            return await self._build_replayed_turn(existing, actor=actor)

        if payload.conversation_id is None:
            title = payload.message[:80]
            conv = await self._conversations.create_conversation(
                Conversation(id=uuid7(), user_id=actor.user_id, title=title)
            )
        else:
            existing_conv = await self._conversations.get_for_owner(
                payload.conversation_id,
                owner_user_id=actor.user_id,
            )
            if existing_conv is None:
                raise NotFoundError("Conversation was not found.")
            conv = existing_conv

        workflow_id = uuid7()
        workflow = WorkflowExecution(
            id=workflow_id,
            conversation_id=conv.id,
            actor_user_id=actor.user_id,
            status="pending",
            idempotency_key=payload.idempotency_key,
        )
        try:
            await self._workflows.create_execution(workflow)
        except IntegrityError as exc:
            await self._session.rollback()
            concurrent = await self._workflows.get_by_idempotency(
                actor.user_id,
                payload.idempotency_key,
            )
            if concurrent is not None:
                return await self._build_replayed_turn(concurrent, actor=actor)
            raise ConflictError("Duplicate workflow idempotency key conflict.") from exc

        user_msg = await self._conversations.add_message_for_owner(
            conv.id,
            owner_user_id=actor.user_id,
            role="user",
            content=payload.message,
        )
        if user_msg is None:
            raise NotFoundError("Conversation was not found.")

        await self._session.commit()

        if self._checkpointer is None or self._runner is None:
            await self._workflows.update_execution_state(
                workflow.id,
                actor_user_id=actor.user_id,
                status="failed",
                completed_at=datetime.now(UTC),
                error_code="checkpointer_unavailable",
            )
            await self._session.commit()
            raise ServiceUnavailableError("Workflow persistence service is unavailable.")

        await self._workflows.update_execution_state(
            workflow.id,
            actor_user_id=actor.user_id,
            status="running",
        )
        await self._session.commit()

        prior_messages = await self._conversations.list_messages_for_owner(
            conv.id,
            owner_user_id=actor.user_id,
            limit=self._settings.assistant_context_window_messages + 1,
        )
        bounded_history: list[dict[str, str]] = []
        remaining_chars = self._settings.assistant_context_max_chars
        for msg in prior_messages or []:
            if msg.id == user_msg.id or msg.role not in ("user", "assistant"):
                continue
            snippet = msg.content.strip()[:2000]
            if not snippet or len(snippet) > remaining_chars:
                continue
            bounded_history.append({"role": msg.role, "content": snippet})
            remaining_chars -= len(snippet)

        initial_state: AssistantGraphState = {
            "conversation_id": str(conv.id),
            "workflow_execution_id": str(workflow.id),
            "actor_snapshot": build_sanitized_actor_snapshot(actor),
            "user_message": payload.message,
            "conversation_history": bounded_history,
            "pending_tool_calls": [],
            "tool_results": [],
            "citations": [],
            "execution_status": "running",
            "step_count": 0,
            "error_code": None,
            "error_message": None,
        }

        final_state = await self._runner.run(
            actor=actor,
            session=self._session,
            checkpointer=self._checkpointer,
            initial_state=initial_state,
            workflow_execution_id=str(workflow.id),
            max_steps=self._settings.workflow_max_steps,
            node_timeout_seconds=self._settings.workflow_node_timeout_seconds,
        )

        final_status = str(final_state.get("execution_status", "failed"))
        if final_status not in ("completed", "failed", "cancelled"):
            final_status = "failed"
        selected_agent = final_state.get("selected_agent")
        error_code = final_state.get("error_code")
        citations = list(final_state.get("citations") or [])
        final_answer = str(
            final_state.get("final_answer")
            or "I could not process your request safely."
        )

        tool_results = list(final_state.get("tool_results") or [])
        if final_status == "completed" and any(
            isinstance(r, dict) and r.get("tool_name") == "access.create_request"
            for r in tool_results
        ):
            final_status = "awaiting_approval"

        assistant_msg = await self._conversations.add_message_for_owner(
            conv.id,
            owner_user_id=actor.user_id,
            role="assistant",
            content=final_answer,
            citations_json=citations or None,
        )
        if assistant_msg is None:
            raise NotFoundError("Conversation was not found.")

        await self._workflows.update_execution_state(
            workflow.id,
            actor_user_id=actor.user_id,
            status=final_status,
            selected_agent=selected_agent,
            completed_at=datetime.now(UTC) if final_status != "awaiting_approval" else None,
            error_code=error_code,
        )
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            actor_type="user",
            category="workflow",
            action="workflow.executed",
            outcome="success" if final_status in ("completed", "awaiting_approval") else "failure",
            resource_type="workflow_execution",
            resource_id=str(workflow.id),
            details={
                "conversation_id": str(conv.id),
                "selected_agent": selected_agent,
                "status": final_status,
                "error_code": error_code,
            },
        )
        await self._session.commit()

        return AssistantTurnResponse(
            conversation_id=conv.id,
            workflow_execution_id=workflow.id,
            status=final_status,
            selected_agent=selected_agent,
            replayed=False,
            assistant_message=AssistantMessageResponse(
                id=assistant_msg.id,
                conversation_id=assistant_msg.conversation_id,
                role=assistant_msg.role,
                content=assistant_msg.content,
                citations=assistant_msg.citations_json,
                created_at=assistant_msg.created_at,
            ),
            citations=citations,
            error_code=error_code,
        )

    async def list_conversations(
        self,
        actor: ActorContext,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedResponse[ConversationSummaryResponse]:
        """List conversations owned by the authenticated actor."""
        items, total = await self._conversations.list_for_owner(
            actor.user_id,
            limit=limit,
            offset=offset,
        )
        return PaginatedResponse[ConversationSummaryResponse](
            items=[
                ConversationSummaryResponse(
                    id=item.id,
                    title=item.title,
                    created_at=item.created_at,
                    updated_at=item.updated_at,
                )
                for item in items
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def list_conversation_messages(
        self,
        actor: ActorContext,
        conversation_id: uuid.UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> ConversationMessagesResponse:
        """Return chronological messages for an owner-verified conversation."""
        messages = await self._conversations.list_messages_for_owner(
            conversation_id,
            owner_user_id=actor.user_id,
            limit=limit,
            offset=offset,
        )
        if messages is None:
            raise NotFoundError("Conversation was not found.")
        return ConversationMessagesResponse(
            conversation_id=conversation_id,
            items=[
                AssistantMessageResponse(
                    id=msg.id,
                    conversation_id=msg.conversation_id,
                    role=msg.role,
                    content=msg.content,
                    citations=msg.citations_json,
                    created_at=msg.created_at,
                )
                for msg in messages
            ],
        )

    async def get_workflow_status(
        self,
        actor: ActorContext,
        workflow_execution_id: uuid.UUID,
    ) -> WorkflowStatusResponse:
        """Return actor-scoped workflow status and safe tool execution summary."""
        workflow = await self._workflows.get_for_actor(
            workflow_execution_id,
            actor_user_id=actor.user_id,
        )
        if workflow is None:
            raise NotFoundError("Workflow execution was not found.")
        tools = await self._workflows.list_tool_executions(workflow.id)
        return WorkflowStatusResponse(
            id=workflow.id,
            conversation_id=workflow.conversation_id,
            status=workflow.status,
            selected_agent=workflow.selected_agent,
            error_code=workflow.error_code,
            started_at=workflow.started_at,
            completed_at=workflow.completed_at,
            tool_executions=[
                ToolExecutionSummaryResponse(
                    id=t.id,
                    agent_name=t.agent_name,
                    tool_name=t.tool_name,
                    outcome=t.outcome,
                    latency_ms=t.latency_ms,
                    created_at=t.created_at,
                    completed_at=t.completed_at,
                )
                for t in tools
            ],
        )

    async def reconcile_stale_workflows(
        self,
        *,
        stale_after_seconds: int | None = None,
        limit: int = 50,
    ) -> dict[str, int]:
        """Safely reconcile stale running workflows and pending mutating tool executions.

        Never blindly retries pending mutations; verifies domain records by idempotency key.
        """
        threshold = (
            stale_after_seconds
            if stale_after_seconds is not None
            else self._settings.workflow_stale_after_seconds
        )
        cutoff = datetime.now(UTC) - timedelta(seconds=threshold)
        stale_workflows = await self._workflows.find_stale_running_executions(
            cutoff=cutoff,
            limit=limit,
        )

        workflows_reconciled = 0
        tools_succeeded = 0
        tools_failed = 0

        for wf in stale_workflows:
            pending_tools = await self._workflows.list_pending_tool_executions(wf.id)
            for tool_exec in pending_tools:
                reconciled_outcome = "failed"
                metadata: dict[str, Any] = {"reconciled": True}

                if tool_exec.tool_name == "tickets.create":
                    ticket = await self._tickets.get_by_idempotency_key(
                        requester_id=wf.actor_user_id,
                        idempotency_key=tool_exec.idempotency_key,
                    )
                    if ticket is not None:
                        reconciled_outcome = "succeeded"
                        metadata["reconciled_ticket_id"] = str(ticket.id)
                elif tool_exec.tool_name == "access.create_request":
                    req = await self._access_requests.get_by_idempotency(
                        wf.actor_user_id,
                        tool_exec.idempotency_key,
                    )
                    if req is not None:
                        reconciled_outcome = "succeeded"
                        metadata["reconciled_access_request_id"] = str(req.id)

                await self._workflows.update_tool_outcome(
                    tool_exec.id,
                    outcome=reconciled_outcome,
                    completed_at=datetime.now(UTC),
                    metadata_json=metadata,
                )
                await self._audit.log_event(
                    actor_user_id=wf.actor_user_id,
                    actor_type="system",
                    category="tool",
                    action=f"tool.{tool_exec.tool_name}.reconciled",
                    outcome="success" if reconciled_outcome == "succeeded" else "failure",
                    resource_type="tool_execution",
                    resource_id=str(tool_exec.id),
                    details={
                        "workflow_execution_id": str(wf.id),
                        "reconciled_outcome": reconciled_outcome,
                    },
                )
                if reconciled_outcome == "succeeded":
                    tools_succeeded += 1
                else:
                    tools_failed += 1

            await self._workflows.update_execution_state(
                wf.id,
                actor_user_id=wf.actor_user_id,
                status="failed",
                completed_at=datetime.now(UTC),
                error_code="workflow_interrupted",
            )
            await self._audit.log_event(
                actor_user_id=wf.actor_user_id,
                actor_type="system",
                category="workflow",
                action="workflow.reconciled",
                outcome="failure",
                resource_type="workflow_execution",
                resource_id=str(wf.id),
                details={"error_code": "workflow_interrupted"},
            )
            workflows_reconciled += 1

        await self._session.commit()
        return {
            "workflows_reconciled": workflows_reconciled,
            "tools_succeeded": tools_succeeded,
            "tools_failed": tools_failed,
        }

    async def cleanup_expired_checkpoints(
        self,
        *,
        retention_days: int | None = None,
        batch_size: int = 100,
    ) -> dict[str, int]:
        """Delete LangGraph checkpoints for terminal workflows older than retention_days.

        Never deletes active workflow checkpoints, conversations, messages, or audit logs.
        """
        days = (
            retention_days
            if retention_days is not None
            else self._settings.checkpoint_retention_days
        )
        cutoff = datetime.now(UTC) - timedelta(days=days)
        expired_ids = await self._workflows.list_expired_terminal_workflow_ids(
            cutoff=cutoff,
            limit=batch_size,
        )
        if not expired_ids:
            return {"workflows_pruned": 0, "rows_deleted": 0}

        thread_ids = [str(wf_id) for wf_id in expired_ids]
        rows_deleted = 0
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            res = await self._session.execute(
                text(f"DELETE FROM {table} WHERE thread_id = ANY(:thread_ids)"),  # noqa: S608
                {"thread_ids": thread_ids},
            )
            rows_deleted += int(getattr(res, "rowcount", 0) or 0)

        await self._session.commit()
        logger.info(
            "Pruned expired LangGraph checkpoints",
            extra={"workflows_pruned": len(thread_ids), "rows_deleted": rows_deleted},
        )
        return {"workflows_pruned": len(thread_ids), "rows_deleted": rows_deleted}
