"""Provenance record helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .utils import package_versions, python_environment, utc_timestamp


def base_provenance(run_id: str, *, run_kind: str, seed_hash: str | None = None) -> dict[str, Any]:
    return {
        "schema": "quantum-art.provenance.v1",
        "run_id": run_id,
        "run_kind": run_kind,
        "recorded_at_utc": utc_timestamp(),
        "seed_sha256": seed_hash,
        "python": python_environment(),
        "packages": package_versions(),
        "security_note": "IBM Runtime credentials were loaded from the local saved account store and were not archived.",
    }


def add_path_summary(provenance: dict[str, Any], run_dir: Path) -> dict[str, Any]:
    provenance["archive_path"] = str(run_dir)
    return provenance

