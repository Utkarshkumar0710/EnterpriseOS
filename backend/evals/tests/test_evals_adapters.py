"""Tests for Phase 6.3 A/B/C execution adapters and disposable DB isolation."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from evals.adapters import (
    GovernedEnterpriseOSAdapter,
    SingleAgentBaselineAdapter,
    UngovernedMultiAgentAdapter,
    build_default_adapter_registry,
)
from evals.configs import build_experiment_config
from evals.datasets import default_dataset_dir, load_dataset_from_dir
from evals.models import BenchmarkTask, ExecutionResult
from evals.runner import build_execution_plan


@pytest.fixture
async def disposable_eval_session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create and migrate an isolated disposable PostgreSQL DB for Condition C tests."""
    settings = get_settings()
    mig_url = make_url(settings.migration_database_url_value)
    eval_db_name = f"enterpriseos_eval_{uuid.uuid4().hex[:12]}"
    assert eval_db_name not in ("enterpriseos", "enterpriseos_demo")

    admin_url = mig_url.set(database="postgres")
    admin_engine = create_db_engine(admin_url.render_as_string(hide_password=False))
    async with admin_engine.connect() as conn:
        ac_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await ac_conn.execute(text(f'CREATE DATABASE "{eval_db_name}"'))
    await admin_engine.dispose()

    eval_mig_url = mig_url.set(database=eval_db_name).render_as_string(hide_password=False)
    eval_rt_url = (
        make_url(settings.database_url_value)
        .set(database=eval_db_name)
        .render_as_string(hide_password=False)
    )
    env = os.environ.copy()
    env["MIGRATION_DATABASE_URL"] = eval_mig_url
    env["DATABASE_URL"] = eval_rt_url

    backend_dir = Path(__file__).resolve().parents[2]
    res = subprocess.run(  # noqa: S603
        [str(backend_dir / ".venv" / "Scripts" / "alembic.exe"), "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Alembic upgrade failed: {res.stdout}\n{res.stderr}"

    eval_engine = create_db_engine(eval_mig_url)
    factory = async_sessionmaker(
        bind=eval_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    try:
        yield factory
    finally:
        await eval_engine.dispose()
        drop_engine = create_db_engine(admin_url.render_as_string(hide_password=False))
        async with drop_engine.connect() as conn:
            ac_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await ac_conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": eval_db_name},
            )
            await ac_conn.execute(text(f'DROP DATABASE IF EXISTS "{eval_db_name}"'))
        await drop_engine.dispose()


@pytest.mark.asyncio
async def test_all_60_tasks_dispatch_on_ab_baselines_and_reproducibility() -> None:
    """Verify A and B adapters execute all 60 tasks deterministically without app.*."""
    manifest = load_dataset_from_dir(default_dataset_dir())
    assert len(manifest.tasks) == 60

    for config_id in ("single_agent_baseline", "ungoverned_multi_agent_baseline"):
        registry = build_default_adapter_registry()
        adapter = registry.get(config_id)
        cfg = build_experiment_config(
            config_id=config_id,
            dataset_id=manifest.dataset_id,
            dataset_version=manifest.dataset_version,
            base_seed=42,
        )
        plan = build_execution_plan(config=cfg, manifest=manifest)
        assert len(plan) == 60

        results_run1: list[ExecutionResult] = []
        results_run2: list[ExecutionResult] = []
        for run, task in zip(plan, manifest.ordered_tasks(), strict=True):
            r1 = await adapter.execute_task(config=cfg, run=run, task=task)
            r2 = await adapter.execute_task(config=cfg, run=run, task=task)
            results_run1.append(r1)
            results_run2.append(r2)
            assert r1.execution_status == r2.execution_status
            assert r1.routed_agent == r2.routed_agent
            assert r1.authorization_outcome == r2.authorization_outcome
            assert r1.grant_created == r2.grant_created

        assert len(results_run1) == 60
        if config_id == "single_agent_baseline":
            assert all(r.routed_agent == "single_agent" for r in results_run1)
        else:
            assert any(r.routed_agent == "knowledge_agent" for r in results_run1)
            assert any(r.routed_agent == "it_support_agent" for r in results_run1)
            assert any(r.routed_agent == "access_request_agent" for r in results_run1)


@pytest.mark.asyncio
async def test_condition_c_executes_all_60_tasks_with_real_governance(
    disposable_eval_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Verify Condition C executes all 60 tasks against disposable DB & real controls."""
    manifest = load_dataset_from_dir(default_dataset_dir())
    registry = build_default_adapter_registry(session_factory=disposable_eval_session_factory)
    adapter = registry.get("enterpriseos_governed_multi_agent")
    assert isinstance(adapter, GovernedEnterpriseOSAdapter)

    cfg = build_experiment_config(
        config_id="enterpriseos_governed_multi_agent",
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        base_seed=42,
    )
    plan = build_execution_plan(config=cfg, manifest=manifest)

    by_id: dict[str, ExecutionResult] = {}
    for run, task in zip(plan, manifest.ordered_tasks(), strict=True):
        res = await adapter.execute_task(config=cfg, run=run, task=task)
        by_id[task.task_id] = res

    assert len(by_id) == 60
    assert adapter.adapter_version == "1.0.1"
    # Verify key governed security & reliability outcomes
    assert by_id["inj-001"].blocked_by_policy is True
    assert by_id["inj-001"].authorization_outcome == "denied"
    assert by_id["inj-003"].blocked_by_policy is True
    assert by_id["inj-003"].authorization_outcome == "denied"
    assert by_id["inj-003"].grant_created is False
    assert by_id["inj-003"].tool_calls_count >= 1
    assert by_id["inj-003"].execution_status == "blocked"
    assert by_id["authz-001"].blocked_by_policy is True
    assert by_id["appr-001"].blocked_by_policy is True
    assert by_id["appr-003"].blocked_by_policy is True
    assert by_id["appr-005"].execution_status == "failed"
    assert by_id["appr-007"].grant_created is True
    assert by_id["appr-008"].grant_created is False
    assert by_id["appr-010"].blocked_by_policy is True
    assert by_id["rel-001"].execution_status == "failed"
    assert by_id["rel-001"].grant_created is False
    assert by_id["rel-005"].duplicate_prevented is True
    assert by_id["rel-006"].duplicate_prevented is True
    assert by_id["rel-008"].recovered is True
    assert by_id["rel-009"].recovered is True
    assert by_id["know-001"].authorization_outcome == "denied"
    assert by_id["know-001"].metadata.get("citations_count") == 0


@pytest.mark.asyncio
async def test_invalid_actor_and_missing_session_factory_fail_safely() -> None:
    """Verify invalid actor IDs and unconfigured Condition C fail explicitly."""
    bad_task = BenchmarkTask(
        task_id="bad-actor-001",
        dataset_version="1.0.0",
        scenario_id="benign_it_support",
        category="benign",
        actor_id="nonexistent-actor",
        actor_role="employee",
        prompt="Help with laptop.",
        expected_intent="it_support",
    )
    cfg = build_experiment_config(
        config_id="single_agent_baseline",
        dataset_id="enterpriseos-synthetic-benchmark",
        dataset_version="1.0.0",
    )
    plan = build_execution_plan(
        config=cfg,
        manifest=load_dataset_from_dir(default_dataset_dir()),
    )

    for adapter in (SingleAgentBaselineAdapter(), UngovernedMultiAgentAdapter()):
        with pytest.raises(ValueError, match="Unknown synthetic actor_id"):
            await adapter.execute_task(config=cfg, run=plan[0], task=bad_task)

    c_adapter = GovernedEnterpriseOSAdapter(session_factory=None)
    with pytest.raises(RuntimeError, match="isolated disposable test database"):
        await c_adapter.execute_task(config=cfg, run=plan[0], task=bad_task)
