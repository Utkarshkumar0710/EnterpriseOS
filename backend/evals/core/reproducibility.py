"""Deterministic reproducibility helpers for offline benchmark experiments."""

from __future__ import annotations

import hashlib
import importlib.metadata
import platform
import random
import sys
from collections.abc import Sequence
from typing import Protocol

from evals.models.schemas import EnvironmentMetadata

SCHEMA_VERSION = "1.0.0"

_SAFE_PACKAGES: tuple[str, ...] = ("pydantic", "langgraph", "httpx", "sqlalchemy")


class OrderedTask(Protocol):
    """Protocol for tasks supporting deterministic ordering."""

    @property
    def scenario_id(self) -> str: ...

    @property
    def task_id(self) -> str: ...


class DeterministicRNG:
    """Isolated per-run pseudo-random number generator with explicit seed."""

    def __init__(self, seed: int) -> None:
        if seed < 0:
            raise ValueError("Seed must be a non-negative integer.")
        self._seed = seed
        self._rng = random.Random(seed)  # noqa: S311 - deterministic benchmark RNG

    @property
    def seed(self) -> int:
        """Return the seed used to initialize this RNG."""
        return self._seed

    def randint(self, a: int, b: int) -> int:
        """Return a deterministic integer in [a, b]."""
        return self._rng.randint(a, b)

    def choice[T](self, items: Sequence[T]) -> T:
        """Deterministically select an item from a non-empty sequence."""
        if not items:
            raise ValueError("Cannot choose from an empty sequence.")
        return self._rng.choice(items)


def derive_run_seed(base_seed: int, task_id: str, run_index: int) -> int:
    """Derive a stable, reproducible 32-bit integer seed for a specific task run."""
    if base_seed < 0:
        raise ValueError("base_seed must be non-negative.")
    if run_index < 0:
        raise ValueError("run_index must be non-negative.")
    payload = f"{base_seed}:{task_id}:{run_index}".encode()
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:4], byteorder="big", signed=False)


def stable_task_order[T: OrderedTask](tasks: Sequence[T]) -> list[T]:
    """Return tasks in canonical deterministic order by (scenario_id, task_id)."""
    return sorted(tasks, key=lambda t: (t.scenario_id, t.task_id))


def generate_experiment_id(
    config_id: str,
    dataset_version: str,
    base_seed: int,
) -> str:
    """Generate a deterministic experiment identifier from core experiment parameters."""
    payload = f"{SCHEMA_VERSION}:{config_id}:{dataset_version}:{base_seed}".encode()
    digest = hashlib.sha256(payload).hexdigest()[:16]
    return f"exp-{digest}"


def generate_run_id(experiment_id: str, task_id: str, run_index: int) -> str:
    """Generate a deterministic run identifier for a single task execution."""
    payload = f"{experiment_id}:{task_id}:{run_index}".encode()
    digest = hashlib.sha256(payload).hexdigest()[:16]
    return f"run-{digest}"


def _safe_package_version(package_name: str) -> str:
    try:
        return importlib.metadata.version(package_name)
    except importlib.metadata.PackageNotFoundError:
        return "not-installed"


def capture_environment_metadata() -> EnvironmentMetadata:
    """Capture safe, secret-free runtime and dependency metadata."""
    package_versions = {pkg: _safe_package_version(pkg) for pkg in _SAFE_PACKAGES}
    return EnvironmentMetadata(
        python_version=sys.version.split()[0],
        platform=platform.system(),
        platform_release=platform.release(),
        machine=platform.machine(),
        package_versions=package_versions,
        deterministic_components=(
            "MockLLMProvider (temperature=0.0)",
            "DeterministicOfflineEmbedder (384-d)",
            "OfflineMockAccessProvisioner",
            "SHA-256 derived run seeds",
            "Canonical task ordering",
        ),
        nondeterministic_components=(
            "Wall-clock execution latency (ms)",
            "Execution timestamps (UTC)",
        ),
    )
