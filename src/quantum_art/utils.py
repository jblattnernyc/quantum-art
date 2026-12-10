"""Shared utilities for JSON, hashing, timestamps, and safe serialization."""

from __future__ import annotations

import hashlib
import importlib.metadata as importlib_metadata
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_timestamp() -> str:
    return utc_now().isoformat(timespec="seconds").replace("+00:00", "Z")


def filesystem_timestamp() -> str:
    return utc_now().strftime("%Y-%m-%dT%H-%M-%SZ")


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_text(path: Path, text: str) -> None:
    ensure_directory(path.parent)
    path.write_text(text, encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    ensure_directory(path.parent)
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(data, handle, indent=2, sort_keys=True, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_json(data: Any) -> str:
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def package_versions() -> dict[str, str | None]:
    names = {
        "qiskit": "qiskit",
        "qiskit-aer": "qiskit-aer",
        "qiskit-ibm-runtime": "qiskit-ibm-runtime",
        "Pillow": "Pillow",
    }
    versions: dict[str, str | None] = {}
    for label, package_name in names.items():
        try:
            versions[label] = importlib_metadata.version(package_name)
        except importlib_metadata.PackageNotFoundError:
            versions[label] = None
    return versions


def python_environment() -> dict[str, Any]:
    return {
        "executable": sys.executable,
        "version": sys.version,
        "version_info": list(sys.version_info[:5]),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
    }


def coerce_jsonable(value: Any, *, _depth: int = 0) -> Any:
    """Convert Runtime/Qiskit objects into bounded JSON-safe structures."""
    if _depth > 6:
        return repr(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, dict):
        return {
            str(coerce_jsonable(k, _depth=_depth + 1)): coerce_jsonable(v, _depth=_depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [coerce_jsonable(item, _depth=_depth + 1) for item in value]
    if hasattr(value, "to_dict"):
        try:
            return coerce_jsonable(value.to_dict(), _depth=_depth + 1)
        except Exception:
            return repr(value)
    try:
        json.dumps(value)
        return value
    except TypeError:
        return repr(value)


def file_hashes(directory: Path, names: list[str] | None = None) -> dict[str, str]:
    if names is None:
        paths = [path for path in directory.iterdir() if path.is_file()]
    else:
        paths = [directory / name for name in names if (directory / name).is_file()]
    return {path.name: sha256_file(path) for path in sorted(paths)}


def latest_run_dir(runs_dir: Path, *, require_confirmed: bool = False) -> Path:
    candidates = sorted([path for path in runs_dir.iterdir() if path.is_dir()])
    for path in reversed(candidates):
        manifest_path = path / "manifest.json"
        if not manifest_path.exists():
            continue
        if not require_confirmed:
            return path
        manifest = read_json(manifest_path)
        if manifest.get("confirmed_hardware") is True:
            return path
    requirement = "confirmed hardware " if require_confirmed else ""
    raise FileNotFoundError(f"No {requirement}run directory found in {runs_dir}.")

