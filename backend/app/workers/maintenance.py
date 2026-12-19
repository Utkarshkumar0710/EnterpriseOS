"""Controlled maintenance & reconciliation runner (Phase 7.3.1).

Coordinates:
- ``ApprovalService.expire_stale_approvals``
- ``ApprovalService.reconcile_stuck_executions`` (gated off when provisioning worker is enabled)
- ``WorkflowService.reconcile_stale_workflows``
- ``WorkflowService.cleanup_expired_checkpoints``

Uses a PostgreSQL advisory lock + in-process asyncio.Lock to prevent overlapping runs.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import signal
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import dispose_engine, get_session_factory
from app.core.logging import configure_logging
from app.core.metrics import metrics
from app.services.approval_service import ApprovalService
from app.services.workflow_service import WorkflowService

logger = logging.getLogger(__name__)

MAINTENANCE_ADVISORY_LOCK_NAME = "enterpriseos_maintenance_runner"


@dataclass(slots=True)
class MaintenanceSummary:
    """Counters returned by a single MaintenanceRunner.run_once() cycle."""

    lock_acquired: bool = False
    expired_approvals: int = 0
    stuck_reconciled: int = 0
    stuck_failed: int = 0
    workflows_reconciled: int = 0
    checkpoints_pruned: int = 0
    errors: dict[str, str] = field(default_factory=dict)


class MaintenanceRunner:
    """Single-instance maintenance scheduler with advisory locking and bounded batches."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        approval_service_factory: Callable[[AsyncSession, Settings], ApprovalService] | None = None,
        workflow_service_factory: Callable[[AsyncSession, Settings], WorkflowService] | None = None,
        lock_ctx_factory: Callable[[], AbstractAsyncContextManager[bool]] | None = None,
        dispose_fn: Callable[[], Awaitable[None]] | None = None,
        poll_interval_seconds: float = 300.0,
        max_cycles: int | None = 1,
    ) -> None:
        self._settings = settings or get_settings()
        self._uses_default_engine = session_factory is None
        self._session_factory = session_factory or get_session_factory()
        self._approval_service_factory = approval_service_factory or (
            lambda session, cfg: ApprovalService(session, settings=cfg)
        )
        self._workflow_service_factory = workflow_service_factory or (
            lambda session, cfg: WorkflowService(session, checkpointer=None, settings=cfg)
        )
        self._lock_ctx_factory = lock_ctx_factory
        self._dispose_fn = dispose_fn or (dispose_engine if self._uses_default_engine else None)
        self._poll_interval_seconds = max(5.0, poll_interval_seconds)
        self._max_cycles = max_cycles
        self._in_process_lock = asyncio.Lock()
        self._shutdown_event = asyncio.Event()

    def request_shutdown(self, reason: str = "signal") -> None:
        """Request graceful stop after any currently executing bounded job."""
        if not self._shutdown_event.is_set():
            logger.info("Maintenance runner shutdown requested", extra={"reason": reason})
            self._shutdown_event.set()

    @asynccontextmanager
    async def _acquire_distributed_lock(self) -> AsyncIterator[bool]:
        if self._lock_ctx_factory is not None:
            async with self._lock_ctx_factory() as acquired:
                yield acquired
            return

        async with self._session_factory() as lock_session:
            row = await lock_session.execute(
                text("SELECT pg_try_advisory_lock(hashtext(:lock_name))"),
                {"lock_name": MAINTENANCE_ADVISORY_LOCK_NAME},
            )
            acquired = bool(row.scalar())
            try:
                yield acquired
            finally:
                if acquired:
                    with contextlib.suppress(Exception):
                        await lock_session.execute(
                            text("SELECT pg_advisory_unlock(hashtext(:lock_name))"),
                            {"lock_name": MAINTENANCE_ADVISORY_LOCK_NAME},
                        )

    async def _run_isolated_job(
        self,
        job_name: str,
        fn: Callable[[AsyncSession], Awaitable[Any]],
        summary: MaintenanceSummary,
    ) -> Any | None:
        if self._shutdown_event.is_set():
            return None
        async with self._session_factory() as session:
            try:
                result = await fn(session)
                metrics.record_maintenance_run(job=job_name, outcome="success")
                return result
            except Exception as exc:
                with contextlib.suppress(Exception):
                    await session.rollback()
                metrics.record_maintenance_run(job=job_name, outcome="error")
                summary.errors[job_name] = type(exc).__name__
                logger.warning(
                    "Maintenance job failed",
                    extra={"job": job_name, "error_type": type(exc).__name__},
                )
                return None

    async def run_once(self) -> MaintenanceSummary:
        """Execute one bounded maintenance cycle if the distributed lock is acquired."""
        summary = MaintenanceSummary()
        if self._in_process_lock.locked():
            metrics.record_maintenance_run(job="cycle", outcome="skipped_locked")
            return summary

        async with self._in_process_lock, self._acquire_distributed_lock() as acquired:
            summary.lock_acquired = acquired
            if not acquired:
                metrics.record_maintenance_run(job="cycle", outcome="skipped_locked")
                logger.info("Maintenance cycle skipped; distributed lock held elsewhere")
                return summary

            expired = await self._run_isolated_job(
                "expire_stale_approvals",
                lambda s: self._approval_service_factory(s, self._settings).expire_stale_approvals(
                    limit=50
                ),
                summary,
            )
            if isinstance(expired, int):
                summary.expired_approvals = expired

            if self._settings.provisioning_worker_enabled:
                metrics.record_maintenance_run(
                    job="reconcile_stuck_executions", outcome="skipped_worker_enabled"
                )
            else:
                stuck = await self._run_isolated_job(
                    "reconcile_stuck_executions",
                    lambda s: self._approval_service_factory(
                        s, self._settings
                    ).reconcile_stuck_executions(stale_after_seconds=60, limit=50),
                    summary,
                )
                if isinstance(stuck, dict):
                    summary.stuck_reconciled = int(stuck.get("reconciled", 0))
                    summary.stuck_failed = int(stuck.get("failed", 0))

            wf_res = await self._run_isolated_job(
                "reconcile_stale_workflows",
                lambda s: self._workflow_service_factory(
                    s, self._settings
                ).reconcile_stale_workflows(limit=50),
                summary,
            )
            if isinstance(wf_res, dict):
                summary.workflows_reconciled = int(wf_res.get("workflows_reconciled", 0))

            cp_res = await self._run_isolated_job(
                "cleanup_expired_checkpoints",
                lambda s: self._workflow_service_factory(
                    s, self._settings
                ).cleanup_expired_checkpoints(batch_size=100),
                summary,
            )
            if isinstance(cp_res, dict):
                summary.checkpoints_pruned = int(cp_res.get("workflows_pruned", 0))

            logger.info(
                "Maintenance cycle completed",
                extra={
                    "expired_approvals": summary.expired_approvals,
                    "stuck_reconciled": summary.stuck_reconciled,
                    "workflows_reconciled": summary.workflows_reconciled,
                    "checkpoints_pruned": summary.checkpoints_pruned,
                    "error_count": len(summary.errors),
                },
            )
            return summary

    def _install_signal_handlers(self) -> list[tuple[int, Any]]:
        loop = asyncio.get_running_loop()
        previous: list[tuple[int, Any]] = []
        for sig_name in ("SIGTERM", "SIGINT"):
            sig = getattr(signal, sig_name, None)
            if sig is None:
                continue
            try:
                loop.add_signal_handler(sig, self.request_shutdown, sig_name)
            except NotImplementedError:
                prev = signal.getsignal(sig)
                previous.append((sig, prev))

                def _sync_handler(_signum: int, _frame: Any, *, name: str = sig_name) -> None:
                    loop.call_soon_threadsafe(self.request_shutdown, name)

                signal.signal(sig, _sync_handler)
        return previous

    async def run(self) -> int:
        """Run maintenance cycles until max_cycles or shutdown signal."""
        previous_handlers = self._install_signal_handlers()
        cycles = 0
        try:
            while not self._shutdown_event.is_set():
                if self._max_cycles is not None and cycles >= self._max_cycles:
                    break
                await self.run_once()
                cycles += 1
                if self._max_cycles is not None and cycles >= self._max_cycles:
                    break
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(),
                        timeout=self._poll_interval_seconds,
                    )
                except TimeoutError:
                    continue
        finally:
            for sig, prev in previous_handlers:
                with contextlib.suppress(Exception):
                    signal.signal(sig, prev)
            if self._dispose_fn is not None:
                await self._dispose_fn()
        return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for ``python -m app.workers.maintenance``."""
    parser = argparse.ArgumentParser(description="EnterpriseOS maintenance runner.")
    parser.add_argument("--once", action="store_true", help="Run one bounded cycle and exit.")
    parser.add_argument("--interval-seconds", type=float, default=300.0)
    args = parser.parse_args(argv)

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    settings = get_settings()
    configure_logging(app_env=settings.app_env)
    runner = MaintenanceRunner(
        settings=settings,
        poll_interval_seconds=args.interval_seconds,
        max_cycles=1 if args.once else None,
    )
    return asyncio.run(runner.run())


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
