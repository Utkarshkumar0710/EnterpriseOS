"""Append-only JSONL storage with atomic creation, duplicate detection, and safe reads."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from pydantic import ValidationError

from evals.models.schemas import ConfigurationId, ExecutionResult

RunKey = tuple[str, ConfigurationId, str, int]


class DuplicateRunError(ValueError):
    """Raised when attempting to append a duplicate (experiment, config, task, run_index)."""


class CorruptRecordError(ValueError):
    """Raised when a JSONL record is corrupt or fails schema validation."""


class JsonlResultStore:
    """Append-only JSONL store for ExecutionResult records."""

    def __init__(self, file_path: Path) -> None:
        self._path = file_path
        self._ensure_file_exists()

    @property
    def path(self) -> Path:
        """Return the underlying JSONL file path."""
        return self._path

    def _ensure_file_exists(self) -> None:
        """Atomically create the JSONL file if it does not yet exist."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists():
            return
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self._path.parent),
            prefix=f".{self._path.name}.",
            suffix=".tmp",
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            if not self._path.exists():
                os.replace(tmp_path, self._path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _run_key(result: ExecutionResult) -> RunKey:
        return (
            result.experiment_id,
            result.config_id,
            result.task_id,
            result.run_index,
        )

    def read_all(self, *, allow_incomplete_tail: bool = True) -> list[ExecutionResult]:
        """Read all valid records, optionally ignoring an incomplete trailing line."""
        if not self._path.exists():
            return []
        raw_text = self._path.read_text(encoding="utf-8")
        if not raw_text.strip():
            return []

        lines = raw_text.splitlines()
        results: list[ExecutionResult] = []
        last_idx = len(lines) - 1

        for idx, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                record = ExecutionResult.model_validate_json(stripped)
            except (ValidationError, ValueError) as exc:
                is_last = idx == last_idx
                if is_last and allow_incomplete_tail:
                    break
                raise CorruptRecordError(
                    f"Corrupt JSONL record at line {idx + 1} in '{self._path.name}'."
                ) from exc
            results.append(record)
        return results

    def repair_incomplete_tail(self) -> bool:
        """Trim a truncated trailing JSONL line; fail on mid-file corruption."""
        if not self._path.exists():
            return False
        raw_text = self._path.read_text(encoding="utf-8")
        if not raw_text.strip():
            return False

        lines = raw_text.splitlines()
        valid_lines: list[str] = []
        last_idx = len(lines) - 1
        repaired = False

        for idx, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                ExecutionResult.model_validate_json(stripped)
            except (ValidationError, ValueError) as exc:
                if idx == last_idx:
                    repaired = True
                    break
                raise CorruptRecordError(
                    f"Corrupt JSONL record at line {idx + 1} in '{self._path.name}'."
                ) from exc
            valid_lines.append(stripped)

        if repaired:
            content = "\n".join(valid_lines) + ("\n" if valid_lines else "")
            self._path.write_text(content, encoding="utf-8")
        return repaired

    def has_run(
        self,
        *,
        experiment_id: str,
        config_id: ConfigurationId,
        task_id: str,
        run_index: int,
    ) -> bool:
        """Return True if the specified run key is already present."""
        target: RunKey = (experiment_id, config_id, task_id, run_index)
        existing = self.read_all(allow_incomplete_tail=True)
        return any(self._run_key(item) == target for item in existing)

    def append(self, result: ExecutionResult) -> None:
        """Append a single validated ExecutionResult, rejecting duplicates."""
        existing = self.read_all(allow_incomplete_tail=False)
        existing_keys = {self._run_key(item) for item in existing}
        new_key = self._run_key(result)
        if new_key in existing_keys:
            raise DuplicateRunError(
                f"Duplicate run record detected for key {new_key}; "
                "append-only store does not permit overwrites."
            )

        line = result.model_dump_json() + "\n"
        with self._path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
