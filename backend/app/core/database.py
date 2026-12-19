"""Async SQLAlchemy engine and session lifecycle management (runtime role)."""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def create_db_engine(
    database_url: str,
    *,
    echo: bool = False,
    pool_size: int = 5,
    max_overflow: int = 10,
) -> AsyncEngine:
    """Create a configured async SQLAlchemy engine."""
    return create_async_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
    )


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    """Return cached runtime AsyncEngine configured with restricted DATABASE_URL."""
    settings = get_settings()
    return create_db_engine(
        settings.database_url_value,
        echo=settings.app_debug,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return cached async session factory."""
    return async_sessionmaker(
        bind=get_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Yield a transactional AsyncSession, rolling back on unhandled errors."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """Dispose the cached runtime engine on application shutdown."""
    if get_engine.cache_info().currsize > 0:
        engine = get_engine()
        await engine.dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
