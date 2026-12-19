"""Managed async Redis client lifecycle and FastAPI dependency."""

import asyncio
import inspect
import logging

import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings
from app.services.exceptions import ServiceUnavailableError

logger = logging.getLogger(__name__)


def create_redis_client(settings: Settings) -> Redis:
    """Create a configured async Redis client with bounded timeouts."""
    return aioredis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=False,
        socket_connect_timeout=settings.redis_timeout_seconds,
        socket_timeout=settings.redis_timeout_seconds,
    )


async def init_redis_for_app(app: FastAPI, settings: Settings) -> None:
    """Initialize and ping the shared Redis client during FastAPI lifespan startup."""
    client = create_redis_client(settings)
    try:
        ping_call = client.ping()
        if inspect.isawaitable(ping_call):
            await asyncio.wait_for(ping_call, timeout=settings.redis_timeout_seconds)
    except (RedisError, TimeoutError, OSError):
        logger.warning(
            "Redis startup connectivity check failed; auth rate-limited endpoints will fail closed."
        )
        await client.aclose()
        app.state.redis = None
        app.state._redis_lifespan_failed = True
        return

    app.state.redis = client
    app.state._redis_lifespan_failed = False


async def close_redis_for_app(app: FastAPI) -> None:
    """Close the shared Redis client during FastAPI lifespan shutdown."""
    client: Redis | None = getattr(app.state, "redis", None)
    if client is not None:
        await client.aclose()
        app.state.redis = None


async def get_redis_client(request: Request) -> Redis:
    """Return the shared Redis client or fail closed with 503 if unavailable."""
    if getattr(request.app.state, "_redis_lifespan_failed", False):
        raise ServiceUnavailableError(
            "Authentication service is temporarily unavailable."
        )

    client: Redis | None = getattr(request.app.state, "redis", None)
    if client is None:
        settings = get_settings()
        client = create_redis_client(settings)
        request.app.state.redis = client
    return client
