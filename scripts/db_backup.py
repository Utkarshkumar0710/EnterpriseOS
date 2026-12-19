#!/usr/bin/env python3
"""Automated PostgreSQL backup script with retention and integrity verification.

Security guarantees:
- Reads credentials only from environment variables or a secret file (never CLI flags).
- Passes PGPASSWORD via subprocess environment only; never logs or prints secrets.
- Verifies created custom-format dumps with ``pg_restore --list`` and writes a ``.sha256`` sidecar.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKUP_PREFIX = "enterpriseos_backup_"
BACKUP_SUFFIX = ".dump"


@dataclass(frozen=True, slots=True)
class BackupResult:
    """Result metadata for a completed backup run."""

    dump_path: Path
    checksum_path: Path
    sha256: str
    size_bytes: int
    verified: bool
    pruned_files: tuple[Path, ...]


def read_password(*, password_file: Path | None = None, env_var: str = "PGPASSWORD") -> str:
    """Load database password from secret file or environment without printing it."""
    if password_file is not None:
        raw = password_file.read_text(encoding="utf-8").strip()
        if not raw:
            raise ValueError("Password file is empty.")
        return raw
    env_val = os.environ.get(env_var, "").strip()
    if not env_val:
        raise ValueError(f"Database password not provided via --password-file or {env_var}.")
    return env_val


def compute_sha256(path: Path) -> str:
    """Return lowercase hex SHA-256 digest for ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prune_expired_backups(
    output_dir: Path,
    *,
    retention_days: int,
    min_keep: int,
    now: datetime | None = None,
) -> tuple[Path, ...]:
    """Remove backup dumps older than ``retention_days`` while keeping at least ``min_keep``."""
    if retention_days < 1 or min_keep < 1:
        raise ValueError("retention_days and min_keep must be >= 1.")

    ref_now = now or datetime.now(UTC)
    cutoff = ref_now - timedelta(days=retention_days)
    dumps = sorted(
        (
            p
            for p in output_dir.iterdir()
            if p.is_file() and p.name.startswith(BACKUP_PREFIX) and p.name.endswith(BACKUP_SUFFIX)
        ),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    pruned: list[Path] = []
    for index, dump_path in enumerate(dumps):
        if index < min_keep:
            continue
        mtime = datetime.fromtimestamp(dump_path.stat().st_mtime, tz=UTC)
        if mtime < cutoff:
            dump_path.unlink(missing_ok=True)
            pruned.append(dump_path)
            sha_path = Path(f"{dump_path}.sha256")
            if sha_path.exists():
                sha_path.unlink(missing_ok=True)
                pruned.append(sha_path)
    return tuple(pruned)


def verify_dump_archive(
    dump_path: Path,
    *,
    container: str | None = None,
) -> None:
    """Verify backup readability with ``pg_restore --list``."""
    if not dump_path.exists() or dump_path.stat().st_size == 0:
        raise RuntimeError(f"Backup archive is missing or empty: {dump_path}")

    if container:
        cmd = ["docker", "exec", "-i", container, "pg_restore", "--list"]
        with dump_path.open("rb") as fh:
            proc = subprocess.run(cmd, stdin=fh, capture_output=True, check=False)
    else:
        cmd = ["pg_restore", "--list", str(dump_path)]
        proc = subprocess.run(cmd, capture_output=True, check=False)

    if proc.returncode != 0:
        raise RuntimeError(
            f"pg_restore --list verification failed (exit {proc.returncode})."
        )


def create_backup(
    *,
    output_dir: Path,
    db_name: str,
    db_user: str,
    password: str,
    container: str | None = None,
    host: str = "127.0.0.1",
    port: int = 5432,
    retention_days: int = 14,
    min_keep: int = 7,
    verify: bool = True,
) -> BackupResult:
    """Create a custom-format PostgreSQL backup, verify it, and apply retention."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    dump_path = output_dir / f"{BACKUP_PREFIX}{db_name}_{stamp}{BACKUP_SUFFIX}"
    checksum_path = Path(f"{dump_path}.sha256")

    env = os.environ.copy()
    env["PGPASSWORD"] = password

    if container:
        cmd = [
            "docker",
            "exec",
            "-e",
            "PGPASSWORD",
            container,
            "pg_dump",
            "-U",
            db_user,
            "-d",
            db_name,
            "-Fc",
        ]
    else:
        cmd = [
            "pg_dump",
            "-h",
            host,
            "-p",
            str(port),
            "-U",
            db_user,
            "-d",
            db_name,
            "-Fc",
        ]

    with dump_path.open("wb") as out_fh:
        proc = subprocess.run(cmd, stdout=out_fh, stderr=subprocess.PIPE, env=env, check=False)

    if proc.returncode != 0:
        dump_path.unlink(missing_ok=True)
        raise RuntimeError(f"pg_dump failed with exit code {proc.returncode}.")

    if verify:
        verify_dump_archive(dump_path, container=container)

    sha256 = compute_sha256(dump_path)
    checksum_path.write_text(f"{sha256}  {dump_path.name}\n", encoding="utf-8")
    pruned = prune_expired_backups(
        output_dir,
        retention_days=retention_days,
        min_keep=min_keep,
    )
    return BackupResult(
        dump_path=dump_path,
        checksum_path=checksum_path,
        sha256=sha256,
        size_bytes=dump_path.stat().st_size,
        verified=verify,
        pruned_files=pruned,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="EnterpriseOS PostgreSQL backup utility.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--db", required=True, help="Target database name.")
    parser.add_argument("--user", required=True, help="PostgreSQL user.")
    parser.add_argument("--password-file", type=Path, default=None)
    parser.add_argument("--container", default=None, help="Optional Docker container name.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--retention-days", type=int, default=14)
    parser.add_argument("--min-keep", type=int, default=7)
    parser.add_argument("--no-verify", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    password = read_password(password_file=args.password_file)
    result = create_backup(
        output_dir=args.output_dir,
        db_name=args.db,
        db_user=args.user,
        password=password,
        container=args.container,
        host=args.host,
        port=args.port,
        retention_days=args.retention_days,
        min_keep=args.min_keep,
        verify=not args.no_verify,
    )
    print(
        f"backup_ok path={result.dump_path} size_bytes={result.size_bytes} "
        f"sha256={result.sha256} verified={result.verified} pruned={len(result.pruned_files)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
