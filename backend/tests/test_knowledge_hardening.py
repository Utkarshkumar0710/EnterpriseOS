"""Phase 4.5 hardening tests: thread offload, concurrent upload conflicts, and KB rate limits."""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.core.redis import get_redis_client
from app.main import create_app
from app.models.identity import Role, User, UserRole, UserSession
from app.rag.embeddings import DeterministicOfflineEmbedder
from app.schemas.knowledge import (
    DocumentAccessLevel,
    DocumentMimeType,
    DocumentUploadRequest,
)
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ActorContext
from app.security.jwt import create_access_token
from app.security.passwords import hash_initial_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from app.services.document_service import DocumentService
from app.services.exceptions import ConflictError
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _run_alembic(mig_url: str, *args: str) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    python_exe = backend_dir / ".venv" / "Scripts" / "python.exe"
    env = os.environ.copy()
    env["MIGRATION_DATABASE_URL"] = mig_url
    proc = subprocess.run(  # noqa: S603
        [str(python_exe), "-m", "alembic", *args],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Alembic {' '.join(args)} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )


@pytest.fixture
async def isolated_hardening_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create a disposable PostgreSQL DB for Phase 4.5 concurrency and rate-limit tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_4_5_{uuid7().hex[-8:]}"

    maint_engine = create_db_engine(
        base_mig.set(database="postgres").render_as_string(hide_password=False)
    )
    async with maint_engine.connect() as conn:
        conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn_ac.execute(text(f"CREATE DATABASE {db_name} OWNER enterpriseos_app"))
        await conn_ac.execute(
            text(f"GRANT CONNECT ON DATABASE {db_name} TO enterpriseos_runtime")
        )

    iso_mig_url = base_mig.set(database=db_name).render_as_string(hide_password=False)
    iso_rt_url = base_rt.set(database=db_name).render_as_string(hide_password=False)
    _run_alembic(iso_mig_url, "upgrade", "head")

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    try:
        yield factory
    finally:
        await rt_engine.dispose()
        async with maint_engine.connect() as conn:
            conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn_ac.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": db_name},
            )
            await conn_ac.execute(text(f"DROP DATABASE IF EXISTS {db_name}"))
        await maint_engine.dispose()


class _SlowSyncEmbedder(DeterministicOfflineEmbedder):
    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        time.sleep(0.18)
        return super().embed_texts(texts)


class _InMemoryEvalRedis:
    """Thread-safe in-memory Redis eval stub mimicking _SLIDING_WINDOW_LUA."""

    def __init__(self) -> None:
        self._buckets: dict[str, list[int]] = {}

    async def eval(
        self,
        _script: str,
        _numkeys: int,
        key: str,
        now_ms: int,
        window_ms: int,
        limit: int,
        _member: str,
    ) -> list[int]:
        entries = [ts for ts in self._buckets.get(key, []) if ts > now_ms - window_ms]
        if len(entries) >= limit:
            retry_ms = max(1000, (entries[0] + window_ms) - now_ms)
            self._buckets[key] = entries
            return [0, len(entries), (retry_ms + 999) // 1000]
        entries.append(now_ms)
        self._buckets[key] = entries
        return [1, len(entries), 0]


class _BrokenRedis:
    async def eval(self, *_args: object, **_kwargs: object) -> object:
        raise RedisError("Simulated Redis outage")


@pytest.mark.asyncio
async def test_event_loop_responsiveness_and_concurrent_upload_conflicts(
    isolated_hardening_db: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    """Verify asyncio.to_thread keeps event loop responsive and concurrent conflicts map to 409."""
    settings = Settings(knowledge_storage_dir=tmp_path)

    async with isolated_hardening_db() as seed:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        admin = User(
            id=uuid7(),
            employee_code="EMP-H01",
            email="hardening.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Hardening Admin",
            is_active=True,
            must_change_password=False,
        )
        seed.add_all([admin_role, admin])
        await seed.flush()
        seed.add(UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True))
        await seed.commit()
        admin_id = admin.id

    admin_actor = ActorContext(user_id=admin_id, role_names=frozenset({ROLE_ADMIN}))

    # 1. Event-loop responsiveness during slow synchronous embedding
    ticks = 0

    async def heartbeat() -> None:
        nonlocal ticks
        for _ in range(6):
            await asyncio.sleep(0.025)
            ticks += 1

    async with isolated_hardening_db() as s1:
        slow_svc = DocumentService(s1, settings=settings, embedder=_SlowSyncEmbedder())
        upload_task = asyncio.create_task(
            slow_svc.upload_and_ingest(
                admin_actor,
                DocumentUploadRequest(
                    title="Slow Offloaded Doc",
                    file_name="slow.txt",
                    mime_type=DocumentMimeType.TEXT,
                    access_level=DocumentAccessLevel.PUBLIC,
                ),
                b"Offloaded synchronous ingestion content.",
            )
        )
        hb_task = asyncio.create_task(heartbeat())
        base_doc, _ = await asyncio.gather(upload_task, hb_task)
        assert ticks >= 4
        assert base_doc.status.value == "ready"

    # 2. Concurrent duplicate SHA-256 uploads -> one succeeds, one raises ConflictError (409)
    dup_bytes = b"Concurrent duplicate upload payload 4.5."

    async def do_dup_upload(title: str) -> object:
        async with isolated_hardening_db() as sess:
            svc = DocumentService(sess, settings=settings)
            return await svc.upload_and_ingest(
                admin_actor,
                DocumentUploadRequest(
                    title=title,
                    file_name="dup.txt",
                    mime_type=DocumentMimeType.TEXT,
                    access_level=DocumentAccessLevel.PUBLIC,
                ),
                dup_bytes,
            )

    dup_results = await asyncio.gather(
        do_dup_upload("Dup A"),
        do_dup_upload("Dup B"),
        return_exceptions=True,
    )
    dup_successes = [r for r in dup_results if not isinstance(r, BaseException)]
    dup_conflicts = [r for r in dup_results if isinstance(r, ConflictError)]
    assert len(dup_successes) == 1
    assert len(dup_conflicts) == 1

    # 3. Concurrent version creation on same version_group_id -> one v2, one ConflictError
    async def do_version_upload(suffix: str) -> object:
        async with isolated_hardening_db() as sess:
            svc = DocumentService(sess, settings=settings)
            return await svc.upload_and_ingest(
                admin_actor,
                DocumentUploadRequest(
                    title=f"Versioned {suffix}",
                    file_name=f"v2_{suffix}.txt",
                    mime_type=DocumentMimeType.TEXT,
                    access_level=DocumentAccessLevel.PUBLIC,
                    version_group_id=base_doc.version_group_id,
                ),
                f"Unique versioned content {suffix}".encode(),
            )

    ver_results = await asyncio.gather(
        do_version_upload("A"),
        do_version_upload("B"),
        return_exceptions=True,
    )
    ver_successes = [r for r in ver_results if not isinstance(r, BaseException)]
    ver_conflicts = [r for r in ver_results if isinstance(r, ConflictError)]
    assert len(ver_successes) == 1
    assert len(ver_conflicts) == 1

    # 4. Unexpected IntegrityError is NOT misclassified as ConflictError
    async with isolated_hardening_db() as sess:
        svc = DocumentService(sess, settings=settings)
        unexpected = IntegrityError("INSERT ...", {}, Exception("not-null violation"))
        assert svc._map_upload_integrity_error(unexpected) is None


@pytest.mark.asyncio
async def test_kb_query_and_upload_rate_limiting_and_redis_fail_closed(
    isolated_hardening_db: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    """Verify Redis rate limits (429 + Retry-After), user isolation, and 503 fail-closed."""
    test_settings = Settings(
        knowledge_storage_dir=tmp_path,
        rate_limit_kb_query_limit=2,
        rate_limit_kb_upload_limit=2,
        rate_limit_window_seconds=60,
    )

    async with isolated_hardening_db() as seed:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        emp_role = Role(id=uuid7(), name=ROLE_EMPLOYEE, description="Employee")
        admin = User(
            id=uuid7(),
            employee_code="EMP-RL01",
            email="rl.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="RL Admin",
            is_active=True,
            must_change_password=False,
        )
        emp1 = User(
            id=uuid7(),
            employee_code="EMP-RL02",
            email="rl.emp1@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="RL Emp 1",
            is_active=True,
            must_change_password=False,
        )
        emp2 = User(
            id=uuid7(),
            employee_code="EMP-RL03",
            email="rl.emp2@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="RL Emp 2",
            is_active=True,
            must_change_password=False,
        )
        seed.add_all([admin_role, emp_role, admin, emp1, emp2])
        await seed.flush()
        seed.add_all(
            [
                UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp1.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=emp2.id, role_id=emp_role.id, is_primary=True),
            ]
        )
        headers: dict[str, dict[str, str]] = {}
        for name, u in [("admin", admin), ("emp1", emp1), ("emp2", emp2)]:
            sid = uuid7()
            seed.add(
                UserSession(
                    id=sid,
                    user_id=u.id,
                    family_id=uuid7(),
                    refresh_token_hash=hash_refresh_token(generate_refresh_token()),
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
            tok = create_access_token(user_id=u.id, session_id=sid, settings=test_settings)
            headers[name] = {"Authorization": f"Bearer {tok}"}
        await seed.commit()

    app = create_app(test_settings)

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with isolated_hardening_db() as s:
            yield s

    redis_stub = _InMemoryEvalRedis()
    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_redis_client] = lambda: redis_stub

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1. Query rate limit: 2 allowed, 3rd returns 429 with Retry-After
        for _ in range(2):
            ok = await client.post(
                "/api/v1/knowledge/query",
                headers=headers["emp1"],
                json={"query": "security policy overview"},
            )
            assert ok.status_code == 200

        limited = await client.post(
            "/api/v1/knowledge/query",
            headers=headers["emp1"],
            json={"query": "security policy overview"},
        )
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) >= 1

        # 2. Separate user isolation: emp2 still succeeds
        emp2_ok = await client.post(
            "/api/v1/knowledge/query",
            headers=headers["emp2"],
            json={"query": "security policy overview"},
        )
        assert emp2_ok.status_code == 200

        # 3. Upload rate limit: 2 allowed, 3rd returns 429
        for idx in range(2):
            up = await client.post(
                "/api/v1/documents",
                headers=headers["admin"],
                files={"file": (f"doc{idx}.txt", f"Unique content {idx}".encode(), "text/plain")},
                data={"title": f"Rate Doc {idx}", "access_level": "public"},
            )
            assert up.status_code == 201

        up_limited = await client.post(
            "/api/v1/documents",
            headers=headers["admin"],
            files={"file": ("doc2.txt", b"Unique content 2", "text/plain")},
            data={"title": "Rate Doc 2", "access_level": "public"},
        )
        assert up_limited.status_code == 429
        assert int(up_limited.headers["retry-after"]) >= 1

        # 4. Redis outage -> fail closed with 503 on both endpoints
        app.dependency_overrides[get_redis_client] = lambda: _BrokenRedis()
        q_503 = await client.post(
            "/api/v1/knowledge/query",
            headers=headers["emp2"],
            json={"query": "security policy overview"},
        )
        assert q_503.status_code == 503

        u_503 = await client.post(
            "/api/v1/documents",
            headers=headers["admin"],
            files={"file": ("doc3.txt", b"Unique content 3", "text/plain")},
            data={"title": "Outage Doc", "access_level": "public"},
        )
        assert u_503.status_code == 503
