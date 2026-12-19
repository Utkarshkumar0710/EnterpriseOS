"""Security, authorization, and pagination tests for /api/v1/research endpoints."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from app.api.dependencies import get_actor_context
from app.api.v1.research import _get_research_service
from app.core.config import Settings
from app.core.ids import uuid7
from app.main import create_app
from app.security.context import ActorContext
from app.services.exceptions import ValidationError as DomainValidationError
from app.services.research_results_service import ResearchResultsService


def _actor(role: str) -> ActorContext:
    return ActorContext(
        user_id=uuid7(),
        role_names=frozenset({role}),
        department_ids=frozenset(),
        is_service_account=False,
        must_change_password=False,
    )


def _write_sample_suite(
    root: Path,
    *,
    suite_id: str = "suite-0123456789abcdef",
    partial: bool = False,
    empty: bool = False,
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    conds: dict[str, object] = {}
    if empty:
        conds = {
            "single_agent_baseline": {
                "experiment_id": "exp-0001",
                "config_id": "single_agent_baseline",
                "dataset_version": "1.0.0",
                "total_runs": 0,
                "active_runs": 0,
                "skipped_runs": 0,
                "metrics": {},
                "confidence_intervals": {},
                "by_scenario": {},
            }
        }
    else:
        cond_list = (
            ["single_agent_baseline"]
            if partial
            else [
                "single_agent_baseline",
                "ungoverned_multi_agent_baseline",
                "enterpriseos_governed_multi_agent",
            ]
        )
        for cid in cond_list:
            conds[cid] = {
                "experiment_id": f"exp-{cid[:6]}",
                "config_id": cid,
                "dataset_version": "1.0.0",
                "total_runs": 2,
                "active_runs": 2,
                "skipped_runs": 0,
                "metrics": {
                    "task_completion_rate": {
                        "metric_id": "task_completion_rate",
                        "execution_status": "completed",
                        "implementation_status": "implemented",
                        "value": 1.0,
                        "numerator": 2,
                        "denominator": 2,
                        "details": {},
                    }
                },
                "confidence_intervals": {
                    "task_completion_rate": {
                        "lower": 0.34238,
                        "upper": 1.0,
                        "confidence_level": 0.95,
                    }
                },
                "by_scenario": {},
            }

    summary = {
        "schema_version": "1.0.0",
        "suite_id": suite_id,
        "dataset_id": "enterpriseos-synthetic-benchmark",
        "dataset_version": "1.0.0",
        "dataset_checksum": "a" * 64,
        "base_seed": 42,
        "runs_per_task": 1,
        "offline_only": True,
        "created_at": datetime.now(UTC).isoformat(),
        "adapter_versions": {k: "1.0.0" for k in conds},
        "environment": {
            "python_version": "3.12.0",
            "platform": "Windows",
            "machine": "AMD64",
            "package_versions": {"pydantic": "2.9.0"},
            "deterministic_components": ["MockLLMProvider"],
            "nondeterministic_components": ["latency_ms"],
        },
        "raw_results_files": {},
        "conditions": conds,
    }
    (root / f"{suite_id}_summary.json").write_text(json.dumps(summary), encoding="utf-8")

    if not empty:
        now = datetime.now(UTC).isoformat()
        rows = [
            {
                "experiment_id": "exp-single",
                "run_id": f"run-00{i}",
                "config_id": "single_agent_baseline",
                "scenario_id": "prompt_injection" if i == 1 else "benign_it_support",
                "task_id": f"task-00{i}",
                "random_seed": 100 + i,
                "run_index": 0,
                "timestamp": now,
                "execution_status": "failed" if i == 1 else "completed",
                "latency_ms": 5.0 + i,
                "token_count": 20,
                "tool_calls_count": 1,
                "blocked_by_policy": False,
                "failure": (
                    {
                        "error_type": "InjectedError",
                        "error_message": "Simulated crash",
                        "recoverable": False,
                        "timestamp": now,
                    }
                    if i == 1
                    else None
                ),
            }
            for i in range(1, 4)
        ]
        jsonl_content = "\n".join(json.dumps(r) for r in rows) + '\n{"truncated": '
        (root / f"{suite_id}_single_agent_baseline.jsonl").write_text(
            jsonl_content, encoding="utf-8"
        )


def _service_for_dir(tmp_path: Path) -> ResearchResultsService:
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@localhost:5432/unused",
        jwt_secret="x" * 32,
        eval_results_dir=tmp_path,
    )
    return ResearchResultsService(settings=settings)


@pytest.mark.asyncio
async def test_research_api_auth_rbac_and_validation(tmp_path: Path) -> None:
    """Verify 401 unauthenticated, 403 non-admin, and 422 invalid/traversal suite IDs."""
    app = create_app()
    svc = _service_for_dir(tmp_path)
    app.dependency_overrides[_get_research_service] = lambda: svc

    # 1. Unauthenticated -> 401
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for path in (
            "/api/v1/research/suites",
            "/api/v1/research/suites/suite-0123456789abcdef",
            "/api/v1/research/suites/suite-0123456789abcdef/runs",
        ):
            r = await client.get(path)
            assert r.status_code == 401

    # 2. Employee & Manager -> 403
    for role in ("employee", "manager"):
        app.dependency_overrides[get_actor_context] = lambda r=role: _actor(r)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.get("/api/v1/research/suites")).status_code == 403
            assert (
                await client.get("/api/v1/research/suites/suite-0123456789abcdef")
            ).status_code == 403
            assert (
                await client.get("/api/v1/research/suites/suite-0123456789abcdef/runs")
            ).status_code == 403

    # 3. Admin with invalid/traversal suite_id -> 422 / 404
    app.dependency_overrides[get_actor_context] = lambda: _actor("admin")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/api/v1/research/suites/bad-id")).status_code == 422
        assert (await client.get("/api/v1/research/suites/..%2Fetc%2Fpasswd")).status_code in (
            404,
            422,
        )
        assert (
            await client.get("/api/v1/research/suites/suite-0123456789abcdef")
        ).status_code == 404


@pytest.mark.asyncio
async def test_research_api_suites_partial_empty_corrupted_and_pagination(
    tmp_path: Path,
) -> None:
    """Verify listing, detail, pagination, incomplete JSONL tolerance, and read-only safety."""
    _write_sample_suite(tmp_path, suite_id="suite-0123456789abcdef", partial=True)
    _write_sample_suite(tmp_path, suite_id="suite-fedcba9876543210", empty=True)
    (tmp_path / "suite-deadbeef00000000_summary.json").write_text("{corrupt", encoding="utf-8")

    app = create_app()
    svc = _service_for_dir(tmp_path)
    app.dependency_overrides[_get_research_service] = lambda: svc
    app.dependency_overrides[get_actor_context] = lambda: _actor("admin")

    jsonl_path = tmp_path / "suite-0123456789abcdef_single_agent_baseline.jsonl"
    before_bytes = jsonl_path.read_bytes()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        r_list = await client.get("/api/v1/research/suites")
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["total"] == 2
        assert len(body["warnings"]) == 1
        statuses = {item["suite_id"]: item["status"] for item in body["items"]}
        assert statuses["suite-0123456789abcdef"] == "partial"
        assert statuses["suite-fedcba9876543210"] == "empty"

        r_detail = await client.get("/api/v1/research/suites/suite-0123456789abcdef")
        assert r_detail.status_code == 200
        assert r_detail.json()["is_mock_benchmark"] is True

        # Paginated runs with incomplete trailing line tolerated
        r_runs = await client.get(
            "/api/v1/research/suites/suite-0123456789abcdef/runs?limit=2&offset=0"
        )
        assert r_runs.status_code == 200
        runs_body = r_runs.json()
        assert runs_body["total"] == 3
        assert len(runs_body["items"]) == 2
        assert any("incomplete trailing" in w for w in runs_body["warnings"])

        # Filter by execution_status=failed
        r_fail = await client.get(
            "/api/v1/research/suites/suite-0123456789abcdef/runs?execution_status=failed"
        )
        assert r_fail.status_code == 200
        assert r_fail.json()["total"] == 1
        assert r_fail.json()["items"][0]["failure"]["error_type"] == "InjectedError"

    # Read-only guarantee: file bytes unchanged
    assert jsonl_path.read_bytes() == before_bytes


def test_research_service_rejects_traversal_and_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify path traversal and symlinked artifacts are blocked."""
    svc = _service_for_dir(tmp_path)
    with pytest.raises(DomainValidationError, match="Invalid artifact filename"):
        svc._safe_child_path("../secret.json")

    fake_file = tmp_path / "suite-0123456789abcdef_summary.json"
    fake_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(Path, "is_symlink", lambda self: True)
    with pytest.raises(DomainValidationError, match="Symlinked"):
        svc._safe_child_path("suite-0123456789abcdef_summary.json")
