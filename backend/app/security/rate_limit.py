"""Atomic Redis Lua sliding-window rate limiter for authentication endpoints."""

import asyncio
import hashlib
import inspect
import math
import time
import uuid
from collections.abc import Awaitable
from typing import Any, Protocol

from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.ids import uuid7
from app.core.metrics import metrics
from app.services.exceptions import RateLimitError, ServiceUnavailableError

_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms - window_ms)
local count = redis.call('ZCARD', key)

if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_ms = window_ms
    if oldest[2] ~= nil then
        retry_ms = math.max(1000, (tonumber(oldest[2]) + window_ms) - now_ms)
    end
    return {0, count, math.ceil(retry_ms / 1000)}
end

redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)
return {1, count + 1, 0}
"""


class AsyncRedisEval(Protocol):
    """Minimal async Redis eval interface for production and test fakes."""

    def eval(
        self, script: str, numkeys: int, *keys_and_args: str | int
    ) -> Awaitable[Any] | Any:
        """Execute a Lua script atomically against Redis."""
        ...


def hash_rate_limit_identifier(raw_identifier: str) -> str:
    """Normalize and SHA-256 hash an identifier (never store raw emails in Redis)."""
    normalized = raw_identifier.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


async def check_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    timeout_seconds: float = 1.0,
    unavailable_message: str = "Authentication service is temporarily unavailable.",
) -> None:
    """Enforce an atomic sliding-window limit; fail closed with 503 on Redis errors."""
    now_ms = int(time.time() * 1000)
    window_ms = window_seconds * 1000
    member = f"{now_ms}:{uuid7().hex}"

    scope = key.split(":", 2)[1] if ":" in key else "unknown"
    try:
        eval_res = redis_client.eval(
            _SLIDING_WINDOW_LUA, 1, key, now_ms, window_ms, limit, member
        )
        raw_result = (
            await asyncio.wait_for(eval_res, timeout=timeout_seconds)
            if inspect.isawaitable(eval_res)
            else eval_res
        )
    except (RedisError, TimeoutError, OSError) as exc:
        metrics.record_rate_limit_decision(scope=scope, decision="unavailable")
        raise ServiceUnavailableError(unavailable_message) from exc

    if not isinstance(raw_result, (list, tuple)) or len(raw_result) < 3:
        metrics.record_rate_limit_decision(scope=scope, decision="unavailable")
        raise ServiceUnavailableError(unavailable_message)

    try:
        allowed = int(raw_result[0])
        retry_after = max(1, int(raw_result[2]))
    except (TypeError, ValueError) as exc:
        metrics.record_rate_limit_decision(scope=scope, decision="unavailable")
        raise ServiceUnavailableError(unavailable_message) from exc

    if allowed == 0:
        metrics.record_rate_limit_decision(scope=scope, decision="blocked")
        raise RateLimitError(
            "Too many requests. Please try again later.",
            retry_after_seconds=math.ceil(retry_after),
        )
    metrics.record_rate_limit_decision(scope=scope, decision="allowed")


async def enforce_login_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    client_ip: str,
    email: str,
    settings: Settings,
) -> None:
    """Enforce login limits: 10/min per IP and 5/min per hashed normalized email."""
    await check_rate_limit(
        redis_client,
        key=f"rl:auth:login:ip:{client_ip}",
        limit=settings.rate_limit_login_ip_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
    )
    email_hash = hash_rate_limit_identifier(email)
    await check_rate_limit(
        redis_client,
        key=f"rl:auth:login:email:{email_hash}",
        limit=settings.rate_limit_login_email_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
    )


async def enforce_refresh_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    client_ip: str,
    settings: Settings,
) -> None:
    """Enforce refresh limit: 20/min per IP."""
    await check_rate_limit(
        redis_client,
        key=f"rl:auth:refresh:ip:{client_ip}",
        limit=settings.rate_limit_refresh_ip_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
    )


async def enforce_knowledge_query_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    user_id: uuid.UUID,
    client_ip: str,
    settings: Settings,
) -> None:
    """Enforce per-user and per-IP rate limits for Knowledge Base RAG queries."""
    await check_rate_limit(
        redis_client,
        key=f"rl:kb:query:user:{user_id}",
        limit=settings.rate_limit_kb_query_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Knowledge Base service is temporarily unavailable.",
    )
    await check_rate_limit(
        redis_client,
        key=f"rl:kb:query:ip:{client_ip}",
        limit=settings.rate_limit_kb_query_limit * 2,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Knowledge Base service is temporarily unavailable.",
    )


async def enforce_document_upload_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    user_id: uuid.UUID,
    client_ip: str,
    settings: Settings,
) -> None:
    """Enforce per-user and per-IP rate limits for Knowledge Base document uploads."""
    await check_rate_limit(
        redis_client,
        key=f"rl:kb:upload:user:{user_id}",
        limit=settings.rate_limit_kb_upload_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Knowledge Base service is temporarily unavailable.",
    )
    await check_rate_limit(
        redis_client,
        key=f"rl:kb:upload:ip:{client_ip}",
        limit=settings.rate_limit_kb_upload_limit * 2,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Knowledge Base service is temporarily unavailable.",
    )


async def enforce_password_change_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    user_id: uuid.UUID,
    client_ip: str,
    settings: Settings,
) -> None:
    """Enforce per-user and per-IP rate limits on password changes."""
    await check_rate_limit(
        redis_client,
        key=f"rl:auth:password_change:user:{user_id}",
        limit=settings.rate_limit_password_change_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
    )
    await check_rate_limit(
        redis_client,
        key=f"rl:auth:password_change:ip:{client_ip}",
        limit=settings.rate_limit_password_change_limit * 2,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
    )


async def enforce_assistant_message_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    user_id: uuid.UUID,
    settings: Settings,
) -> None:
    """Enforce per-user rate limit on assistant workflow turns."""
    await check_rate_limit(
        redis_client,
        key=f"rl:assistant:message:user:{user_id}",
        limit=settings.rate_limit_assistant_message_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Assistant service is temporarily unavailable.",
    )


async def enforce_ticket_write_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    user_id: uuid.UUID,
    settings: Settings,
) -> None:
    """Enforce per-user rate limit on ticket creation and comment writes."""
    await check_rate_limit(
        redis_client,
        key=f"rl:tickets:write:user:{user_id}",
        limit=settings.rate_limit_ticket_write_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Ticketing service is temporarily unavailable.",
    )


async def enforce_approval_decision_rate_limit(
    redis_client: AsyncRedisEval,
    *,
    user_id: uuid.UUID,
    settings: Settings,
) -> None:
    """Enforce per-user rate limit on approval decision submissions."""
    await check_rate_limit(
        redis_client,
        key=f"rl:approvals:decision:user:{user_id}",
        limit=settings.rate_limit_approval_decision_limit,
        window_seconds=settings.rate_limit_window_seconds,
        timeout_seconds=settings.redis_timeout_seconds,
        unavailable_message="Approval service is temporarily unavailable.",
    )
