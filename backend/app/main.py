"""EnterpriseOS FastAPI entry point."""

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.database import dispose_engine, get_session_factory
from app.core.ids import uuid7
from app.core.logging import configure_logging, correlation_id_ctx, request_id_ctx
from app.core.metrics import metrics
from app.core.redis import close_redis_for_app, get_redis_client, init_redis_for_app
from app.services.exceptions import DomainError, RateLimitError
from app.workflows.checkpointer import close_checkpointer_for_app, init_checkpointer_for_app


async def _check_db_ready(timeout_seconds: float = 1.0) -> str:
    try:
        session_factory = get_session_factory()

        async def _ping() -> None:
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))

        await asyncio.wait_for(_ping(), timeout=timeout_seconds)
        return "ok"
    except Exception:
        return "unavailable"


async def _check_redis_ready(request: Request, timeout_seconds: float) -> str:
    try:
        client = await get_redis_client(request)
        await asyncio.wait_for(client.ping(), timeout=timeout_seconds)  # type: ignore[arg-type]
        return "ok"
    except Exception:
        return "unavailable"


async def _check_opa_ready(opa_url: str, timeout_ms: int) -> str:
    url = f"{opa_url.rstrip('/')}/health"
    timeout_seconds = max(0.1, timeout_ms / 1000.0)
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            return "unavailable"
        payload = resp.json()
        if not isinstance(payload, dict):
            return "unavailable"
        return "ok"
    except Exception:
        return "unavailable"


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create the FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(app_env=settings.app_env)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        app_instance.state.is_shutting_down = False
        try:
            await init_redis_for_app(app_instance, settings)
            await init_checkpointer_for_app(app_instance, settings)
            yield
        finally:
            app_instance.state.is_shutting_down = True
            with contextlib.suppress(Exception):
                await close_checkpointer_for_app(app_instance)
            with contextlib.suppress(Exception):
                await close_redis_for_app(app_instance)
            await dispose_engine()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url=f"{settings.api_v1_prefix}/docs" if settings.app_env != "production" else None,
        openapi_url=f"{settings.api_v1_prefix}/openapi.json"
        if settings.app_env != "production"
        else None,
        lifespan=lifespan,
    )
    app.state.is_shutting_down = False

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def observability_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = (
            request.headers.get("X-Request-ID")
            or request.headers.get("X-Correlation-ID")
            or uuid7().hex
        )
        corr_id = request.headers.get("X-Correlation-ID") or req_id
        req_token = request_id_ctx.set(req_id)
        corr_token = correlation_id_ctx.set(corr_id)
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers.setdefault("X-Request-ID", req_id)
            response.headers.setdefault("X-Correlation-ID", corr_id)
            return response
        finally:
            duration = time.perf_counter() - start
            route = request.scope.get("route")
            route_path = getattr(route, "path", None) or request.url.path
            metrics.record_http_request(
                method=request.method,
                path=route_path,
                status_code=status_code,
                duration_seconds=duration,
            )
            request_id_ctx.reset(req_token)
            correlation_id_ctx.reset(corr_token)

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics() -> PlainTextResponse:
        """Prometheus text exposition endpoint (intended for internal scraping only)."""
        return PlainTextResponse(
            metrics.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @app.exception_handler(DomainError)
    async def domain_error_handler(
        _request: Request, exc: DomainError
    ) -> JSONResponse:
        headers: dict[str, str] | None = None
        if isinstance(exc, RateLimitError):
            headers = {"Retry-After": str(exc.retry_after_seconds)}
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.error_code},
            headers=headers,
        )

    @app.get(f"{settings.api_v1_prefix}/health/live", tags=["health"])
    async def health_live() -> dict[str, str]:
        """Liveness probe (no external dependencies)."""
        return {"status": "ok", "service": settings.app_name}

    @app.get(f"{settings.api_v1_prefix}/health/ready", tags=["health"])
    async def health_ready(request: Request) -> JSONResponse:
        """Readiness probe checking shutdown state, PostgreSQL, Redis, and OPA."""
        if getattr(request.app.state, "is_shutting_down", False):
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "checks": {"shutdown": "draining"}},
            )

        db_status, redis_status, opa_status = await asyncio.gather(
            _check_db_ready(timeout_seconds=1.0),
            _check_redis_ready(request, timeout_seconds=settings.redis_timeout_seconds),
            _check_opa_ready(settings.opa_url, timeout_ms=settings.opa_timeout_ms),
        )
        checks = {
            "database": db_status,
            "redis": redis_status,
            "opa": opa_status,
        }
        all_ok = all(v == "ok" for v in checks.values())
        return JSONResponse(
            status_code=200 if all_ok else 503,
            content={"status": "ready" if all_ok else "not_ready", "checks": checks},
        )

    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
