"""Pytest fixtures for Phase 2.1 database foundation tests."""

import asyncio
import sys
from collections.abc import AsyncIterator

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker


@pytest.fixture(scope="session")
def event_loop_policy() -> asyncio.AbstractEventLoopPolicy:
    """Use SelectorEventLoop on Windows so psycopg3 async pools work cleanly."""
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest.fixture
async def runtime_engine() -> AsyncIterator[AsyncEngine]:
    """Create an isolated async engine using the restricted runtime DATABASE_URL."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def runtime_session(runtime_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Yield a runtime AsyncSession wrapped in a rolled-back transaction."""
    async with runtime_engine.connect() as conn:
        trans = await conn.begin()
        factory = async_sessionmaker(
            bind=conn,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        async with factory() as session:
            try:
                yield session
            finally:
                await trans.rollback()
