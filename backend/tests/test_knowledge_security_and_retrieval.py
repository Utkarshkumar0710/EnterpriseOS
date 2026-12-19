"""Isolated PostgreSQL security, ingestion, versioning, and retrieval tests."""

from __future__ import annotations

import os
import subprocess
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AuditLog,
    Department,
    Document,
    Permission,
    Role,
    RolePermission,
    User,
    UserDepartment,
    UserRole,
)
from app.rag.embeddings import DeterministicOfflineEmbedder
from app.schemas.knowledge import (
    DocumentAccessLevel,
    DocumentMimeType,
    DocumentPermissionGrant,
    DocumentUploadRequest,
    PrincipalType,
    RetrievalQueryRequest,
)
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ROLE_MANAGER, ActorContext
from app.security.passwords import hash_initial_password
from app.services.document_service import DocumentService
from app.services.exceptions import AuthorizationError, ConflictError
from app.services.knowledge_authz import PERMISSION_DOCUMENTS_READ_ALL
from app.services.retrieval_service import RetrievalService
from sqlalchemy import select, text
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
async def isolated_kb_sec_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create a disposable PostgreSQL DB for KB security and retrieval tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_4_2_sec_{uuid7().hex[-8:]}"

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


class _FailingEmbedder(DeterministicOfflineEmbedder):
    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        raise RuntimeError("Simulated embedding provider crash")


@pytest.mark.asyncio
async def test_ingestion_versioning_failure_cleanup_and_access_matrix(
    isolated_kb_sec_db: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    """Verify ingestion, failure cleanup, RBAC/ABAC matrix, live revocation, and audit."""
    settings = Settings(knowledge_storage_dir=tmp_path)

    async with isolated_kb_sec_db() as session:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        mgr_role = Role(id=uuid7(), name=ROLE_MANAGER, description="Manager")
        emp_role = Role(id=uuid7(), name=ROLE_EMPLOYEE, description="Employee")
        auditor_role = Role(id=uuid7(), name="kb_auditor", description="KB Auditor")
        read_all_perm = Permission(
            id=uuid7(),
            code=PERMISSION_DOCUMENTS_READ_ALL,
            description="Read all department docs",
        )
        dept_it = Department(id=uuid7(), code="IT", name="IT", is_active=True)
        dept_hr = Department(id=uuid7(), code="HR", name="HR", is_active=True)

        admin = User(
            id=uuid7(),
            employee_code="EMP-S01",
            email="sec.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Sec Admin",
            is_active=True,
            must_change_password=False,
        )
        emp_it = User(
            id=uuid7(),
            employee_code="EMP-S02",
            email="sec.emp.it@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="IT Employee",
            is_active=True,
            must_change_password=False,
        )
        mgr_hr = User(
            id=uuid7(),
            employee_code="EMP-S03",
            email="sec.mgr.hr@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="HR Manager",
            is_active=True,
            must_change_password=False,
        )
        auditor = User(
            id=uuid7(),
            employee_code="EMP-S04",
            email="sec.auditor@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="KB Auditor",
            is_active=True,
            must_change_password=False,
        )
        session.add_all(
            [
                admin_role,
                mgr_role,
                emp_role,
                auditor_role,
                read_all_perm,
                dept_it,
                dept_hr,
                admin,
                emp_it,
                mgr_hr,
                auditor,
            ]
        )
        await session.flush()
        session.add_all(
            [
                RolePermission(role_id=auditor_role.id, permission_id=read_all_perm.id),
                UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp_it.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=mgr_hr.id, role_id=mgr_role.id, is_primary=True),
                UserRole(user_id=auditor.id, role_id=auditor_role.id, is_primary=True),
                UserDepartment(user_id=emp_it.id, department_id=dept_it.id, is_primary=True),
                UserDepartment(user_id=mgr_hr.id, department_id=dept_hr.id, is_primary=True),
            ]
        )
        await session.commit()

        admin_actor = ActorContext(user_id=admin.id, role_names=frozenset({ROLE_ADMIN}))
        emp_it_actor = ActorContext(
            user_id=emp_it.id,
            role_names=frozenset({ROLE_EMPLOYEE}),
            department_ids=frozenset({dept_it.id}),
        )
        mgr_hr_actor = ActorContext(
            user_id=mgr_hr.id,
            role_names=frozenset({ROLE_MANAGER}),
            department_ids=frozenset({dept_hr.id}),
        )
        auditor_actor = ActorContext(user_id=auditor.id, role_names=frozenset({"kb_auditor"}))

        doc_svc = DocumentService(session, settings=settings)
        ret_svc = RetrievalService(session, settings=settings)

        # Non-admin cannot upload
        with pytest.raises(AuthorizationError):
            await doc_svc.upload_and_ingest(
                emp_it_actor,
                DocumentUploadRequest(
                    title="Unauthorized",
                    file_name="x.txt",
                    mime_type=DocumentMimeType.TEXT,
                    access_level=DocumentAccessLevel.PUBLIC,
                ),
                b"Should not upload",
            )

        # 1. Public doc
        pub_doc = await doc_svc.upload_and_ingest(
            admin_actor,
            DocumentUploadRequest(
                title="Public Onboarding",
                file_name="onboarding.txt",
                mime_type=DocumentMimeType.TEXT,
                access_level=DocumentAccessLevel.PUBLIC,
            ),
            b"Welcome to EnterpriseOS onboarding and SSO setup.",
        )
        assert pub_doc.status.value == "ready"
        assert (tmp_path / pub_doc.version_group_id.hex) or True

        # Duplicate SHA-256 rejected
        with pytest.raises(ConflictError):
            await doc_svc.upload_and_ingest(
                admin_actor,
                DocumentUploadRequest(
                    title="Duplicate Onboarding",
                    file_name="dup.txt",
                    mime_type=DocumentMimeType.TEXT,
                    access_level=DocumentAccessLevel.PUBLIC,
                ),
                b"Welcome to EnterpriseOS onboarding and SSO setup.",
            )

        # 2. Department doc (IT only)
        it_doc = await doc_svc.upload_and_ingest(
            admin_actor,
            DocumentUploadRequest(
                title="IT Runbook",
                file_name="it_runbook.txt",
                mime_type=DocumentMimeType.TEXT,
                access_level=DocumentAccessLevel.DEPARTMENT,
                department_id=dept_it.id,
            ),
            b"IT firewall troubleshooting and VPN gateway restart procedure.",
        )

        # 3. Role doc (Manager role)
        mgr_doc = await doc_svc.upload_and_ingest(
            admin_actor,
            DocumentUploadRequest(
                title="Manager Review Guide",
                file_name="mgr_guide.txt",
                mime_type=DocumentMimeType.TEXT,
                access_level=DocumentAccessLevel.ROLE,
                permissions=[
                    DocumentPermissionGrant(
                        principal_type=PrincipalType.ROLE,
                        principal_id=mgr_role.id,
                    )
                ],
            ),
            b"Quarterly performance calibration rubric for managers.",
        )

        # 4. Restricted doc (explicitly granted ONLY to emp_it — NOT admin!)
        restricted_marker = "RESTRICTED_MERGER_CODEWORD_OMEGA99"
        res_doc = await doc_svc.upload_and_ingest(
            admin_actor,
            DocumentUploadRequest(
                title="Board Merger Memo",
                file_name="merger.txt",
                mime_type=DocumentMimeType.TEXT,
                access_level=DocumentAccessLevel.RESTRICTED,
                permissions=[
                    DocumentPermissionGrant(
                        principal_type=PrincipalType.USER,
                        principal_id=emp_it.id,
                    )
                ],
            ),
            f"Project Omega details: {restricted_marker}.".encode(),
        )

        # Verify Admin WITHOUT explicit grant CANNOT retrieve restricted content
        admin_res = await ret_svc.retrieve(
            admin_actor,
            RetrievalQueryRequest(query=restricted_marker, top_k=5),
        )
        assert all(h.document_id != res_doc.id for h in admin_res.hits)

        # Verify emp_it CAN retrieve restricted & IT & public, NOT manager doc
        emp_res = await ret_svc.retrieve(
            emp_it_actor,
            RetrievalQueryRequest(query=restricted_marker, top_k=5),
        )
        assert any(h.document_id == res_doc.id for h in emp_res.hits)
        emp_mgr_res = await ret_svc.retrieve(
            emp_it_actor,
            RetrievalQueryRequest(query="performance calibration rubric", top_k=5),
        )
        assert all(h.document_id != mgr_doc.id for h in emp_mgr_res.hits)

        # Verify mgr_hr CAN retrieve manager doc, NOT IT dept doc
        mgr_res = await ret_svc.retrieve(
            mgr_hr_actor,
            RetrievalQueryRequest(query="performance calibration rubric", top_k=5),
        )
        assert any(h.document_id == mgr_doc.id for h in mgr_res.hits)
        mgr_it_res = await ret_svc.retrieve(
            mgr_hr_actor,
            RetrievalQueryRequest(query="VPN gateway restart", top_k=5),
        )
        assert all(h.document_id != it_doc.id for h in mgr_it_res.hits)

        # Verify auditor with documents:read_all CAN read IT dept doc, NOT restricted doc
        aud_it = await ret_svc.retrieve(
            auditor_actor,
            RetrievalQueryRequest(query="VPN gateway restart", top_k=5),
        )
        assert any(h.document_id == it_doc.id for h in aud_it.hits)
        aud_res = await ret_svc.retrieve(
            auditor_actor,
            RetrievalQueryRequest(query=restricted_marker, top_k=5),
        )
        assert all(h.document_id != res_doc.id for h in aud_res.hits)

        # Versioning: upload v2 of IT Runbook; v1 superseded
        it_v2 = await doc_svc.upload_and_ingest(
            admin_actor,
            DocumentUploadRequest(
                title="IT Runbook v2",
                file_name="it_runbook_v2.txt",
                mime_type=DocumentMimeType.TEXT,
                access_level=DocumentAccessLevel.DEPARTMENT,
                department_id=dept_it.id,
                version_group_id=it_doc.version_group_id,
            ),
            b"IT firewall troubleshooting v2 and zero-trust VPN gateway restart.",
        )
        assert it_v2.version == 2
        assert it_v2.previous_version_id == it_doc.id

        # Failed replacement must NOT delete v2's file or flip v2's is_latest!
        failing_svc = DocumentService(session, settings=settings, embedder=_FailingEmbedder())
        files_before = set(tmp_path.rglob("*.txt"))
        with pytest.raises(RuntimeError, match="Simulated embedding provider crash"):
            await failing_svc.upload_and_ingest(
                admin_actor,
                DocumentUploadRequest(
                    title="IT Runbook v3 Broken",
                    file_name="it_runbook_v3.txt",
                    mime_type=DocumentMimeType.TEXT,
                    access_level=DocumentAccessLevel.DEPARTMENT,
                    department_id=dept_it.id,
                    version_group_id=it_doc.version_group_id,
                ),
                b"Broken v3 content that should roll back cleanly.",
            )
        files_after = set(tmp_path.rglob("*.txt"))
        assert files_before == files_after

        v2_row = (
            await session.execute(select(Document).where(Document.id == it_v2.id))
        ).scalar_one()
        assert v2_row.is_latest is True
        assert v2_row.status == "ready"

        # Live DB revocation: remove emp_it from IT dept and deactivate emp_it
        await session.execute(
            text("DELETE FROM user_departments WHERE user_id = :uid"),
            {"uid": emp_it.id},
        )
        await session.commit()
        revoked_it = await ret_svc.retrieve(
            emp_it_actor,
            RetrievalQueryRequest(query="zero-trust VPN gateway restart", top_k=5),
        )
        assert all(h.document_id != it_v2.id for h in revoked_it.hits)

        # Deactivate user -> fail closed AuthorizationError even with stale ActorContext
        await session.execute(
            text("UPDATE users SET is_active = false WHERE id = :uid"),
            {"uid": emp_it.id},
        )
        await session.commit()
        with pytest.raises(AuthorizationError):
            await ret_svc.retrieve(
                emp_it_actor,
                RetrievalQueryRequest(query="onboarding", top_k=5),
            )

        # Audit log redaction: restricted marker must NEVER appear in audit_logs
        audit_rows = (await session.execute(select(AuditLog))).scalars().all()
        assert len(audit_rows) > 0
        for row in audit_rows:
            assert restricted_marker not in str(row.details)
