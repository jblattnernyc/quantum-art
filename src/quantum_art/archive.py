"""Per-run archive creation and manifest maintenance."""

from __future__ import annotations

import fcntl
import os
import secrets
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import __version__
from .config import RUNS_DIR
from .utils import (
    ensure_directory,
    file_hashes,
    filesystem_timestamp,
    read_json,
    sha256_file,
    utc_timestamp,
    write_json,
    write_text,
)


HARDWARE_MANIFEST_V2 = "quantum-art.run-manifest.v2"


@contextmanager
def archive_lock(run_dir: Path):
    """Serialize archive writers using a process-scoped lock on the directory."""
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def create_run_archive(kind: str, *, runs_dir: Path = RUNS_DIR) -> tuple[Path, str]:
    ensure_directory(runs_dir)
    short_id = secrets.token_hex(4)
    run_id = f"{filesystem_timestamp()}_{short_id}"
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=False, exist_ok=False)
    manifest = {
        "schema": HARDWARE_MANIFEST_V2 if kind == "hardware" else "quantum-art.run-manifest.v1",
        "project": "Quantum Art",
        "run_id": run_id,
        "run_kind": kind,
        "created_at_utc": utc_timestamp(),
        "confirmed_hardware": False,
        "status": "created",
        "software": {"quantum_art": __version__},
        "artifact_hashes": {},
    }
    write_json(run_dir / "manifest.json", manifest)
    return run_dir, run_id


def update_manifest(run_dir: Path, **fields: Any) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    manifest = read_json(manifest_path)
    manifest.update(fields)
    manifest["updated_at_utc"] = utc_timestamp()
    write_json(manifest_path, manifest)
    return manifest


def check_archived_hashes(run_dir: Path, hashes: dict[str, str]) -> None:
    """Check prior evidence before any operation that refreshes its digests."""
    for name, digest in hashes.items():
        if Path(name).name != name or sha256_file(run_dir / name) != digest:
            raise ValueError(f"{name} SHA-256 disagrees with manifest.json.")


def check_isa_qpy(run_dir: Path, manifest: dict[str, Any]) -> None:
    if manifest.get("schema") == HARDWARE_MANIFEST_V2:
        digest = manifest.get("artifact_hashes", {}).get("circuit_isa.qpy")
        if not digest:
            raise ValueError("manifest.json missing SHA-256 for circuit_isa.qpy.")
        check_archived_hashes(run_dir, {"circuit_isa.qpy": digest})


def refresh_hashes(run_dir: Path, *, include_manifest: bool = False) -> dict[str, str]:
    names = [
        "seed.json",
        "circuit_source.qasm",
        "circuit_source.txt",
        "circuit_isa.txt",
        "circuit_isa.qpy",
        "backend.json",
        "backend_selection.json",
        "job.json",
        "result_raw.json",
        "counts.json",
        "bitstrings.json",
        "provenance.json",
        "render_spec.json",
        "artwork.png",
        "artwork_preview.png",
        "mint_metadata.json",
        "README_MINTING.md",
    ]
    if include_manifest:
        names.append("manifest.json")
    hashes = file_hashes(run_dir, names)
    update_manifest(run_dir, artifact_hashes=hashes)
    return hashes


def write_archive_json(run_dir: Path, name: str, data: Any) -> None:
    write_json(run_dir / name, data)


def write_archive_text(run_dir: Path, name: str, text: str) -> None:
    write_text(run_dir / name, text)
