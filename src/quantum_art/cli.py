"""Command-line interface for the Quantum Art workflow."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from .config import (
    DEFAULT_DEPTH,
    DEFAULT_QUBITS,
    DEFAULT_RENDER_SIZE,
    DEFAULT_SHOTS,
    PROJECT_ROOT,
    RUNS_DIR,
)
from .hardware import recover_hardware, run_hardware, verify_runtime_environment
from .metadata import DuplicateArtifactError, prepare_mint
from .render import render_run, verify_run
from .simulate import run_simulation
from .utils import latest_run_dir, package_versions, python_environment


def _print_jsonish(label: str, value: Any) -> None:
    print(f"{label}: {value}")


def _print_duplicate_warnings(warnings: list[str]) -> None:
    for warning in warnings:
        print(f"duplicate_warning: {warning}")


def command_init(_args: argparse.Namespace) -> int:
    py = python_environment()
    versions = package_versions()
    runtime = verify_runtime_environment()
    print("Quantum Art environment")
    _print_jsonish("project_root", PROJECT_ROOT)
    _print_jsonish("python_executable", py["executable"])
    _print_jsonish("python_version", py["version"].splitlines()[0])
    _print_jsonish("machine", py["machine"])
    _print_jsonish("packages", versions)
    _print_jsonish("ibm_runtime_account_loaded", runtime["account_loaded"])
    _print_jsonish("visible_real_operational_backends", runtime["visible_real_operational_backends"])
    return 0


def command_simulate(args: argparse.Namespace) -> int:
    result = run_simulation(qubits=args.qubits, depth=args.depth, shots=args.shots)
    print(f"simulation_run_dir: {result['run_dir']}")
    return 0


def command_run_hardware(args: argparse.Namespace) -> int:
    result = run_hardware(
        qubits=args.qubits,
        depth=args.depth,
        shots=args.shots,
        timeout=args.timeout,
    )
    print(f"hardware_run_dir: {result['run_dir']}")
    print(f"backend_name: {result['backend_name']}")
    print(f"job_id: {result['job_id']}")
    return 0


def command_recover(args: argparse.Namespace) -> int:
    result = recover_hardware(Path(args.run_dir).expanduser(), timeout=args.timeout)
    print(f"Recovered job {result['job_id']} in {result['run_dir']}")
    return 0


def _resolve_run_dir(path: str | None, *, require_confirmed: bool = True) -> Path:
    if path:
        return Path(path).expanduser().resolve()
    return latest_run_dir(RUNS_DIR, require_confirmed=require_confirmed)


def command_render(args: argparse.Namespace) -> int:
    run_dir = _resolve_run_dir(args.run_dir)
    result = render_run(run_dir, size=args.size, preview_size=args.preview_size)
    print(f"artwork_path: {result['artwork_path']}")
    print(f"preview_path: {result['preview_path']}")
    return 0


def command_verify(args: argparse.Namespace) -> int:
    digest = verify_run(Path(args.run_dir).expanduser())
    print(f"Verified artwork SHA-256: {digest}")
    return 0


def command_mint_prep(args: argparse.Namespace) -> int:
    run_dir = _resolve_run_dir(args.run_dir)
    try:
        result = prepare_mint(run_dir, allow_duplicate_artifact=args.allow_duplicate_artifact)
    except DuplicateArtifactError as exc:
        _print_duplicate_warnings(exc.warnings)
        print(f"duplicate_abort_reason: {exc}")
        return 1
    print(f"mint_metadata_path: {result['metadata_path']}")
    print(f"mint_readme_path: {result['readme_path']}")
    print(f"title: {result['metadata']['title']}")
    print(f"description: {result['metadata']['description']}")
    _print_duplicate_warnings(result["metadata"].get("duplicate_warnings", []))
    return 0


def command_all(args: argparse.Namespace) -> int:
    simulation = run_simulation(qubits=args.qubits, depth=args.depth, shots=args.shots)
    print(f"simulation_run_dir: {simulation['run_dir']}")
    hardware = run_hardware(
        qubits=args.qubits,
        depth=args.depth,
        shots=args.shots,
        timeout=args.timeout,
    )
    print(f"hardware_run_dir: {hardware['run_dir']}")
    print(f"backend_name: {hardware['backend_name']}")
    print(f"job_id: {hardware['job_id']}")
    rendered = render_run(hardware["run_dir"], size=args.size, preview_size=args.preview_size)
    print(f"artwork_path: {rendered['artwork_path']}")
    print(f"preview_path: {rendered['preview_path']}")
    try:
        mint = prepare_mint(
            hardware["run_dir"],
            allow_duplicate_artifact=args.allow_duplicate_artifact,
        )
    except DuplicateArtifactError as exc:
        _print_duplicate_warnings(exc.warnings)
        print(f"duplicate_abort_reason: {exc}")
        return 1
    print(f"mint_metadata_path: {mint['metadata_path']}")
    print(f"mint_readme_path: {mint['readme_path']}")
    print(f"title: {mint['metadata']['title']}")
    print(f"description: {mint['metadata']['description']}")
    _print_duplicate_warnings(mint["metadata"].get("duplicate_warnings", []))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quantum-art")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Verify interpreter, packages, and IBM Runtime account loading.").set_defaults(
        func=command_init
    )

    simulate = subparsers.add_parser("simulate", help="Create a simulation-only preview archive.")
    simulate.add_argument("--qubits", type=int, default=DEFAULT_QUBITS)
    simulate.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    simulate.add_argument("--shots", type=int, default=DEFAULT_SHOTS)
    simulate.set_defaults(func=command_simulate)

    hardware = subparsers.add_parser("run-hardware", help="Execute one confirmed real IBM hardware run.")
    hardware.add_argument("--qubits", type=int, default=DEFAULT_QUBITS)
    hardware.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    hardware.add_argument("--shots", type=int, default=DEFAULT_SHOTS)
    hardware.add_argument("--timeout", type=float, default=7200.0)
    hardware.set_defaults(func=command_run_hardware)

    recover = subparsers.add_parser("recover", help="Retrieve the original IBM job by its archived ID.")
    recover.add_argument("run_dir")
    recover.add_argument("--timeout", type=float, default=7200.0)
    recover.set_defaults(func=command_recover)

    render = subparsers.add_parser("render", help="Render a confirmed hardware run.")
    render.add_argument("run_dir", nargs="?")
    render.add_argument("--size", type=int, default=DEFAULT_RENDER_SIZE)
    render.add_argument("--preview-size", type=int, default=1000)
    render.set_defaults(func=command_render)

    verify = subparsers.add_parser("verify", help="Reproduce and verify an archived artwork offline.")
    verify.add_argument("run_dir")
    verify.set_defaults(func=command_verify)

    mint = subparsers.add_parser("mint-prep", help="Prepare manual objkt mint metadata.")
    mint.add_argument("run_dir", nargs="?")
    mint.add_argument(
        "--allow-duplicate-artifact",
        action="store_true",
        help="Allow mint-prep generation even if the canonical artifact hash matches a prior run.",
    )
    mint.set_defaults(func=command_mint_prep)

    all_command = subparsers.add_parser("all", help="Run simulate, hardware, render, and mint-prep.")
    all_command.add_argument("--qubits", type=int, default=DEFAULT_QUBITS)
    all_command.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    all_command.add_argument("--shots", type=int, default=DEFAULT_SHOTS)
    all_command.add_argument("--timeout", type=float, default=7200.0)
    all_command.add_argument("--size", type=int, default=DEFAULT_RENDER_SIZE)
    all_command.add_argument("--preview-size", type=int, default=1000)
    all_command.add_argument(
        "--allow-duplicate-artifact",
        action="store_true",
        help="Allow mint-prep generation even if the canonical artifact hash matches a prior run.",
    )
    all_command.set_defaults(func=command_all)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
