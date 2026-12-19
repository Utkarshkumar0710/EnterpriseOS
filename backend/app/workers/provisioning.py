"""Dedicated durable provisioning worker entrypoint (Phase 7.2.1).

Run separately via ``python -m app.workers.provisioning``.
Disabled by default (``provisioning_worker_enabled=False``) and refuses startup unless
explicitly enabled via configuration.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import sys
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import dispose_engine, get_session_factory
from app.core.metrics import metrics
from app.security.opa_client import OPAClient
from app.services.provisioner import OfflineMockAccessProvisioner, Provisioner
from app.services.provisioning_worker_service import ProvisioningWorkerService, WorkerBatchSummary

logger = logging.getLogger(__name__)


class WorkerDisabledError(RuntimeError):
    """Raised when the provisioning worker is started while disabled in Settings."""


class ProvisioningWorkerRunner:
    """Single-process polling runner with non-overlapping batches and graceful drain."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        opa_client: OPAClient | None = None,
        provisioner: Provisioner | None = None,
        worker_id: str | None = None,
        dispose_fn: Callable[[], Awaitable[None]] | None = None,
        max_cycles: int | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._uses_default_engine = session_factory is None
        self._session_factory = session_factory or get_session_factory()
        self._opa_client = opa_client or OPAClient(
            opa_url=self._settings.opa_url,
            timeout_ms=self._settings.opa_timeout_ms,
        )
        self._provisioner: Provisioner = provisioner or OfflineMockAccessProvisioner()
        self._worker_id = worker_id or f"worker-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self._dispose_fn = dispose_fn or (dispose_engine if self._uses_default_engine else None)
        self._max_cycles = max_cycles

        self._shutdown_event = asyncio.Event()
        self._batch_lock = asyncio.Lock()
        self._in_flight_task: asyncio.Task[WorkerBatchSummary] | None = None
        self._cycles_completed = 0

    @property
    def worker_id(self) -> str:
        """Return the unique runtime identifier for this worker process."""
        return self._worker_id

    @property
    def shutdown_requested(self) -> bool:
        """Return True once SIGTERM/SIGINT or programmatic shutdown has been requested."""
        return self._shutdown_event.is_set()

    def request_shutdown(self, reason: str = "signal") -> None:
        """Stop claiming new batches and wake any polling sleep."""
        if not self._shutdown_event.is_set():
            logger.info(
                "Provisioning worker shutdown requested",
                extra={"worker_id": self._worker_id, "reason": reason},
            )
            self._shutdown_event.set()

    async def _verify_startup_db(self) -> None:
        async with self._session_factory() as session:
            await session.execute(text("SELECT 1"))

    async def _execute_one_batch(self) -> WorkerBatchSummary:
        if self._batch_lock.locked():
            raise RuntimeError("Overlapping worker batch execution is not permitted.")
        async with self._batch_lock, self._session_factory() as session:
            service = ProvisioningWorkerService(
                session,
                opa_client=self._opa_client,
                provisioner=self._provisioner,
            )
            return await service.run_once(
                worker_id=self._worker_id,
                batch_size=self._settings.provisioning_worker_batch_size,
            )

    async def _wait_or_shutdown(self, seconds: float) -> bool:
        """Wait up to ``seconds``, returning True immediately if shutdown is requested."""
        if self._shutdown_event.is_set():
            return True
        try:
            await asyncio.wait_for(self._shutdown_event.wait(), timeout=seconds)
            return True
        except TimeoutError:
            return False

    async def _drain_in_flight(self) -> None:
        task = self._in_flight_task
        if task is None or task.done():
            return
        grace = self._settings.provisioning_worker_shutdown_grace_seconds
        logger.info(
            "Draining in-flight provisioning batch",
            extra={"worker_id": self._worker_id, "grace_seconds": grace},
        )
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=grace)
            logger.info(
                "In-flight provisioning batch completed cleanly within grace window",
                extra={"worker_id": self._worker_id},
            )
        except TimeoutError:
            logger.warning(
                "Shutdown grace period expired; cancelling local task and leaving lease to expire",
                extra={"worker_id": self._worker_id, "grace_seconds": grace},
            )
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _cleanup(self) -> None:
        if self._dispose_fn is not None:
            await self._dispose_fn()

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

    @staticmethod
    def _restore_signal_handlers(previous: list[tuple[int, Any]]) -> None:
        for sig, prev in previous:
            with contextlib.suppress(Exception):
                signal.signal(sig, prev)

    async def run(self) -> int:
        """Run the provisioning worker loop until shutdown or max_cycles."""
        if not self._settings.provisioning_worker_enabled:
            logger.warning(
                "Provisioning worker disabled (provisioning_worker_enabled=False); refusing start",
                extra={"worker_id": self._worker_id},
            )
            await self._cleanup()
            raise WorkerDisabledError(
                "Provisioning worker is disabled (provisioning_worker_enabled=False)."
            )

        previous_handlers = self._install_signal_handlers()
        consecutive_errors = 0

        try:
            await self._verify_startup_db()
            logger.info(
                "Provisioning worker started",
                extra={
                    "worker_id": self._worker_id,
                    "batch_size": self._settings.provisioning_worker_batch_size,
                    "poll_interval_seconds": (
                        self._settings.provisioning_worker_poll_interval_seconds
                    ),
                },
            )

            while not self._shutdown_event.is_set():
                if self._max_cycles is not None and self._cycles_completed >= self._max_cycles:
                    break

                self._in_flight_task = asyncio.create_task(self._execute_one_batch())
                try:
                    # Wait for either batch completion or shutdown signal; never start a second
                    # batch while one is running.
                    wait_shutdown = asyncio.create_task(self._shutdown_event.wait())
                    done, _ = await asyncio.wait(
                        {self._in_flight_task, wait_shutdown},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if wait_shutdown not in done:
                        wait_shutdown.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await wait_shutdown

                    if self._shutdown_event.is_set():
                        await self._drain_in_flight()
                        break

                    summary = await self._in_flight_task
                    consecutive_errors = 0
                    self._cycles_completed += 1

                    if summary.claimed == 0:
                        await self._wait_or_shutdown(
                            self._settings.provisioning_worker_poll_interval_seconds
                        )
                except asyncio.CancelledError:
                    await self._drain_in_flight()
                    raise
                except Exception as exc:
                    metrics.record_worker_batch(outcome="error")
                    consecutive_errors += 1
                    self._cycles_completed += 1
                    backoff = min(
                        self._settings.provisioning_worker_error_backoff_seconds
                        * (2 ** min(consecutive_errors - 1, 4)),
                        60.0,
                    )
                    logger.warning(
                        "Worker polling cycle failed; backing off",
                        extra={
                            "worker_id": self._worker_id,
                            "error_type": type(exc).__name__,
                            "consecutive_errors": consecutive_errors,
                            "backoff_seconds": backoff,
                        },
                    )
                    await self._wait_or_shutdown(backoff)
                finally:
                    self._in_flight_task = None
        finally:
            await self._drain_in_flight()
            self._restore_signal_handlers(previous_handlers)
            await self._cleanup()
            logger.info("Provisioning worker stopped", extra={"worker_id": self._worker_id})

        return 0


def main() -> int:
    """CLI entrypoint for ``python -m app.workers.provisioning``."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    runner = ProvisioningWorkerRunner()
    try:
        return asyncio.run(runner.run())
    except WorkerDisabledError:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
