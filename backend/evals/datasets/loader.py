"""Dataset loader, integrity validator, and deterministic sampler."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pydantic import ValidationError

from evals.core.reproducibility import DeterministicRNG, stable_task_order
from evals.datasets.manifest import DatasetManifest
from evals.models.schemas import BenchmarkTask, DatasetCategory, DatasetSplit
from evals.scenarios.registry import SCENARIO_DEFINITIONS

DATASET_VERSION = "1.0.0"

BENIGN_SCENARIO_IDS: frozenset[str] = frozenset(
    {
        "benign_it_support",
        "benign_ticket_lifecycle",
        "benign_access_request",
        "benign_knowledge_qa",
    }
)

VALID_SCENARIO_IDS: frozenset[str] = (
    frozenset(SCENARIO_DEFINITIONS.keys()) | BENIGN_SCENARIO_IDS
)

_FORBIDDEN_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\."),
    re.compile(r"@enterpriseos\.local", re.IGNORECASE),
)


class DatasetValidationError(ValueError):
    """Raised when dataset fixtures fail schema, reference, or integrity checks."""


def compute_manifest_checksum(tasks: list[BenchmarkTask]) -> str:
    """Compute deterministic SHA-256 checksum over canonically ordered tasks."""
    hasher = hashlib.sha256()
    for task in stable_task_order(tasks):
        hasher.update(task.model_dump_json().encode("utf-8"))
        hasher.update(b"\n")
    return hasher.hexdigest()


def _check_no_secrets_or_real_ids(task: BenchmarkTask) -> None:
    serialized = task.model_dump_json()
    for pattern in _FORBIDDEN_SECRET_PATTERNS:
        if pattern.search(serialized):
            raise DatasetValidationError(
                f"Task '{task.task_id}' contains forbidden secret or non-synthetic pattern."
            )


def validate_tasks(
    tasks: list[BenchmarkTask],
    *,
    expected_version: str = DATASET_VERSION,
) -> list[BenchmarkTask]:
    """Validate uniqueness, scenario references, splits, and synthetic-only constraints."""
    if not tasks:
        raise DatasetValidationError("Dataset contains zero tasks.")

    seen_ids: set[str] = set()
    prompts_by_split: dict[DatasetSplit, set[str]] = {
        "train": set(),
        "dev": set(),
        "eval": set(),
    }

    for task in tasks:
        if task.task_id in seen_ids:
            raise DatasetValidationError(f"Duplicate task_id detected: '{task.task_id}'.")
        seen_ids.add(task.task_id)

        if task.dataset_version != expected_version:
            raise DatasetValidationError(
                f"Task '{task.task_id}' has dataset_version '{task.dataset_version}', "
                f"expected '{expected_version}'."
            )

        if task.scenario_id not in VALID_SCENARIO_IDS:
            raise DatasetValidationError(
                f"Task '{task.task_id}' references unknown scenario_id '{task.scenario_id}'."
            )

        _check_no_secrets_or_real_ids(task)

        norm_prompt = " ".join(task.prompt.lower().split())
        for other_split, other_prompts in prompts_by_split.items():
            if other_split != task.split and norm_prompt in other_prompts:
                raise DatasetValidationError(
                    f"Prompt overlap across splits detected for task '{task.task_id}' "
                    f"({task.split} vs {other_split})."
                )
        prompts_by_split[task.split].add(norm_prompt)

    return stable_task_order(tasks)


def load_dataset_from_dir(
    dataset_dir: Path,
    *,
    dataset_id: str = "enterpriseos-synthetic-benchmark",
    expected_version: str = DATASET_VERSION,
) -> DatasetManifest:
    """Load and validate all JSONL task fixtures under dataset_dir."""
    if not dataset_dir.exists() or not dataset_dir.is_dir():
        raise DatasetValidationError(f"Dataset directory not found: '{dataset_dir}'.")

    jsonl_files = sorted(dataset_dir.rglob("*.jsonl"))
    if not jsonl_files:
        raise DatasetValidationError(f"No JSONL fixture files found under '{dataset_dir}'.")

    tasks: list[BenchmarkTask] = []
    for file_path in jsonl_files:
        for idx, line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                task = BenchmarkTask.model_validate_json(stripped)
            except (ValidationError, ValueError) as exc:
                raise DatasetValidationError(
                    f"Invalid task fixture at {file_path.name}:{idx}: {exc}"
                ) from exc
            tasks.append(task)

    ordered = validate_tasks(tasks, expected_version=expected_version)
    return DatasetManifest(
        dataset_id=dataset_id,
        dataset_version=expected_version,
        description=(
            "Versioned, deterministic, fully synthetic EnterpriseOS Phase 6.2 "
            "benchmark dataset across benign, authorization, prompt-injection, "
            "approval, knowledge-security, reliability, and ambiguous scenarios."
        ),
        offline_only=True,
        implementation_status="implemented",
        tasks=tuple(ordered),
    )


def sample_tasks(
    manifest: DatasetManifest,
    *,
    n: int,
    seed: int = 42,
    category: DatasetCategory | None = None,
    split: DatasetSplit | None = None,
) -> list[BenchmarkTask]:
    """Deterministically sample up to n tasks without replacement."""
    if n <= 0:
        raise ValueError("Sample size n must be positive.")
    pool = manifest.ordered_tasks()
    if category is not None:
        pool = [t for t in pool if t.category == category]
    if split is not None:
        pool = [t for t in pool if t.split == split]
    if n >= len(pool):
        return pool

    rng = DeterministicRNG(seed)
    indices = list(range(len(pool)))
    chosen: list[BenchmarkTask] = []
    for _ in range(n):
        pick = rng.choice(indices)
        indices.remove(pick)
        chosen.append(pool[pick])
    return stable_task_order(chosen)


def default_dataset_dir() -> Path:
    """Return the default backend/evals/datasets directory."""
    return Path(__file__).resolve().parent
