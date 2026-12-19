"""Isolated database and migration tests for Phase 4.1 Knowledge Base foundation."""

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    CompanyPolicy,
    Department,
    Document,
    DocumentChunk,
    DocumentPermission,
    Role,
    User,
)
from app.security.passwords import hash_initial_password
from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError, ProgrammingError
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
async def isolated_knowledge_db() -> AsyncIterator[dict[str, object]]:
    """Create a disposable PostgreSQL DB, test up/down/up, and drop it afterward."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_4_1_{uuid7().hex[-8:]}"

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
    _run_alembic(iso_mig_url, "downgrade", "0003_tickets_notifications")

    mig_engine = create_db_engine(iso_mig_url)
    async with mig_engine.connect() as conn:
        tables_after_down = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
            )
        ).scalars().all()
        assert "documents" not in tables_after_down
        assert "document_permissions" not in tables_after_down
        assert "document_chunks" not in tables_after_down
        assert "company_policies" not in tables_after_down
        # Phase 2 and Phase 3 tables preserved
        assert "users" in tables_after_down
        assert "audit_logs" in tables_after_down
        assert "support_tickets" in tables_after_down
        assert "ticket_events" in tables_after_down
        assert "notifications" in tables_after_down

    _run_alembic(iso_mig_url, "upgrade", "head")

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

    try:
        yield {
            "mig_engine": mig_engine,
            "rt_engine": rt_engine,
            "factory": factory,
            "db_name": db_name,
        }
    finally:
        await rt_engine.dispose()
        await mig_engine.dispose()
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


async def _seed_user_dept_role(session: AsyncSession) -> tuple[User, Department, Role]:
    dept = Department(id=uuid7(), code="IT", name="Information Technology", is_active=True)
    role = Role(id=uuid7(), name="employee", description="Employee role")
    user = User(
        id=uuid7(),
        employee_code="EMP-401",
        email="kb.user@enterpriseos.local",
        full_name="KB Test User",
        password_hash=hash_initial_password(),
        is_active=True,
        must_change_password=False,
    )
    session.add_all([dept, role, user])
    await session.flush()
    return user, dept, role


@pytest.mark.asyncio
async def test_knowledge_schema_indexes_and_runtime_grants(
    isolated_knowledge_db: dict[str, object],
) -> None:
    """Verify all 4 tables, pgvector HNSW/GIN indexes, and least-privilege grants."""
    rt_engine = isolated_knowledge_db["rt_engine"]
    async with rt_engine.connect() as conn:  # type: ignore[attr-defined]
        tables = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
            )
        ).scalars().all()
        for tbl in ("documents", "document_permissions", "document_chunks", "company_policies"):
            assert tbl in tables

        indexes = (
            await conn.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename IN "
                    "('documents', 'document_permissions', 'document_chunks', 'company_policies')"
                )
            )
        ).all()
        index_map = {row[0]: row[1] for row in indexes}
        assert "uq_documents_version_group_latest" in index_map
        assert "uq_documents_active_sha256" in index_map
        assert "uq_document_permissions_user" in index_map
        assert "uq_document_permissions_role" in index_map
        assert "uq_document_permissions_department" in index_map
        assert "ix_document_chunks_embedding_hnsw" in index_map
        assert "USING hnsw" in index_map["ix_document_chunks_embedding_hnsw"]
        assert "vector_cosine_ops" in index_map["ix_document_chunks_embedding_hnsw"]
        assert "ix_document_chunks_content_tsv" in index_map
        assert "USING gin" in index_map["ix_document_chunks_content_tsv"]

        vec_type = (
            await conn.execute(
                text(
                    "SELECT format_type(a.atttypid, a.atttypmod) "
                    "FROM pg_attribute a JOIN pg_class c ON a.attrelid = c.oid "
                    "WHERE c.relname = 'document_chunks' AND a.attname = 'embedding'"
                )
            )
        ).scalar_one()
        assert vec_type == "vector(384)"

        # audit_logs and ticket_events immutability remains intact for runtime role
        with pytest.raises(ProgrammingError):
            await conn.execute(text("DELETE FROM audit_logs"))
        await conn.rollback()
        with pytest.raises(ProgrammingError):
            await conn.execute(text("UPDATE ticket_events SET event_type = 'x'"))
        await conn.rollback()


@pytest.mark.asyncio
async def test_document_version_lineage_chunks_permissions_and_policies(
    isolated_knowledge_db: dict[str, object],
) -> None:
    """Verify ORM CRUD, version lineage, Vector(384) similarity, FTS, and constraints."""
    factory: async_sessionmaker[AsyncSession] = isolated_knowledge_db["factory"]  # type: ignore[assignment]

    async with factory() as session:
        user, dept, role = await _seed_user_dept_role(session)
        group_id = uuid7()

        doc_v1 = Document(
            id=uuid7(),
            title="Security Handbook",
            description="v1 handbook",
            file_name="security-v1.pdf",
            storage_path=f"kb/{uuid.uuid4()}.pdf",
            mime_type="application/pdf",
            size_bytes=1024,
            sha256="a" * 64,
            access_level="department",
            department_id=dept.id,
            uploaded_by=user.id,
            status="ready",
            version=1,
            version_group_id=group_id,
            is_latest=False,
            page_count=10,
            chunk_count=1,
            embedding_model="all-MiniLM-L6-v2",
        )
        session.add(doc_v1)
        await session.flush()

        doc_v2 = Document(
            id=uuid7(),
            title="Security Handbook",
            description="v2 handbook",
            file_name="security-v2.pdf",
            storage_path=f"kb/{uuid.uuid4()}.pdf",
            mime_type="application/pdf",
            size_bytes=2048,
            sha256="b" * 64,
            access_level="restricted",
            department_id=None,
            uploaded_by=user.id,
            status="ready",
            version=2,
            version_group_id=group_id,
            previous_version_id=doc_v1.id,
            is_latest=True,
            page_count=12,
            chunk_count=1,
            embedding_model="all-MiniLM-L6-v2",
        )
        session.add(doc_v2)
        await session.flush()

        perm_user = DocumentPermission(
            id=uuid7(),
            document_id=doc_v2.id,
            principal_type="user",
            user_id=user.id,
        )
        perm_role = DocumentPermission(
            id=uuid7(),
            document_id=doc_v2.id,
            principal_type="role",
            role_id=role.id,
        )
        emb = [0.0] * 384
        emb[0] = 1.0
        chunk = DocumentChunk(
            id=uuid7(),
            document_id=doc_v2.id,
            chunk_index=0,
            content="Enterprise password rotation and multi-factor authentication policy.",
            page_number=1,
            token_count=9,
            embedding=emb,
        )
        policy = CompanyPolicy(
            id=uuid7(),
            code="SEC-001",
            title="Password & MFA Policy",
            category="security",
            body="All employees must enable MFA and use 12+ character passwords.",
            document_id=doc_v2.id,
            owner_id=user.id,
            updated_by=user.id,
        )
        session.add_all([perm_user, perm_role, chunk, policy])
        await session.commit()
        user_id = user.id
        role_id = role.id
        doc_v2_id = doc_v2.id
        chunk_id = chunk.id

        # Verify pgvector cosine distance & persisted tsvector FTS
        query_vec = [0.0] * 384
        query_vec[0] = 1.0
        dist_row = (
            await session.execute(
                select(DocumentChunk.id, DocumentChunk.embedding.cosine_distance(query_vec)).where(
                    DocumentChunk.document_id == doc_v2_id
                )
            )
        ).one()
        assert dist_row[0] == chunk_id
        assert dist_row[1] == pytest.approx(0.0, abs=1e-6)

        fts_match = (
            await session.execute(
                text(
                    "SELECT id FROM document_chunks "
                    "WHERE content_tsv @@ plainto_tsquery('english', 'password rotation')"
                )
            )
        ).scalar_one()
        assert fts_match == chunk_id

        # Verify partial unique constraint on is_latest per version_group_id
        dup_latest = Document(
            id=uuid7(),
            title="Security Handbook v3",
            file_name="security-v3.pdf",
            storage_path=f"kb/{uuid.uuid4()}.pdf",
            mime_type="application/pdf",
            size_bytes=512,
            sha256="c" * 64,
            access_level="public",
            uploaded_by=user_id,
            version=3,
            version_group_id=group_id,
            is_latest=True,
        )
        session.add(dup_latest)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

        # Verify DocumentPermission single_principal_match CHECK constraint
        bad_perm = DocumentPermission(
            id=uuid7(),
            document_id=doc_v2_id,
            principal_type="user",
            user_id=user_id,
            role_id=role_id,
        )
        session.add(bad_perm)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()
