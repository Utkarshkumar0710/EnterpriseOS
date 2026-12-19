"""Isolated PostgreSQL tests for Document, Chunk, and Policy repositories."""

from __future__ import annotations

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
from app.repositories.knowledge_repository import (
    DocumentRepository,
    KnowledgeChunkRepository,
    KnowledgePrincipalScope,
    PolicyRepository,
)
from app.security.passwords import hash_initial_password
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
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
async def isolated_repo_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create a disposable DB migrated to head and drop it afterward."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_4_2_repo_{uuid7().hex[-8:]}"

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


def _unit_vec(index: int, value: float = 1.0) -> list[float]:
    vec = [0.0] * 384
    vec[index] = value
    return vec


@pytest.mark.asyncio
async def test_document_chunk_and_policy_repositories(
    isolated_repo_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify DocumentRepository, KnowledgeChunkRepository SQL filtering, and PolicyRepository."""
    async with isolated_repo_db() as session:
        dept = Department(id=uuid7(), code="ENG", name="Engineering", is_active=True)
        role = Role(id=uuid7(), name="employee", description="Employee")
        user = User(
            id=uuid7(),
            employee_code="EMP-R01",
            email="repo.user@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Repo User",
            is_active=True,
            must_change_password=False,
        )
        other_user = User(
            id=uuid7(),
            employee_code="EMP-R02",
            email="other.user@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Other User",
            is_active=True,
            must_change_password=False,
        )
        session.add_all([dept, role, user, other_user])
        await session.flush()

        doc_repo = DocumentRepository(session)
        chunk_repo = KnowledgeChunkRepository(session)
        policy_repo = PolicyRepository(session)

        # Public ready document (lower similarity to [1, 0, ...])
        pub_doc = Document(
            id=uuid7(),
            title="Public FAQ",
            file_name="faq.txt",
            storage_path=f"pub/{uuid.uuid4()}.txt",
            mime_type="text/plain",
            size_bytes=120,
            sha256="1" * 64,
            access_level="public",
            uploaded_by=user.id,
            status="ready",
            version=1,
            version_group_id=uuid7(),
            is_latest=True,
        )
        # Restricted ready document (perfect match [1, 0, ...] granted ONLY to other_user)
        res_doc = Document(
            id=uuid7(),
            title="Executive Compensation",
            file_name="exec.txt",
            storage_path=f"res/{uuid.uuid4()}.txt",
            mime_type="text/plain",
            size_bytes=120,
            sha256="2" * 64,
            access_level="restricted",
            uploaded_by=other_user.id,
            status="ready",
            version=1,
            version_group_id=uuid7(),
            is_latest=True,
        )
        # Pending public document (must be excluded)
        pending_doc = Document(
            id=uuid7(),
            title="Draft Guide",
            file_name="draft.txt",
            storage_path=f"pen/{uuid.uuid4()}.txt",
            mime_type="text/plain",
            size_bytes=120,
            sha256="3" * 64,
            access_level="public",
            uploaded_by=user.id,
            status="pending",
            version=1,
            version_group_id=uuid7(),
            is_latest=True,
        )
        for doc in (pub_doc, res_doc, pending_doc):
            await doc_repo.create_document(doc)

        await doc_repo.replace_permissions(
            res_doc.id,
            [
                DocumentPermission(
                    id=uuid7(),
                    document_id=res_doc.id,
                    principal_type="user",
                    user_id=other_user.id,
                )
            ],
        )

        pub_vec = [0.6, 0.8] + [0.0] * 382
        await chunk_repo.bulk_create(
            [
                DocumentChunk(
                    id=uuid7(),
                    document_id=pub_doc.id,
                    chunk_index=0,
                    content="Public onboarding guide",
                    page_number=1,
                    token_count=3,
                    embedding=pub_vec,
                ),
                DocumentChunk(
                    id=uuid7(),
                    document_id=res_doc.id,
                    chunk_index=0,
                    content="Confidential executive bonus pool",
                    page_number=1,
                    token_count=4,
                    embedding=_unit_vec(0),
                ),
                DocumentChunk(
                    id=uuid7(),
                    document_id=pending_doc.id,
                    chunk_index=0,
                    content="Pending unverified chunk",
                    page_number=1,
                    token_count=3,
                    embedding=_unit_vec(0),
                ),
            ]
        )

        policy = CompanyPolicy(
            id=uuid7(),
            code="IT-001",
            title="Acceptable Use",
            category="it",
            body="Use company devices responsibly.",
            document_id=pub_doc.id,
            owner_id=user.id,
            updated_by=user.id,
        )
        await policy_repo.create_policy(policy)
        await session.commit()

        # SQL-before-vector test with top_k=1:
        # res_doc has similarity 1.0, pub_doc has 0.6; user must ONLY receive pub_doc!
        user_scope = KnowledgePrincipalScope(user_id=user.id, role_ids=frozenset({role.id}))
        hits = await chunk_repo.search_authorized_chunks(
            query_embedding=_unit_vec(0),
            scope=user_scope,
            query_text="onboarding guide",
            top_k=1,
        )
        assert len(hits) == 1
        assert hits[0][1].id == pub_doc.id
        # Vector similarity score is preserved separately from RRF score
        assert hits[0][2] == pytest.approx(0.6, abs=1e-5)
        assert hits[0][3] > 0.0

        # Empty and punctuation-only query_text falls back safely to vector-only ranking
        for empty_q in ("", "   ", "?!..."):
            empty_hits = await chunk_repo.search_authorized_chunks(
                query_embedding=_unit_vec(0),
                scope=user_scope,
                query_text=empty_q,
                top_k=5,
            )
            assert len(empty_hits) == 1
            assert empty_hits[0][1].id == pub_doc.id

        # Hybrid FTS boost + deduplication: add a 2nd public doc with lower vector score
        # that matches FTS exactly, and verify it is boosted and never duplicated
        pub_doc_2 = Document(
            id=uuid7(),
            title="Public VPN Manual",
            file_name="vpn.txt",
            storage_path=f"pub/{uuid.uuid4()}.txt",
            mime_type="text/plain",
            size_bytes=120,
            sha256="4" * 64,
            access_level="public",
            uploaded_by=user.id,
            status="ready",
            version=1,
            version_group_id=uuid7(),
            is_latest=True,
        )
        await doc_repo.create_document(pub_doc_2)
        await chunk_repo.bulk_create(
            [
                DocumentChunk(
                    id=uuid7(),
                    document_id=pub_doc_2.id,
                    chunk_index=0,
                    content="WireGuard VPN troubleshooting and certificate renewal.",
                    page_number=1,
                    token_count=6,
                    embedding=_unit_vec(5, 1.0),  # 0.0 cosine similarity to _unit_vec(0)
                )
            ]
        )
        await session.commit()

        hybrid_hits = await chunk_repo.search_authorized_chunks(
            query_embedding=_unit_vec(0),
            scope=user_scope,
            query_text="WireGuard certificate",
            top_k=5,
        )
        hit_doc_ids = [h[1].id for h in hybrid_hits]
        assert len(hit_doc_ids) == len(set(hit_doc_ids))  # deduplicated
        assert pub_doc_2.id in hit_doc_ids
        # Restricted doc containing "bonus" must NEVER appear via FTS either
        res_fts_hits = await chunk_repo.search_authorized_chunks(
            query_embedding=_unit_vec(0),
            scope=user_scope,
            query_text="executive bonus pool",
            top_k=5,
        )
        assert all(h[1].id != res_doc.id for h in res_fts_hits)

        # Authorized docs list excludes res_doc and pending_doc
        docs, total = await doc_repo.list_authorized_documents(user_scope)
        assert total == 2
        assert {d.id for d in docs} == {pub_doc.id, pub_doc_2.id}

        # Policy lookup
        fetched_policy = await policy_repo.get_by_code("IT-001")
        assert fetched_policy is not None
        assert fetched_policy.id == policy.id
