"""Project configuration and publication defaults."""

from __future__ import annotations

import os
from pathlib import Path


def _looks_like_project_root(path: Path) -> bool:
    return (path / "pyproject.toml").exists() and (path / "AGENTS.md").exists()


def _find_project_root_from(path: Path) -> Path | None:
    for candidate in (path, *path.parents):
        if _looks_like_project_root(candidate):
            return candidate
    return None


def _resolve_project_root() -> Path:
    override = os.environ.get("QUANTUM_ART_ROOT")
    if override:
        return Path(override).expanduser().resolve()

    cwd = Path.cwd().resolve()
    cwd_root = _find_project_root_from(cwd)
    if cwd_root is not None:
        return cwd_root

    source_root = Path(__file__).resolve().parents[2]
    source_project_root = _find_project_root_from(source_root)
    if source_project_root is not None:
        return source_project_root

    return cwd


PROJECT_ROOT = _resolve_project_root()
RUNS_DIR = PROJECT_ROOT / "runs"
EXPORTS_DIR = PROJECT_ROOT / "exports"
DOCS_DIR = PROJECT_ROOT / "docs"

COLLECTION_NAME = "Quantum Art"
PROJECT_NAME = "Quantum Art"
ARTIST_NAME = "AI Universe"
ARTIST_OBJKT_PROFILE = "https://objkt.com/@aiuniverse"
OBJKT_CATEGORY = "Art"
EDITION_SIZE = 1
RIGHTS_STATEMENT = "No License / All Rights Reserved"
ROYALTIES_PERCENT = 10

DEFAULT_QUBITS = 5
DEFAULT_DEPTH = 4
DEFAULT_SHOTS = 1024
DEFAULT_RENDER_SIZE = 3000
DEFAULT_PREVIEW_SIZE = 1000

PYTHON_POLICY = {
    "default_python3_observed": "/opt/homebrew/bin/python3 -> Python 3.14.3",
    "selected_interpreter": "/opt/homebrew/bin/python3.13",
    "selected_version": "Python 3.13.12",
}

BASELINE_PACKAGES = {
    "qiskit": "2.3.1",
    "qiskit-aer": "0.17.2",
    "qiskit-ibm-runtime": "0.46.1",
    "Pillow": None,
}
