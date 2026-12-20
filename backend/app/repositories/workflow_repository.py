"""Repositories for conversations, messages, workflows, tool executions, and access requests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.identity import User
from app.models.workflows import (
    AccessRequest,
    Conversation,
    Message,
    ToolExecution,
    WorkflowExecution,
)
from app.repositories.base import BaseRepository


class ConversationRepository(BaseRepository[Conversation]):
    """Owner-scoped data-access operations for conversations and messages."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Conversation)

    async def create_conversation(self, conversation: Conversation) -> Conversation:
        """Persist a new Conversation row."""
        return await self.add(conversation)

    async def get_for_owner(
        self,
        conversation_id: uuid.UUID,
        *,
        owner_user_id: uuid.UUID,
    ) -> Conversation | None:
        """Return a conversation only if owned by owner_user_id."""
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == owner_user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_owner(
        self,
        owner_user_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Conversation], int]:
        """List conversations owned by owner_user_id ordered most recently updated first."""
        count_stmt = select(func.count(Conversation.id)).where(
            Conversation.user_id == owner_user_id
        )
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Conversation)
            .where(Conversation.user_id == owner_user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def add_message_for_owner(
        self,
        conversation_id: uuid.UUID,
        *,
        owner_user_id: uuid.UUID,
        role: str,
        content: str,
        citations_json: list[dict[str, Any]] | None = None,
    ) -> Message | None:
        """Append a message only when owner_user_id owns the conversation."""
        conv = await self.get_for_owner(conversation_id, owner_user_id=owner_user_id)
        if conv is None:
            return None
        msg = Message(
            id=uuid7(),
            conversation_id=conv.id,
            role=role,
            content=content,
            citations_json=citations_json,
        )
        self._session.add(msg)
        conv.updated_at = datetime.now(UTC)
        await self._session.flush()
        return msg

    async def list_messages_for_owner(
        self,
        conversation_id: uuid.UUID,
        *,
        owner_user_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Message] | None:
        """List chronological messages only when owner_user_id owns the conversation."""
        conv = await self.get_for_owner(conversation_id, owner_user_id=owner_user_id)
        if conv is None:
            return None
        stmt = (
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class WorkflowRepository(BaseRepository[WorkflowExecution]):
    """Data-access operations for workflow executions and tool executions."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, WorkflowExecution)

    async def create_execution(
        self, execution: WorkflowExecution
    ) -> WorkflowExecution:
        """Persist a new WorkflowExecution row."""
        return await self.add(execution)

    async def get_by_idempotency(
        self,
        actor_user_id: uuid.UUID,
        idempotency_key: str,
    ) -> WorkflowExecution | None:
        """Look up a workflow execution by actor and idempotency key."""
        stmt = select(WorkflowExecution).where(
            WorkflowExecution.actor_user_id == actor_user_id,
            WorkflowExecution.idempotency_key == idempotency_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_for_actor(
        self,
        workflow_id: uuid.UUID,
        *,
        actor_user_id: uuid.UUID,
    ) -> WorkflowExecution | None:
        """Fetch a workflow execution only if owned by actor_user_id."""
        stmt = select(WorkflowExecution).where(
            WorkflowExecution.id == workflow_id,
            WorkflowExecution.actor_user_id == actor_user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def update_execution_state(
        self,
        workflow_id: uuid.UUID,
        *,
        actor_user_id: uuid.UUID,
        status: str,
        selected_agent: str | None = None,
        completed_at: datetime | None = None,
        error_code: str | None = None,
    ) -> WorkflowExecution | None:
        """Update workflow execution state scoped to actor_user_id."""
        execution = await self.get_for_actor(workflow_id, actor_user_id=actor_user_id)
        if execution is None:
            return None
        execution.status = status
        if selected_agent is not None:
            execution.selected_agent = selected_agent
        if completed_at is not None:
            execution.completed_at = completed_at
        if error_code is not None:
            execution.error_code = error_code
        await self._session.flush()
        return execution

    async def create_tool_execution(
        self, tool_execution: ToolExecution
    ) -> ToolExecution:
        """Persist a new ToolExecution record."""
        self._session.add(tool_execution)
        await self._session.flush()
        return tool_execution

    async def get_tool_by_idempotency(
        self,
        workflow_execution_id: uuid.UUID,
        idempotency_key: str,
    ) -> ToolExecution | None:
        """Look up a tool execution by workflow_execution_id and idempotency_key."""
        stmt = select(ToolExecution).where(
            ToolExecution.workflow_execution_id == workflow_execution_id,
            ToolExecution.idempotency_key == idempotency_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def update_tool_outcome(
        self,
        tool_execution_id: uuid.UUID,
        *,
        outcome: str,
        latency_ms: float | None = None,
        completed_at: datetime | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> ToolExecution | None:
        """Update a ToolExecution outcome and completion metadata."""
        stmt = select(ToolExecution).where(ToolExecution.id == tool_execution_id)
        tool_exec = (await self._session.execute(stmt)).scalar_one_or_none()
        if tool_exec is None:
            return None
        tool_exec.outcome = outcome
        if latency_ms is not None:
            tool_exec.latency_ms = latency_ms
        if completed_at is not None:
            tool_exec.completed_at = completed_at
        if metadata_json is not None:
            tool_exec.metadata_json = metadata_json
        await self._session.flush()
        return tool_exec

    async def list_tool_executions(
        self, workflow_execution_id: uuid.UUID
    ) -> list[ToolExecution]:
        """List tool executions for a workflow in chronological order."""
        stmt = (
            select(ToolExecution)
            .where(ToolExecution.workflow_execution_id == workflow_execution_id)
            .order_by(ToolExecution.created_at.asc(), ToolExecution.id.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_stale_running_executions(
        self,
        *,
        cutoff: datetime,
        limit: int = 50,
    ) -> list[WorkflowExecution]:
        """Lock and return stale running workflows older than cutoff (SKIP LOCKED)."""
        stmt = (
            select(WorkflowExecution)
            .where(
                WorkflowExecution.status == "running",
                WorkflowExecution.started_at < cutoff,
            )
            .order_by(WorkflowExecution.started_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_pending_tool_executions(
        self, workflow_execution_id: uuid.UUID
    ) -> list[ToolExecution]:
        """Return pending ToolExecution rows for a workflow execution."""
        stmt = (
            select(ToolExecution)
            .where(
                ToolExecution.workflow_execution_id == workflow_execution_id,
                ToolExecution.outcome == "pending",
            )
            .order_by(ToolExecution.created_at.asc(), ToolExecution.id.asc())
            .with_for_update(skip_locked=True)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_expired_terminal_workflow_ids(
        self,
        *,
        cutoff: datetime,
        limit: int = 100,
    ) -> list[uuid.UUID]:
        """Return IDs of terminal workflows completed before cutoff for checkpoint retention."""
        stmt = (
            select(WorkflowExecution.id)
            .where(
                WorkflowExecution.status.in_(("completed", "failed", "cancelled")),
                WorkflowExecution.completed_at.is_not(None),
                WorkflowExecution.completed_at < cutoff,
            )
            .order_by(WorkflowExecution.completed_at.asc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class AccessRequestRepository(BaseRepository[AccessRequest]):
    """Data-access operations for pending-only AccessRequest records."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AccessRequest)

    async def create_pending_request(
        self, request: AccessRequest
    ) -> AccessRequest:
        """Persist a new pending AccessRequest (status forced to 'pending')."""
        request.status = "pending"
        return await self.add(request)

    async def get_by_idempotency(
        self,
        requester_user_id: uuid.UUID,
        idempotency_key: str,
    ) -> AccessRequest | None:
        """Look up an access request by requester and idempotency key."""
        stmt = select(AccessRequest).where(
            AccessRequest.requester_user_id == requester_user_id,
            AccessRequest.idempotency_key == idempotency_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_for_requester(
        self,
        request_id: uuid.UUID,
        *,
        requester_user_id: uuid.UUID,
    ) -> AccessRequest | None:
        """Fetch an access request only if owned by requester_user_id."""
        stmt = select(AccessRequest).where(
            AccessRequest.id == request_id,
            AccessRequest.requester_user_id == requester_user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_requester(
        self,
        requester_user_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AccessRequest], int]:
        """List access requests submitted by requester_user_id."""
        count_stmt = select(func.count(AccessRequest.id)).where(
            AccessRequest.requester_user_id == requester_user_id
        )
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(AccessRequest)
            .where(AccessRequest.requester_user_id == requester_user_id)
            .order_by(AccessRequest.created_at.desc(), AccessRequest.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total


class AdminWorkflowQueryRepository:
    """Admin-scoped read-only queries for workflow and tool execution monitoring."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_workflows(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
        agent: str | None = None,
        q: str | None = None,
    ) -> tuple[list[tuple[WorkflowExecution, str | None]], int]:
        """List workflow executions without exposing user conversation message text."""
        filters = []
        if status:
            filters.append(WorkflowExecution.status == status.strip())
        if agent:
            filters.append(WorkflowExecution.selected_agent == agent.strip())
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            filters.append(
                or_(
                    cast(WorkflowExecution.id, String).ilike(pattern),
                    WorkflowExecution.selected_agent.ilike(pattern),
                    WorkflowExecution.error_code.ilike(pattern),
                    User.email.ilike(pattern),
                )
            )

        count_stmt = (
            select(func.count(WorkflowExecution.id))
            .select_from(WorkflowExecution)
            .outerjoin(User, User.id == WorkflowExecution.actor_user_id)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(WorkflowExecution, User.email)
            .outerjoin(User, User.id == WorkflowExecution.actor_user_id)
            .order_by(WorkflowExecution.started_at.desc(), WorkflowExecution.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if filters:
            stmt = stmt.where(*filters)
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows], total

    async def get_workflow_detail(
        self, workflow_id: uuid.UUID
    ) -> tuple[WorkflowExecution, str | None, list[ToolExecution]] | None:
        """Fetch workflow execution metadata and its tool steps (no conversation messages)."""
        stmt = (
            select(WorkflowExecution, User.email)
            .outerjoin(User, User.id == WorkflowExecution.actor_user_id)
            .where(WorkflowExecution.id == workflow_id)
        )
        row = (await self._session.execute(stmt)).first()
        if row is None:
            return None
        tool_stmt = (
            select(ToolExecution)
            .where(ToolExecution.workflow_execution_id == workflow_id)
            .order_by(ToolExecution.created_at.asc(), ToolExecution.id.asc())
        )
        tools = list((await self._session.execute(tool_stmt)).scalars().all())
        return row[0], row[1], tools

    async def get_agent_execution_stats(self) -> dict[str, dict[str, Any]]:
        """Aggregate measured workflow execution counts and latest timestamp per agent."""
        stmt = select(
            WorkflowExecution.selected_agent,
            WorkflowExecution.status,
            func.count(WorkflowExecution.id),
            func.max(WorkflowExecution.started_at),
        ).group_by(WorkflowExecution.selected_agent, WorkflowExecution.status)
        rows = (await self._session.execute(stmt)).all()
        stats: dict[str, dict[str, Any]] = {}
        for agent_name, wf_status, cnt, last_at in rows:
            if not agent_name:
                continue
            entry = stats.setdefault(
                agent_name,
                {
                    "total_executions": 0,
                    "completed_count": 0,
                    "failed_count": 0,
                    "awaiting_approval_count": 0,
                    "last_execution_at": None,
                },
            )
            c_int = int(cnt)
            entry["total_executions"] += c_int
            if wf_status == "completed":
                entry["completed_count"] += c_int
            elif wf_status == "failed":
                entry["failed_count"] += c_int
            elif wf_status == "awaiting_approval":
                entry["awaiting_approval_count"] += c_int
            if last_at is not None and (
                entry["last_execution_at"] is None or last_at > entry["last_execution_at"]
            ):
                entry["last_execution_at"] = last_at
        return stats
