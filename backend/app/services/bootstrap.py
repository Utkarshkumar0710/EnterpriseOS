"""Idempotent bootstrap helper for initial system roles (no hardcoded admin users)."""

import asyncio

from app.core.database import dispose_engine, get_session_factory
from app.services.role_service import RoleService


async def seed_initial_roles() -> list[str]:
    """Ensure the three initial roles (employee, manager, admin) exist in PostgreSQL."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        roles = await RoleService(session).ensure_initial_roles()
        return [r.name for r in roles]


async def _main() -> None:
    try:
        names = await seed_initial_roles()
        print(f"Bootstrapped initial roles: {', '.join(names)}")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(_main())
