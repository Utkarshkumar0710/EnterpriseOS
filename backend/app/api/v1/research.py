"""Administrator-only read-only API router for Phase 6 benchmark results."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import get_actor_context
from app.schemas.research import (
    ResearchConditionId,
    ResearchRunListResponse,
    ResearchSuiteDetailResponse,
    ResearchSuiteListResponse,
)
from app.security.context import ActorContext
from app.services.research_results_service import ResearchResultsService

router = APIRouter(prefix="/research", tags=["research"])


def _get_research_service() -> ResearchResultsService:
    return ResearchResultsService()


@router.get(
    "/suites",
    response_model=ResearchSuiteListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_research_suites(
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[ResearchResultsService, Depends(_get_research_service)],
) -> ResearchSuiteListResponse:
    """List persisted offline benchmark suites (Administrator only)."""
    return service.list_suites(is_admin=actor.is_admin)


@router.get(
    "/suites/{suite_id}",
    response_model=ResearchSuiteDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_research_suite_detail(
    suite_id: str,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[ResearchResultsService, Depends(_get_research_service)],
) -> ResearchSuiteDetailResponse:
    """Retrieve A/B/C comparison metrics for a suite (Administrator only)."""
    return service.get_suite_detail(is_admin=actor.is_admin, suite_id=suite_id)


@router.get(
    "/suites/{suite_id}/runs",
    response_model=ResearchRunListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_research_suite_runs(
    suite_id: str,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[ResearchResultsService, Depends(_get_research_service)],
    condition: Annotated[ResearchConditionId | None, Query()] = None,
    scenario_id: Annotated[str | None, Query(max_length=64)] = None,
    execution_status: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ResearchRunListResponse:
    """List paginated task-level runs and failures for a suite (Administrator only)."""
    return service.list_suite_runs(
        is_admin=actor.is_admin,
        suite_id=suite_id,
        condition=condition,
        scenario_id=scenario_id,
        execution_status=execution_status,
        limit=limit,
        offset=offset,
    )
