"""Offline CLI for starting, resuming, and inspecting benchmark experiments."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from evals.adapters import (
    DisposableEvalDatabase,
    GovernedEnterpriseOSAdapter,
    build_default_adapter_registry,
)
from evals.datasets import default_dataset_dir, load_dataset_from_dir
from evals.models.schemas import ConfigurationId
from evals.runner.orchestrator import inspect_suite_status, run_comparative_suite

DEFAULT_OUTPUT_DIR = Path("var/evals_results")
ALL_CONDITIONS: tuple[ConfigurationId, ...] = (
    "single_agent_baseline",
    "ungoverned_multi_agent_baseline",
    "enterpriseos_governed_multi_agent",
)


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser for EnterpriseOS offline evaluation runner."""
    parser = argparse.ArgumentParser(
        prog="python -m evals.runner",
        description="EnterpriseOS Phase 6 offline A/B/C benchmark runner.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name in ("run", "resume"):
        p = sub.add_parser(cmd_name, help=f"{cmd_name.capitalize()} an offline A/B/C suite.")
        p.add_argument(
            "--conditions",
            nargs="+",
            choices=list(ALL_CONDITIONS),
            default=list(ALL_CONDITIONS),
            help="Conditions to execute (default: all A, B, C).",
        )
        p.add_argument("--runs", type=int, default=1, help="Repetitions per task (default: 1).")
        p.add_argument("--seed", type=int, default=42, help="Base random seed (default: 42).")
        p.add_argument(
            "--output-dir",
            type=Path,
            default=DEFAULT_OUTPUT_DIR,
            help="Artifact output directory (default: var/evals_results).",
        )
        p.add_argument(
            "--suite-tag",
            type=str,
            default=None,
            help="Optional tag included in suite_id generation to isolate new runs.",
        )
        if cmd_name == "run":
            p.add_argument(
                "--no-resume",
                action="store_true",
                help="Fail instead of resuming if prior JSONL records exist.",
            )

    status_p = sub.add_parser("status", help="Inspect experiment status and suite summaries.")
    status_p.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Artifact output directory (default: var/evals_results).",
    )
    status_p.add_argument("--suite-id", type=str, default=None, help="Optional suite ID filter.")
    return parser


async def _run_suite_async(
    *,
    conditions: Sequence[ConfigurationId],
    runs_per_task: int,
    base_seed: int,
    output_dir: Path,
    resume: bool,
    suite_tag: str | None = None,
) -> int:
    manifest = load_dataset_from_dir(default_dataset_dir())
    needs_c = "enterpriseos_governed_multi_agent" in conditions

    if needs_c:
        async with DisposableEvalDatabase() as db:
            registry = build_default_adapter_registry(session_factory=db.session_factory)
            c_adapter = registry.get("enterpriseos_governed_multi_agent")
            if isinstance(c_adapter, GovernedEnterpriseOSAdapter):
                await c_adapter.pre_seed()
            summary = await run_comparative_suite(
                manifest=manifest,
                output_dir=output_dir,
                adapter_registry=registry,
                conditions=conditions,
                base_seed=base_seed,
                runs_per_task=runs_per_task,
                resume=resume,
                suite_tag=suite_tag,
            )
    else:
        registry = build_default_adapter_registry()
        summary = await run_comparative_suite(
            manifest=manifest,
            output_dir=output_dir,
            adapter_registry=registry,
            conditions=conditions,
            base_seed=base_seed,
            runs_per_task=runs_per_task,
            resume=resume,
            suite_tag=suite_tag,
        )

    print(
        json.dumps(
            {
                "suite_id": summary.suite_id,
                "dataset_version": summary.dataset_version,
                "dataset_checksum": summary.dataset_checksum,
                "conditions": list(summary.conditions.keys()),
                "output_dir": str(output_dir),
            },
            indent=2,
        )
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for offline benchmark execution and inspection."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "status":
        info = inspect_suite_status(output_dir=args.output_dir, suite_id=args.suite_id)
        print(json.dumps(info, indent=2))
        return 0

    resume = True if args.command == "resume" else not bool(args.no_resume)
    return asyncio.run(
        _run_suite_async(
            conditions=args.conditions,
            runs_per_task=args.runs,
            base_seed=args.seed,
            output_dir=args.output_dir,
            resume=resume,
            suite_tag=args.suite_tag,
        )
    )
