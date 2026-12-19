#!/usr/bin/env python3
"""Safe PostgreSQL restore utility for EnterpriseOS backups.

Safety guarantees:
- Refuses to restore into protected databases (``enterpriseos``, ``enterpriseos_demo``)
  unless ``--allow-protected-db`` is explicitly provided.
- Verifies ``.sha256`` sidecar (when present) and ``pg_restore --list`` before restoring.
- Passes PGPASSWORD only via subprocess environment; never logs or prints secrets.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from db_backup import compute_sha256, read_password, verify_dump_archive

PROTECTED_DATABASES = frozenset({"enterpriseos", "enterpriseos_demo"})


def verify_checksum_sidecar(dump_path: Path) -> None:
    """Verify ``<dump_path>.sha256`` if present."""
    sidecar = Path(f"{dump_path}.sha256")
    if not sidecar.exists():
        return
    expected = sidecar.read_text(encoding="utf-8").strip().split()[0].lower()
    actual = compute_sha256(dump_path)
    if expected != actual:
        raise ValueError(f"Checksum mismatch for {dump_path}: expected {expected}, got {actual}.")


def restore_backup(
    *,
    dump_path: Path,
    target_db: str,
    db_user: str,
    password: str,
    container: str | None = None,
    host: str = "127.0.0.1",
    port: int = 5432,
    allow_protected_db: bool = False,
) -> None:
    """Verify checksum and archive, then restore into ``target_db``."""
    normalized_db = target_db.strip()
    if not normalized_db:
        raise ValueError("target_db must not be empty.")
    if normalized_db in PROTECTED_DATABASES and not allow_protected_db:
        raise PermissionError(
            f"Refusing to restore into protected database '{normalized_db}' without "
            "--allow-protected-db."
        )

    verify_checksum_sidecar(dump_path)
    verify_dump_archive(dump_path, container=container)

    env = os.environ.copy()
    env["PGPASSWORD"] = password

    if container:
        cmd = [
            "docker",
            "exec",
            "-i",
            "-e",
            "PGPASSWORD",
            container,
            "pg_restore",
            "--no-owner",
            "--role",
            db_user,
            "-U",
            db_user,
            "-d",
            normalized_db,
        ]
        with dump_path.open("rb") as fh:
            proc = subprocess.run(cmd, stdin=fh, capture_output=True, env=env, check=False)
    else:
        cmd = [
            "pg_restore",
            "--no-owner",
            "--role",
            db_user,
            "-h",
            host,
            "-p",
            str(port),
            "-U",
            db_user,
            "-d",
            normalized_db,
            str(dump_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, env=env, check=False)

    if proc.returncode != 0:
        raise RuntimeError(f"pg_restore failed with exit code {proc.returncode}.")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="EnterpriseOS PostgreSQL restore utility.")
    parser.add_argument("--dump-file", type=Path, required=True)
    parser.add_argument("--target-db", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password-file", type=Path, default=None)
    parser.add_argument("--container", default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--allow-protected-db", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    password = read_password(password_file=args.password_file)
    restore_backup(
        dump_path=args.dump_file,
        target_db=args.target_db,
        db_user=args.user,
        password=password,
        container=args.container,
        host=args.host,
        port=args.port,
        allow_protected_db=args.allow_protected_db,
    )
    print(f"restore_ok target_db={args.target_db} dump_file={args.dump_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
