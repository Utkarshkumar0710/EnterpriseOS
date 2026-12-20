"""Managed PostgreSQL AsyncPostgresSaver lifecycle and bounded psycopg pool."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import FastAPI, Request
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import Settings

logger = logging.getLogger(__name__)


def to_psycopg_dsn(database_url: str) -> str:
    """Convert SQLAlchemy asyncpg/psycopg DSN into a standard libpq/psycopg3 DSN."""
    if database_url.startswith("postgresql+asyncpg://"):
        normalized = "postgresql://" + database_url.removeprefix("postgresql+asyncpg://")
    elif database_url.startswith("postgresql+psycopg://"):
        normalized = "postgresql://" + database_url.removeprefix("postgresql+psycopg://")
    else:
        normalized = database_url

    parts = urlsplit(normalized)
    if not parts.query:
        return normalized

    params = parse_qsl(parts.query, keep_blank_values=True)
    has_sslmode = any(k == "sslmode" for k, _ in params)
    translated: list[tuple[str, str]] = []
    changed = False

    for key, value in params:
        if key == "ssl" and value.lower() == "require":
            changed = True
            if not has_sslmode:
                translated.append(("sslmode", "require"))
                has_sslmode = True
        else:
            translated.append((key, value))

    if not changed:
        return normalized

    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(translated), parts.fragment)
    )


class CheckpointManager:
    """Owns a bounded psycopg AsyncConnectionPool and AsyncPostgresSaver instance."""

    def __init__(
        self,
        dsn: str,
        *,
        min_size: int = 1,
        max_size: int = 5,
    ) -> None:
        self._dsn = to_psycopg_dsn(dsn)
        self._pool: AsyncConnectionPool = AsyncConnectionPool(
            conninfo=self._dsn,
            min_size=min_size,
            max_size=max_size,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        self._saver: AsyncPostgresSaver | None = None

    @property
    def saver(self) -> AsyncPostgresSaver:
        """Return the initialized AsyncPostgresSaver or raise RuntimeError."""
        if self._saver is None:
            raise RuntimeError("CheckpointManager has not been opened.")
        return self._saver

    async def open(self) -> AsyncPostgresSaver:
        """Open the bounded pool and verify checkpoint tables exist (no DDL)."""
        await self._pool.open(wait=True, timeout=5.0)
        async with self._pool.connection() as conn:
            await conn.execute("SELECT 1 FROM checkpoints LIMIT 0")
        self._saver = AsyncPostgresSaver(self._pool)  # type: ignore[arg-type]
        return self._saver

    async def close(self) -> None:
        """Gracefully close the underlying psycopg connection pool."""
        self._saver = None
        await self._pool.close()


@asynccontextmanager
async def open_checkpointer(
    dsn: str,
    *,
    min_size: int = 1,
    max_size: int = 5,
) -> AsyncIterator[AsyncPostgresSaver]:
    """Async context manager for an isolated bounded AsyncPostgresSaver."""
    manager = CheckpointManager(dsn, min_size=min_size, max_size=max_size)
    try:
        yield await manager.open()
    finally:
        await manager.close()


async def init_checkpointer_for_app(app: FastAPI, settings: Settings) -> None:
    """Initialize bounded AsyncPostgresSaver during FastAPI lifespan startup.

    Never falls back to in-memory checkpoints on failure.
    """
    manager = CheckpointManager(
        settings.database_url_value,
        min_size=settings.checkpoint_pool_min_size,
        max_size=settings.checkpoint_pool_max_size,
    )
    try:
        saver = await manager.open()
    except Exception as exc:
        logger.warning(
            "PostgreSQL checkpointer initialization failed; assistant workflows will fail closed.",
            extra={"error_type": type(exc).__name__},
        )
        await manager.close()
        app.state.checkpoint_manager = None
        app.state.checkpointer = None
        app.state._checkpoint_lifespan_failed = True
        return

    app.state.checkpoint_manager = manager
    app.state.checkpointer = saver
    app.state._checkpoint_lifespan_failed = False


async def close_checkpointer_for_app(app: FastAPI) -> None:
    """Close the shared PostgreSQL checkpointer pool on FastAPI shutdown."""
    manager: CheckpointManager | None = getattr(app.state, "checkpoint_manager", None)
    if manager is not None:
        await manager.close()
        app.state.checkpoint_manager = None
        app.state.checkpointer = None


def get_app_checkpointer(request: Request) -> AsyncPostgresSaver | None:
    """Return the app-level AsyncPostgresSaver if healthy, else None."""
    if getattr(request.app.state, "_checkpoint_lifespan_failed", False):
        return None
    return getattr(request.app.state, "checkpointer", None)
