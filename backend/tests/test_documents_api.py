"""Isolated PostgreSQL API integration tests for /api/v1/documents."""

from __future__ import annotations

import json
import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models.identity import Department, Role, User, UserDepartment, UserRole, UserSession
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ROLE_MANAGER
from app.security.jwt import create_access_token
from app.security.passwords import hash_initial_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from httpx import ASGITransport, AsyncClient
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


def _make_simple_pdf(text_value: str) -> bytes:
    escaped = text_value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offs = [0]
    for idx, obj in enumerate(objs, start=1):
        offs.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offs[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(buf)


def _auth_header(user_id: uuid.UUID, session_id: uuid.UUID) -> dict[str, str]:
    token = create_access_token(
        user_id=user_id, session_id=session_id, settings=get_settings()
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def docs_api_env(tmp_path: Path) -> AsyncIterator[dict[str, object]]:
    """Create isolated disposable PostgreSQL DB and FastAPI app for documents API tests."""
    base_settings = get_settings()
    base_mig = make_url(base_settings.migration_database_url_value)
    base_rt = make_url(base_settings.database_url_value)
    db_name = f"enterpriseos_test_4_3_doc_{uuid7().hex[-8:]}"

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
    test_settings = Settings(
        knowledge_storage_dir=tmp_path,
        knowledge_max_upload_bytes=4096,
    )

    async with factory() as seed:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        mgr_role = Role(id=uuid7(), name=ROLE_MANAGER, description="Manager")
        emp_role = Role(id=uuid7(), name=ROLE_EMPLOYEE, description="Employee")
        dept_it = Department(id=uuid7(), code="IT", name="IT", is_active=True)

        admin = User(
            id=uuid7(),
            employee_code="EMP-D01",
            email="doc.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Doc Admin",
            is_active=True,
            must_change_password=False,
        )
        emp = User(
            id=uuid7(),
            employee_code="EMP-D02",
            email="doc.emp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Doc Employee",
            is_active=True,
            must_change_password=False,
        )
        mgr = User(
            id=uuid7(),
            employee_code="EMP-D03",
            email="doc.mgr@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Doc Manager",
            is_active=True,
            must_change_password=False,
        )
        temp_emp = User(
            id=uuid7(),
            employee_code="EMP-D04",
            email="doc.temp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Temp User",
            is_active=True,
            must_change_password=True,
        )
        seed.add_all([admin_role, mgr_role, emp_role, dept_it, admin, emp, mgr, temp_emp])
        await seed.flush()

        seed.add_all(
            [
                UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=mgr.id, role_id=mgr_role.id, is_primary=True),
                UserRole(user_id=temp_emp.id, role_id=emp_role.id, is_primary=True),
                UserDepartment(user_id=emp.id, department_id=dept_it.id, is_primary=True),
            ]
        )
        sessions: dict[str, uuid.UUID] = {}
        for key, u in [("admin", admin), ("emp", emp), ("mgr", mgr), ("temp", temp_emp)]:
            sid = uuid7()
            sessions[key] = sid
            seed.add(
                UserSession(
                    id=sid,
                    user_id=u.id,
                    family_id=uuid7(),
                    refresh_token_hash=hash_refresh_token(generate_refresh_token()),
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
        await seed.commit()

    app = create_app(test_settings)

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield {
                "client": client,
                "storage": tmp_path,
                "admin": (admin.id, sessions["admin"]),
                "emp": (emp.id, sessions["emp"]),
                "mgr": (mgr.id, sessions["mgr"]),
                "temp": (temp_emp.id, sessions["temp"]),
                "dept_it": dept_it.id,
            }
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


@pytest.mark.asyncio
async def test_documents_api_auth_upload_versioning_permissions_and_archival(
    docs_api_env: dict[str, object],
) -> None:
    """Verify /api/v1/documents upload, validation, RBAC, versioning, and archival."""
    client: AsyncClient = docs_api_env["client"]  # type: ignore[assignment]
    storage: Path = docs_api_env["storage"]  # type: ignore[assignment]
    admin_hdr = _auth_header(*docs_api_env["admin"])  # type: ignore[misc]
    emp_hdr = _auth_header(*docs_api_env["emp"])  # type: ignore[misc]
    mgr_hdr = _auth_header(*docs_api_env["mgr"])  # type: ignore[misc]
    temp_hdr = _auth_header(*docs_api_env["temp"])  # type: ignore[misc]
    emp_id = docs_api_env["emp"][0]  # type: ignore[index]

    # 1. Fail-closed auth & forced-password-change
    assert (await client.get("/api/v1/documents")).status_code == 401
    assert (await client.get("/api/v1/documents", headers=temp_hdr)).status_code == 403

    # 2. Employee & Manager cannot upload
    for hdr in (emp_hdr, mgr_hdr):
        resp = await client.post(
            "/api/v1/documents",
            headers=hdr,
            files={"file": ("note.txt", b"hello world", "text/plain")},
            data={"title": "Blocked", "access_level": "public"},
        )
        assert resp.status_code == 403

    # 3. Validation failures: invalid permissions_json, oversized file, invalid PDF magic
    bad_perm = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("ok.txt", b"valid text", "text/plain")},
        data={"title": "Bad Perms", "access_level": "restricted", "permissions_json": "not-json"},
    )
    assert bad_perm.status_code == 422

    oversized = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("big.txt", b"x" * 4097, "text/plain")},
        data={"title": "Too Big", "access_level": "public"},
    )
    assert oversized.status_code == 422

    bad_pdf = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("bad.pdf", b"NOT_A_PDF", "application/pdf")},
        data={"title": "Bad PDF", "access_level": "public"},
    )
    assert bad_pdf.status_code == 422
    assert list(storage.rglob("*")) == []  # No leaked files on failed uploads

    # 4. Admin uploads valid PDF (public) & duplicate rejected (409)
    pdf_bytes = _make_simple_pdf("Enterprise security handbook page one.")
    up_pdf = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("handbook.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Security Handbook", "access_level": "public"},
    )
    assert up_pdf.status_code == 201
    pub_doc = up_pdf.json()
    assert pub_doc["status"] == "ready"
    assert pub_doc["version"] == 1

    dup_pdf = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("handbook.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Security Handbook Dup", "access_level": "public"},
    )
    assert dup_pdf.status_code == 409

    # 5. Versioned TXT upload
    up_v2 = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("handbook_v2.txt", b"Security handbook v2 updated.", "text/plain")},
        data={
            "title": "Security Handbook v2",
            "access_level": "public",
            "version_group_id": pub_doc["version_group_id"],
        },
    )
    assert up_v2.status_code == 201
    assert up_v2.json()["version"] == 2
    assert up_v2.json()["previous_version_id"] == pub_doc["id"]

    # 6. Restricted document granted ONLY to emp — Admin without grant gets 404 on detail!
    res_up = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={"file": ("secret.txt", b"Top secret board memo.", "text/plain")},
        data={
            "title": "Board Secret",
            "access_level": "restricted",
            "permissions_json": json.dumps(
                [{"principal_type": "user", "principal_id": str(emp_id)}]
            ),
        },
    )
    assert res_up.status_code == 201
    res_id = res_up.json()["id"]

    assert (await client.get(f"/api/v1/documents/{res_id}", headers=admin_hdr)).status_code == 404
    assert (await client.get(f"/api/v1/documents/{res_id}", headers=mgr_hdr)).status_code == 404
    assert (await client.get(f"/api/v1/documents/{res_id}", headers=emp_hdr)).status_code == 200

    # Admin CAN fetch permission metadata for restricted doc (403 for non-admins)
    assert (
        await client.get(f"/api/v1/documents/{res_id}/permissions", headers=emp_hdr)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/documents/{res_id}/permissions", headers=mgr_hdr)
    ).status_code == 403
    perm_meta = await client.get(f"/api/v1/documents/{res_id}/permissions", headers=admin_hdr)
    assert perm_meta.status_code == 200
    perm_json = perm_meta.json()
    assert perm_json["document_id"] == res_id
    assert perm_json["access_level"] == "restricted"
    assert len(perm_json["permissions"]) == 1
    assert perm_json["permissions"][0]["user_id"] == str(emp_id)
    assert "storage_path" not in perm_json
    assert "sha256" not in perm_json
    assert "chunks" not in perm_json

    # 7. Employee cannot request include_archived=true (403); Admin can
    assert (
        await client.get("/api/v1/documents?include_archived=true", headers=emp_hdr)
    ).status_code == 403

    # 8. Update permissions & archive
    upd_perm = await client.put(
        f"/api/v1/documents/{res_id}/permissions",
        headers=admin_hdr,
        json={
            "access_level": "public",
            "permissions": [],
        },
    )
    assert upd_perm.status_code == 200
    assert (await client.get(f"/api/v1/documents/{res_id}", headers=mgr_hdr)).status_code == 200

    arch = await client.post(f"/api/v1/documents/{res_id}/archive", headers=admin_hdr)
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"
    assert (await client.get(f"/api/v1/documents/{res_id}", headers=emp_hdr)).status_code == 404

    admin_all = await client.get(
        "/api/v1/documents?include_archived=true&limit=10",
        headers=admin_hdr,
    )
    assert admin_all.status_code == 200
    statuses = {item["id"]: item["status"] for item in admin_all.json()["items"]}
    assert statuses[res_id] == "archived"
