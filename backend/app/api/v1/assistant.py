"""Synchronous Assistant API endpoints for multi-agent workflows and conversations."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm import LLMProvider, get_llm_provider
from app.agents.nodes import AgentNodes
from app.api.dependencies import get_actor_context
from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.redis import get_redis_client
from app.schemas.assistant import (
    AssistantMessageRequest,
    AssistantTurnResponse,
    ConversationMessagesResponse,
    ConversationSummaryResponse,
    WorkflowStatusResponse,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.rate_limit import enforce_assistant_message_rate_limit
from app.services.workflow_service import WorkflowService
from app.tools.gateway import ToolGateway
from app.workflows.checkpointer import get_app_checkpointer
from app.workflows.graph import build_assistant_graph, run_assistant_graph
from app.workflows.state import AssistantGraphState

router = APIRouter(prefix="/assistant", tags=["assistant"])


class LangGraphWorkflowRunner:
    """Composes ToolGateway, AgentNodes, and LangGraph StateGraph at the API boundary."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        llm_provider: LLMProvider | None = None,
        opa_client: OPAClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm = llm_provider or get_llm_provider(self._settings)
        self._opa = opa_client or OPAClient(settings=self._settings)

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
        """Compile and run one persistent LangGraph turn."""
        gateway = ToolGateway(session, opa_client=self._opa, auto_commit=False)
        nodes = AgentNodes(
            llm=self._llm,
            tool_gateway=gateway,
            actor=actor,
            max_steps=max_steps,
            node_timeout_seconds=node_timeout_seconds,
        )
        graph = build_assistant_graph(nodes, checkpointer=checkpointer)
        return await run_assistant_graph(
            graph,
            initial_state,
            workflow_execution_id=workflow_execution_id,
            max_steps=max_steps,
        )


def _get_workflow_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> WorkflowService:
    checkpointer = get_app_checkpointer(request)
    return WorkflowService(
        session,
        checkpointer=checkpointer,
        runner=LangGraphWorkflowRunner(),
    )


@router.post(
    "/messages",
    response_model=AssistantTurnResponse,
    status_code=status.HTTP_200_OK,
)
async def send_assistant_message(
    payload: AssistantMessageRequest,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[WorkflowService, Depends(_get_workflow_service)],
    redis_client: Annotated[Redis, Depends(get_redis_client)],
) -> AssistantTurnResponse:
    """Send a message to the multi-agent assistant and return the synchronous turn result."""
    await enforce_assistant_message_rate_limit(
        redis_client,
        user_id=actor.user_id,
        settings=get_settings(),
    )
    return await service.send_message(actor, payload)


@router.get(
    "/conversations",
    response_model=PaginatedResponse[ConversationSummaryResponse],
    status_code=status.HTTP_200_OK,
)
async def list_conversations(
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[WorkflowService, Depends(_get_workflow_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[ConversationSummaryResponse]:
    """List conversations owned by the authenticated actor."""
    return await service.list_conversations(actor, limit=limit, offset=offset)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationMessagesResponse,
    status_code=status.HTTP_200_OK,
)
async def list_conversation_messages(
    conversation_id: uuid.UUID,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[WorkflowService, Depends(_get_workflow_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationMessagesResponse:
    """List messages for an owner-verified conversation (404 for non-owners)."""
    return await service.list_conversation_messages(
        actor,
        conversation_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/workflows/{workflow_execution_id}",
    response_model=WorkflowStatusResponse,
    status_code=status.HTTP_200_OK,
)
async def get_workflow_status(
    workflow_execution_id: uuid.UUID,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowStatusResponse:
    """Return actor-scoped workflow execution status and safe tool execution summary."""
    return await service.get_workflow_status(actor, workflow_execution_id)
