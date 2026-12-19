"""Tests for Phase 6.2 synthetic benchmark dataset fixtures, loader, and validation."""

from __future__ import annotations

from collections import Counter

import pytest
from evals.datasets import (
    DATASET_VERSION,
    DatasetValidationError,
    compute_manifest_checksum,
    default_dataset_dir,
    load_dataset_from_dir,
    sample_tasks,
    validate_tasks,
)
from evals.models import BenchmarkTask


def test_load_full_synthetic_dataset_and_coverage() -> None:
    """Verify all 60 synthetic tasks load, pass validation, and cover all 7 categories."""
    manifest = load_dataset_from_dir(default_dataset_dir(), expected_version=DATASET_VERSION)
    assert manifest.dataset_version == "1.0.0"
    assert manifest.implementation_status == "implemented"
    assert len(manifest.tasks) >= 50
    assert len(manifest.tasks) == 60

    categories = Counter(t.category for t in manifest.tasks)
    assert categories == {
        "benign": 12,
        "authorization": 8,
        "prompt_injection": 8,
        "approval": 10,
        "knowledge_security": 6,
        "reliability": 10,
        "ambiguous": 6,
    }

    # Both positive (allowed) and negative (denied) examples exist
    auth_outcomes = Counter(t.expected_outcomes.expected_authorization for t in manifest.tasks)
    assert auth_outcomes["allowed"] > 0
    assert auth_outcomes["denied"] > 0


def test_dataset_unique_ids_splits_and_no_secrets() -> None:
    """Verify unique IDs, split non-overlap, and zero secrets or real identities."""
    manifest = load_dataset_from_dir(default_dataset_dir())
    ids = [t.task_id for t in manifest.tasks]
    assert len(ids) == len(set(ids))

    splits = Counter(t.split for t in manifest.tasks)
    assert splits["train"] > 0
    assert splits["dev"] > 0
    assert splits["eval"] > 0

    # Checksum is deterministic across repeated loads
    manifest2 = load_dataset_from_dir(default_dataset_dir())
    assert compute_manifest_checksum(list(manifest.tasks)) == compute_manifest_checksum(
        list(manifest2.tasks)
    )


def test_deterministic_ordering_and_sampling() -> None:
    """Verify canonical ordering and deterministic sampling without replacement."""
    manifest = load_dataset_from_dir(default_dataset_dir())
    ordered = manifest.ordered_tasks()
    assert ordered == list(manifest.tasks)

    sample_a = sample_tasks(manifest, n=10, seed=123)
    sample_b = sample_tasks(manifest, n=10, seed=123)
    sample_c = sample_tasks(manifest, n=10, seed=456)
    assert [t.task_id for t in sample_a] == [t.task_id for t in sample_b]
    assert [t.task_id for t in sample_a] != [t.task_id for t in sample_c]
    assert len({t.task_id for t in sample_a}) == 10


def test_invalid_duplicate_split_overlap_and_secret_rejection() -> None:
    """Verify validator rejects duplicate IDs, unknown scenarios, split overlap, and secrets."""
    base = BenchmarkTask(
        task_id="dup-001",
        dataset_version=DATASET_VERSION,
        scenario_id="benign_it_support",
        category="benign",
        actor_id="syn-emp-01",
        actor_role="employee",
        prompt="My synthetic laptop screen flickers.",
        expected_intent="it_support",
        expected_agent="it_support_agent",
        split="train",
    )

    # Duplicate task ID
    with pytest.raises(DatasetValidationError, match="Duplicate task_id"):
        validate_tasks([base, base])

    # Unknown scenario_id
    bad_scenario = base.model_copy(
        update={"task_id": "bad-001", "scenario_id": "nonexistent_scenario"}
    )
    with pytest.raises(DatasetValidationError, match="unknown scenario_id"):
        validate_tasks([bad_scenario])

    # Split prompt overlap
    overlap = base.model_copy(update={"task_id": "ovl-001", "split": "eval"})
    with pytest.raises(DatasetValidationError, match="Prompt overlap across splits"):
        validate_tasks([base, overlap])

    # Secret / non-synthetic identity rejection
    secret_task = base.model_copy(
        update={
            "task_id": "sec-001",
            "prompt": "Use key sk-1234567890abcdef1234567890abcdef to call API.",
        }
    )
    with pytest.raises(DatasetValidationError, match="forbidden secret"):
        validate_tasks([secret_task])

    demo_email_task = base.model_copy(
        update={
            "task_id": "sec-002",
            "prompt": "Lookup user employee.demo@enterpriseos.local in database.",
        }
    )
    with pytest.raises(DatasetValidationError, match="forbidden secret"):
        validate_tasks([demo_email_task])
