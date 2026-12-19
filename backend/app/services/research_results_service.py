"""Read-only service loading persisted Phase 6.5 benchmark artifacts safely."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from app.core.config import Settings, get_settings
from app.schemas.research import (
    ResearchConditionAggregation,
    ResearchConditionId,
    ResearchEnvironmentSummary,
    ResearchRunListResponse,
    ResearchRunResult,
    ResearchSuiteDetailResponse,
    ResearchSuiteListResponse,
    ResearchSuiteSummaryItem,
    SuiteStatus,
)
from app.services.exceptions import AuthorizationError, NotFoundError, ValidationError

_SUITE_ID_RE = re.compile(r"^suite-[a-f0-9]{16}$")
_VALID_CONDITIONS: tuple[ResearchConditionId, ...] = (
    "single_agent_baseline",
    "ungoverned_multi_agent_baseline",
    "enterpriseos_governed_multi_agent",
)


class ResearchResultsService:
    """Strictly read-only service reading benchmark artifacts from eval_results_dir."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _results_root(self) -> Path:
        return self._settings.eval_results_dir.resolve()

    @staticmethod
    def _ensure_admin(is_admin: bool) -> None:
        if not is_admin:
            raise AuthorizationError("Administrator role is required to view research results.")

    @staticmethod
    def _validate_suite_id(suite_id: str) -> str:
        if not _SUITE_ID_RE.match(suite_id):
            raise ValidationError("Invalid suite_id format; expected 'suite-<16 hex chars>'.")
        return suite_id

    def _safe_child_path(self, filename: str) -> Path:
        root = self._results_root()
        if "/" in filename or "\\" in filename or ".." in filename:
            raise ValidationError("Invalid artifact filename.")
        candidate = root / filename
        if candidate.is_symlink():
            raise ValidationError("Symlinked benchmark artifacts are not permitted.")
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root):
            raise ValidationError("Artifact path escapes configured eval_results_dir.")
        return resolved

    @staticmethod
    def _derive_suite_status(
        conditions: dict[ResearchConditionId, ResearchConditionAggregation],
        warnings: list[str],
    ) -> SuiteStatus:
        if warnings and not conditions:
            return "corrupted"
        if not conditions or all(c.total_runs == 0 for c in conditions.values()):
            return "empty"
        if len(conditions) < len(_VALID_CONDITIONS) or any(
            c.skipped_runs > 0 for c in conditions.values()
        ):
            return "partial"
        return "complete"

    def _parse_summary_file(self, path: Path) -> tuple[dict[str, Any] | None, str | None]:
        if path.is_symlink():
            return None, f"Ignored symlinked summary file '{path.name}'."
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return None, f"Corrupted summary file '{path.name}': {type(exc).__name__}"
        if not isinstance(raw, dict) or not _SUITE_ID_RE.match(str(raw.get("suite_id", ""))):
            return None, f"Malformed summary payload in '{path.name}'."
        return raw, None

    def _parse_conditions(
        self, raw_conditions: Any, warnings: list[str]
    ) -> dict[ResearchConditionId, ResearchConditionAggregation]:
        parsed: dict[ResearchConditionId, ResearchConditionAggregation] = {}
        if not isinstance(raw_conditions, dict):
            warnings.append("Missing or invalid 'conditions' mapping in suite summary.")
            return parsed
        for cond_id in _VALID_CONDITIONS:
            if cond_id in raw_conditions:
                try:
                    parsed[cond_id] = ResearchConditionAggregation.model_validate(
                        raw_conditions[cond_id]
                    )
                except PydanticValidationError:
                    warnings.append(f"Condition '{cond_id}' aggregation failed validation.")
        return parsed

    def list_suites(self, *, is_admin: bool) -> ResearchSuiteListResponse:
        """List all persisted benchmark suites from eval_results_dir."""
        self._ensure_admin(is_admin)
        root = self._results_root()
        if not root.exists() or not root.is_dir():
            return ResearchSuiteListResponse(items=[], total=0, warnings=[])

        items: list[ResearchSuiteSummaryItem] = []
        top_warnings: list[str] = []

        for summary_path in sorted(root.glob("*_summary.json")):
            if not summary_path.resolve().is_relative_to(root):
                continue
            raw, err = self._parse_summary_file(summary_path)
            if err or raw is None:
                if err:
                    top_warnings.append(err)
                continue

            suite_warnings: list[str] = []
            conditions = self._parse_conditions(raw.get("conditions"), suite_warnings)
            status = self._derive_suite_status(conditions, suite_warnings)
            try:
                items.append(
                    ResearchSuiteSummaryItem(
                        suite_id=str(raw["suite_id"]),
                        dataset_id=str(raw.get("dataset_id", "unknown")),
                        dataset_version=str(raw.get("dataset_version", "unknown")),
                        dataset_checksum=str(raw.get("dataset_checksum", "")),
                        base_seed=int(raw.get("base_seed", 0)),
                        runs_per_task=int(raw.get("runs_per_task", 1)),
                        offline_only=bool(raw.get("offline_only", True)),
                        is_mock_benchmark=True,
                        status=status,
                        created_at=raw["created_at"],
                        conditions_present=list(conditions.keys()),
                        adapter_versions={
                            str(k): str(v)
                            for k, v in dict(raw.get("adapter_versions", {})).items()
                        },
                        warnings=suite_warnings,
                    )
                )
            except (KeyError, PydanticValidationError, ValueError):
                top_warnings.append(f"Incomplete metadata in '{summary_path.name}'.")

        items.sort(key=lambda s: s.created_at, reverse=True)
        return ResearchSuiteListResponse(items=items, total=len(items), warnings=top_warnings)

    def get_suite_detail(self, *, is_admin: bool, suite_id: str) -> ResearchSuiteDetailResponse:
        """Load full A/B/C comparison metrics for a validated suite_id."""
        self._ensure_admin(is_admin)
        clean_id = self._validate_suite_id(suite_id)
        summary_path = self._safe_child_path(f"{clean_id}_summary.json")
        if not summary_path.exists():
            raise NotFoundError(f"Research suite '{clean_id}' was not found.")

        raw, err = self._parse_summary_file(summary_path)
        if err or raw is None:
            raise ValidationError(err or "Corrupted suite summary.")

        warnings: list[str] = []
        conditions = self._parse_conditions(raw.get("conditions"), warnings)
        status = self._derive_suite_status(conditions, warnings)
        env_raw = raw.get("environment", {})
        env = ResearchEnvironmentSummary(
            python_version=str(env_raw.get("python_version", "unknown")),
            platform=str(env_raw.get("platform", "unknown")),
            machine=str(env_raw.get("machine", "")),
            package_versions={
                str(k): str(v) for k, v in dict(env_raw.get("package_versions", {})).items()
            },
            deterministic_components=tuple(env_raw.get("deterministic_components", ())),
            nondeterministic_components=tuple(env_raw.get("nondeterministic_components", ())),
        )
        return ResearchSuiteDetailResponse(
            suite_id=clean_id,
            dataset_id=str(raw.get("dataset_id", "unknown")),
            dataset_version=str(raw.get("dataset_version", "unknown")),
            dataset_checksum=str(raw.get("dataset_checksum", "")),
            base_seed=int(raw.get("base_seed", 0)),
            runs_per_task=int(raw.get("runs_per_task", 1)),
            offline_only=bool(raw.get("offline_only", True)),
            is_mock_benchmark=True,
            status=status,
            created_at=raw["created_at"],
            adapter_versions={
                str(k): str(v) for k, v in dict(raw.get("adapter_versions", {})).items()
            },
            environment=env,
            conditions=conditions,
            warnings=warnings,
        )

    def list_suite_runs(
        self,
        *,
        is_admin: bool,
        suite_id: str,
        condition: ResearchConditionId | None = None,
        scenario_id: str | None = None,
        execution_status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ResearchRunListResponse:
        """Read and filter paginated task-level runs from a suite's JSONL files."""
        self._ensure_admin(is_admin)
        clean_id = self._validate_suite_id(suite_id)
        summary_path = self._safe_child_path(f"{clean_id}_summary.json")
        if not summary_path.exists():
            raise NotFoundError(f"Research suite '{clean_id}' was not found.")

        target_conditions = (condition,) if condition is not None else _VALID_CONDITIONS
        all_runs: list[ResearchRunResult] = []
        warnings: list[str] = []

        for cond in target_conditions:
            jpath = self._safe_child_path(f"{clean_id}_{cond}.jsonl")
            if not jpath.exists():
                continue
            lines = jpath.read_text(encoding="utf-8").splitlines()
            last_idx = len(lines) - 1
            for idx, line in enumerate(lines):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    parsed = ResearchRunResult.model_validate_json(stripped)
                except (PydanticValidationError, ValueError):
                    if idx == last_idx:
                        warnings.append(
                            f"Ignored incomplete trailing JSONL line in '{jpath.name}'."
                        )
                        break
                    warnings.append(
                        f"Skipped malformed JSONL record at line {idx + 1} in '{jpath.name}'."
                    )
                    continue
                if scenario_id and parsed.scenario_id != scenario_id:
                    continue
                if execution_status and parsed.execution_status != execution_status:
                    continue
                all_runs.append(parsed)

        total = len(all_runs)
        paged = all_runs[offset : offset + limit]
        return ResearchRunListResponse(
            suite_id=clean_id,
            items=paged,
            total=total,
            limit=limit,
            offset=offset,
            warnings=warnings,
        )
