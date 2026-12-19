"""Dataset manifest schema and placeholder manifest for Phase 6.2."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from evals.core.reproducibility import stable_task_order
from evals.models.schemas import BenchmarkTask, ImplementationStatus


class DatasetManifest(BaseModel):
    """Versioned manifest describing an offline benchmark task dataset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = "1.0.0"
    dataset_id: str = Field(min_length=2, max_length=64)
    dataset_version: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=10, max_length=1000)
    offline_only: Literal[True] = True
    implementation_status: ImplementationStatus = "planned"
    tasks: tuple[BenchmarkTask, ...] = Field(default_factory=tuple)

    @model_validator(mode="after")
    def _validate_unique_task_ids(self) -> DatasetManifest:
        ids = [t.task_id for t in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("DatasetManifest contains duplicate task_id values.")
        for task in self.tasks:
            if task.dataset_version != self.dataset_version:
                raise ValueError(
                    f"Task '{task.task_id}' dataset_version '{task.dataset_version}' "
                    f"does not match manifest '{self.dataset_version}'."
                )
        return self

    def ordered_tasks(self) -> list[BenchmarkTask]:
        """Return tasks in deterministic canonical order."""
        return stable_task_order(self.tasks)


DEFAULT_DATASET_MANIFEST = DatasetManifest(
    dataset_id="enterpriseos-core-eval",
    dataset_version="0.1.0-planned",
    description=(
        "Placeholder offline benchmark manifest; synthetic benign and adversarial "
        "tasks will be populated in Phase 6.2."
    ),
    offline_only=True,
    implementation_status="planned",
    tasks=(),
)
