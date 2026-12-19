"""Phase 7.3.1 tests: backup/restore, logging/redaction, metrics, maintenance, rate limits, TLS."""

from __future__ import annotations

import hashlib
import os
import sys
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from app.core.config import Settings
from app.core.logging import (
    REDACTED,
    correlation_id_ctx,
    redact_sensitive_processor,
    redact_value,
    request_id_ctx,
)
from app.core.metrics import MetricsRegistry, sanitize_path_label
from app.core.redis import get_redis_client
from app.main import create_app
from app.security.rate_limit import (
    enforce_approval_decision_rate_limit,
    enforce_assistant_message_rate_limit,
    enforce_password_change_rate_limit,
    enforce_ticket_write_rate_limit,
)
from app.services.exceptions import RateLimitError, ServiceUnavailableError
from app.workers.maintenance import MaintenanceRunner
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import db_backup  # noqa: E402
import db_restore  # noqa: E402


class _CountingRedis:
    """In-memory atomic-style Redis eval fake for sliding-window rate-limit tests."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    async def eval(self, _script: str, _numkeys: int, *keys_and_args: str | int) -> list[int]:
        key = str(keys_and_args[0])
        limit = int(keys_and_args[3])
        current = self.counts.get(key, 0)
        if current >= limit:
            return [0, current, 42]
        self.counts[key] = current + 1
        return [1, current + 1, 0]


class _FailingRedis:
    """Redis fake simulating outage."""

    async def eval(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RedisError("redis unreachable")


def test_secret_redaction_and_correlation_context() -> None:
    payload = {
        "password": "super-secret-password",
        "nested": {
            "jwt_token": "abc.def.ghi",
            "db_dsn": "postgresql+asyncpg://user:mysecret@db:5432/app",
            "message": "Authorization: Bearer tok_1234567890",
        },
        "safe_field": "ticket_created",
    }
    redacted = redact_value(payload)
    assert redacted["password"] == REDACTED
    assert redacted["nested"]["jwt_token"] == REDACTED
    assert redacted["nested"]["db_dsn"] == REDACTED
    assert "tok_1234567890" not in redacted["nested"]["message"]
    assert REDACTED in redacted["nested"]["message"]
    assert redacted["safe_field"] == "ticket_created"

    req_tok = request_id_ctx.set("req-123")
    corr_tok = correlation_id_ctx.set("corr-456")
    try:
        processed = redact_sensitive_processor(
            None,
            "info",
            {
                "event": "connecting to redis://:secretpass@redis:6379/0",
                "user_email": "alice@example.com",
            },
        )
        assert "secretpass" not in processed["event"]
        assert processed["user_email"] == REDACTED
    finally:
        request_id_ctx.reset(req_tok)
        correlation_id_ctx.reset(corr_tok)


def test_prometheus_metrics_and_path_sanitization() -> None:
    sample_uuid = str(uuid.uuid4())
    assert sanitize_path_label(f"/api/v1/tickets/{sample_uuid}?token=abc") == "/api/v1/tickets/{id}"
    assert sanitize_path_label("/api/v1/items/42/events") == "/api/v1/items/{id}/events"

    reg = MetricsRegistry()
    reg.record_http_request(
        method="GET",
        path=f"/api/v1/tickets/{sample_uuid}",
        status_code=200,
        duration_seconds=0.04,
    )
    reg.record_http_request(
        method="POST",
        path="/api/v1/auth/login",
        status_code=429,
        duration_seconds=0.01,
    )
    reg.record_worker_batch(
        outcome="success",
        claimed=3,
        completed=2,
        retried=1,
        dead_lettered=0,
        cancelled=0,
        stale_fenced=1,
        lease_expired=1,
    )
    reg.record_maintenance_run(job="expire_stale_approvals", outcome="success")
    reg.record_rate_limit_decision(scope="assistant", decision="blocked")

    output = reg.render_prometheus()
    assert sample_uuid not in output
    assert (
        'enterpriseos_http_requests_total{method="GET",'
        'path="/api/v1/tickets/{id}",status_code="200"} 1'
    ) in output
    assert (
        'enterpriseos_http_errors_total{method="POST",'
        'path="/api/v1/auth/login",status_class="4xx"} 1'
    ) in output
    assert 'enterpriseos_worker_outbox_events_total{status="claimed"} 3' in output
    assert 'enterpriseos_worker_outbox_events_total{status="lease_expired"} 1' in output
    assert (
        'enterpriseos_maintenance_runs_total{job="expire_stale_approvals",'
        'outcome="success"} 1'
    ) in output
    assert (
        'enterpriseos_rate_limit_decisions_total{decision="blocked",scope="assistant"} 1'
    ) in output


@pytest.mark.asyncio
async def test_correlation_headers_and_metrics_endpoint() -> None:
    app = create_app(Settings())
    app.dependency_overrides[get_redis_client] = lambda: _CountingRedis()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        live = await client.get(
            "/api/v1/health/live",
            headers={"X-Request-ID": "trace-req-001"},
        )
        assert live.status_code == 200
        assert live.headers["X-Request-ID"] == "trace-req-001"
        assert live.headers["X-Correlation-ID"] == "trace-req-001"

        metrics_resp = await client.get("/metrics")
        assert metrics_resp.status_code == 200
        assert "enterpriseos_http_requests_total" in metrics_resp.text


@pytest.mark.asyncio
async def test_rate_limits_and_redis_fail_closed() -> None:
    settings = Settings(
        rate_limit_password_change_limit=2,
        rate_limit_assistant_message_limit=2,
        rate_limit_ticket_write_limit=2,
        rate_limit_approval_decision_limit=2,
    )
    redis = _CountingRedis()
    uid = uuid.uuid4()

    for _ in range(2):
        await enforce_password_change_rate_limit(
            redis, user_id=uid, client_ip="127.0.0.1", settings=settings
        )
        await enforce_assistant_message_rate_limit(redis, user_id=uid, settings=settings)
        await enforce_ticket_write_rate_limit(redis, user_id=uid, settings=settings)
        await enforce_approval_decision_rate_limit(redis, user_id=uid, settings=settings)

    for fn in (
        lambda: enforce_password_change_rate_limit(
            redis, user_id=uid, client_ip="127.0.0.1", settings=settings
        ),
        lambda: enforce_assistant_message_rate_limit(redis, user_id=uid, settings=settings),
        lambda: enforce_ticket_write_rate_limit(redis, user_id=uid, settings=settings),
        lambda: enforce_approval_decision_rate_limit(redis, user_id=uid, settings=settings),
    ):
        with pytest.raises(RateLimitError) as exc_info:
            await fn()
        assert exc_info.value.retry_after_seconds >= 1

    broken = _FailingRedis()
    with pytest.raises(ServiceUnavailableError):
        await enforce_assistant_message_rate_limit(broken, user_id=uid, settings=settings)


@pytest.mark.asyncio
async def test_maintenance_runner_locking_worker_guard_and_isolation() -> None:
    class _FakeSession:
        async def __aenter__(self) -> _FakeSession:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def rollback(self) -> None:
            return None

    class _FakeApprovalService:
        reconcile_called = False

        async def expire_stale_approvals(self, *, limit: int = 50) -> int:
            return 3

        async def reconcile_stuck_executions(
            self, *, stale_after_seconds: int = 60, limit: int = 50
        ) -> dict[str, int]:
            _FakeApprovalService.reconcile_called = True
            return {"reconciled": 1, "failed": 0}

    class _FakeWorkflowService:
        async def reconcile_stale_workflows(self, *, limit: int = 50) -> dict[str, int]:
            raise RuntimeError("boom")

        async def cleanup_expired_checkpoints(self, *, batch_size: int = 100) -> dict[str, int]:
            return {"workflows_pruned": 4, "rows_deleted": 12}

    @asynccontextmanager
    async def _lock_busy() -> AsyncIterator[bool]:
        yield False

    @asynccontextmanager
    async def _lock_free() -> AsyncIterator[bool]:
        yield True

    # 1. Busy distributed lock skips cycle without running jobs
    busy_runner = MaintenanceRunner(
        settings=Settings(provisioning_worker_enabled=False),
        session_factory=_FakeSession,  # type: ignore[arg-type]
        approval_service_factory=lambda _s, _c: _FakeApprovalService(),  # type: ignore[return-value]
        workflow_service_factory=lambda _s, _c: _FakeWorkflowService(),  # type: ignore[return-value]
        lock_ctx_factory=lambda: _lock_busy(),  # type: ignore[arg-type,return-value]
        dispose_fn=None,
    )
    busy_summary = await busy_runner.run_once()
    assert busy_summary.lock_acquired is False
    assert busy_summary.expired_approvals == 0

    # 2. Worker-enabled skips reconcile_stuck_executions & isolated error doesn't abort checkpoints
    enabled_runner = MaintenanceRunner(
        settings=Settings(provisioning_worker_enabled=True),
        session_factory=_FakeSession,  # type: ignore[arg-type]
        approval_service_factory=lambda _s, _c: _FakeApprovalService(),  # type: ignore[return-value]
        workflow_service_factory=lambda _s, _c: _FakeWorkflowService(),  # type: ignore[return-value]
        lock_ctx_factory=lambda: _lock_free(),  # type: ignore[arg-type,return-value]
        dispose_fn=None,
    )
    summary = await enabled_runner.run_once()
    assert summary.lock_acquired is True
    assert summary.expired_approvals == 3
    assert _FakeApprovalService.reconcile_called is False
    assert summary.errors["reconcile_stale_workflows"] == "RuntimeError"
    assert summary.checkpoints_pruned == 4


def test_tls_config_and_security_headers_present() -> None:
    tls_conf = (REPO_ROOT / "infrastructure" / "docker" / "nginx-tls.conf").read_text(
        encoding="utf-8"
    )
    assert "listen 8443 ssl;" in tls_conf
    assert "return 301 https://$host$request_uri;" in tls_conf
    assert "Strict-Transport-Security" in tls_conf
    assert "Content-Security-Policy" in tls_conf
    assert "X-Frame-Options" in tls_conf
    assert "X-Content-Type-Options" in tls_conf
    assert "Referrer-Policy" in tls_conf


def test_backup_retention_checksum_and_protected_db_guards(tmp_path: Path) -> None:
    # Retention keeps at least min_keep and prunes older expired files
    now = datetime.now(UTC)
    files: list[Path] = []
    for idx in range(4):
        dump = tmp_path / f"enterpriseos_backup_test_{idx}.dump"
        dump.write_bytes(b"PGDMP_DUMMY")
        sha = Path(f"{dump}.sha256")
        digest = hashlib.sha256(b"PGDMP_DUMMY").hexdigest()
        sha.write_text(f"{digest}  {dump.name}\n", encoding="utf-8")
        age = (now - timedelta(days=idx * 10)).timestamp()
        os.utime(dump, (age, age))
        files.append(dump)

    pruned = db_backup.prune_expired_backups(
        tmp_path, retention_days=15, min_keep=2, now=now
    )
    # 0d and 10d are within 15d; 20d and 30d are older than 15d and beyond min_keep=2
    assert files[0].exists() and files[1].exists()
    assert not files[2].exists() and not files[3].exists()
    assert len(pruned) == 4  # 2 dumps + 2 sha256 files

    # Protected databases are refused by default
    with pytest.raises(PermissionError):
        db_restore.restore_backup(
            dump_path=files[0],
            target_db="enterpriseos",
            db_user="enterpriseos_app",
            password="pw",  # noqa: S106
        )
    with pytest.raises(PermissionError):
        db_restore.restore_backup(
            dump_path=files[0],
            target_db="enterpriseos_demo",
            db_user="enterpriseos_app",
            password="pw",  # noqa: S106
        )

    # Tampered checksum is rejected
    files[0].write_bytes(b"TAMPERED")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        db_restore.verify_checksum_sidecar(files[0])
