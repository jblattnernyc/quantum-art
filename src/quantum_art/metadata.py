"""Manual objkt mint-preparation metadata."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from .archive import archive_lock, check_archived_hashes, refresh_hashes, update_manifest, write_archive_json, write_archive_text
from .config import (
    ARTIST_NAME,
    ARTIST_OBJKT_PROFILE,
    COLLECTION_NAME,
    EDITION_SIZE,
    OBJKT_CATEGORY,
    PROJECT_NAME,
    RIGHTS_STATEMENT,
    ROYALTIES_PERCENT,
    RUNS_DIR,
)
from .hardware import confirmed_manifest
from .utils import read_json, sha256_file, utc_timestamp


class DuplicateArtifactError(RuntimeError):
    """Raised when a 1/1 mint-prep would duplicate a prior canonical artifact."""

    def __init__(self, message: str, *, warnings: list[str] | None = None) -> None:
        super().__init__(message)
        self.warnings = warnings or []


def title_for_run(run_id: str) -> str:
    date_part = run_id.split("T", 1)[0]
    short_id = run_id.rsplit("_", 1)[-1]
    return f"Quantum Art — {date_part} — {short_id}"


def _format_dimensions(dimensions: list[int]) -> str:
    return f"{dimensions[0]} x {dimensions[1]} px"


def description_for_run(
    run_id: str,
    backend_name: str,
    completed_at_utc: str | None,
    job_id: str,
    circuit_source_text: str,
) -> str:
    creation_date = (completed_at_utc or utc_timestamp()).split("T", 1)[0]
    return (
        f"Part of the Quantum Art collection, this 1/1 computational artwork derives from "
        f"a confirmed run on real IBM quantum hardware ({backend_name}) completed on "
        f"{creation_date} UTC.\n\n"
        f"IBM Runtime Job ID: {job_id}\n"
        f"Local Run ID: {run_id}\n\n"
        f"The source circuit is preserved here as score and trace of the event:\n\n"
        f"{circuit_source_text}"
    )


def public_attributes_for_run(
    *,
    backend_name: str,
    backend_version: str | None,
    job_id: str,
    run_id: str,
    submitted_at_utc: str | None,
    completed_at_utc: str | None,
    shots: int | None,
    confirmed_hardware: bool,
    simulator: bool,
    artifact_filename: str,
    mime_type: str,
    artifact_dimensions: list[int],
    artifact_sha256: str,
    source_circuit_sha256: str,
    counts_sha256: str,
    raw_result_sha256: str,
) -> list[dict[str, Any]]:
    return [
        {"name": "Backend", "value": backend_name},
        {"name": "Backend Version", "value": backend_version},
        {"name": "IBM Runtime Job ID", "value": job_id},
        {"name": "Run ID", "value": run_id},
        {"name": "Submitted UTC", "value": submitted_at_utc},
        {"name": "Completed UTC", "value": completed_at_utc},
        {"name": "Shots", "value": shots},
        {"name": "Confirmed Hardware", "value": confirmed_hardware},
        {"name": "Simulator", "value": simulator},
        {"name": "Artifact Filename", "value": artifact_filename},
        {"name": "MIME Type", "value": mime_type},
        {"name": "Artifact Dimensions", "value": _format_dimensions(artifact_dimensions)},
        {"name": "Artifact SHA-256", "value": artifact_sha256},
        {"name": "Source Circuit SHA-256", "value": source_circuit_sha256},
        {"name": "Counts SHA-256", "value": counts_sha256},
        {"name": "Raw Result SHA-256", "value": raw_result_sha256},
    ]


def _read_json_if_present(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = read_json(path)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _stored_hash(path: Path, *, manifest_hashes: dict[str, str], metadata: dict[str, Any] | None) -> str | None:
    if path.name in manifest_hashes:
        return manifest_hashes[path.name]
    if metadata is not None:
        if path.name == "artwork.png":
            return metadata.get("artifact_sha256") or metadata.get("artifact", {}).get("sha256")
        if path.name == "artwork_preview.png":
            return metadata.get("preview_sha256")
        if path.name == "result_raw.json":
            return metadata.get("result_raw_sha256")
    if path.exists():
        return sha256_file(path)
    return None


def _duplicate_hash_warnings(
    current_run_dir: Path,
    *,
    artifact_sha256: str,
    preview_sha256: str,
    result_raw_sha256: str,
) -> tuple[list[str], list[str]]:
    artifact_warnings: list[str] = []
    advisory_warnings: list[str] = []

    if not RUNS_DIR.exists():
        return artifact_warnings, advisory_warnings

    for prior_run_dir in sorted(path for path in RUNS_DIR.iterdir() if path.is_dir()):
        if prior_run_dir == current_run_dir:
            continue

        manifest = _read_json_if_present(prior_run_dir / "manifest.json") or {}
        metadata = _read_json_if_present(prior_run_dir / "mint_metadata.json")
        manifest_hashes = manifest.get("artifact_hashes", {})
        if not isinstance(manifest_hashes, dict):
            manifest_hashes = {}

        run_label = str(manifest.get("run_id") or prior_run_dir.name)
        artifact_hash = _stored_hash(
            prior_run_dir / "artwork.png",
            manifest_hashes=manifest_hashes,
            metadata=metadata,
        )
        preview_hash = _stored_hash(
            prior_run_dir / "artwork_preview.png",
            manifest_hashes=manifest_hashes,
            metadata=metadata,
        )
        result_hash = _stored_hash(
            prior_run_dir / "result_raw.json",
            manifest_hashes=manifest_hashes,
            metadata=metadata,
        )

        if artifact_hash is not None and artifact_hash == artifact_sha256:
            artifact_warnings.append(
                f"Exact duplicate canonical artifact hash matched prior run {run_label}: {prior_run_dir}"
            )
        if preview_hash is not None and preview_hash == preview_sha256:
            advisory_warnings.append(
                f"Preview artifact hash matched prior run {run_label}: {prior_run_dir}"
            )
        if result_hash is not None and result_hash == result_raw_sha256:
            advisory_warnings.append(
                f"Raw result hash matched prior run {run_label}: {prior_run_dir}"
            )

    return artifact_warnings, advisory_warnings


def _validate_mint_evidence(run_dir, manifest, backend, job):
    provenance = read_json(run_dir / "provenance.json")
    spec = read_json(run_dir / "render_spec.json")
    records = {"manifest.json": manifest, "job.json": job, "backend.json": backend,
               "provenance.json": provenance}
    for name, record in records.items():
        field = "backend_simulator" if name == "provenance.json" else "simulator"
        if record.get(field) is not False:
            raise ValueError(f"{name} requires explicit {field}=false.")
    if provenance.get("confirmed_hardware") is not True:
        raise ValueError("provenance.json requires confirmed_hardware=true.")
    for field in ("backend_name", "job_id", "completed_at_utc", "submitted_at_utc", "shots"):
        expected = job.get(field)
        if not expected or expected == "unknown":
            raise ValueError(f"job.json missing valid {field}.")
        for name in ("manifest.json", "provenance.json", "backend.json"):
            if name == "backend.json" and field != "backend_name":
                continue
            # Early manifests stored submission time only in job and provenance.
            if name == "manifest.json" and field == "submitted_at_utc" and field not in manifest:
                continue
            if records[name].get(field) != expected:
                raise ValueError(f"{name} {field} disagrees with job.json.")
    if provenance.get("run_id") != manifest["run_id"]:
        raise ValueError("provenance.json run_id disagrees with manifest.json.")
    hashes = manifest.get("artifact_hashes", {})
    required = ("seed.json", "circuit_isa.txt", "artwork.png", "artwork_preview.png", "circuit_source.qasm", "circuit_source.txt",
                "counts.json", "result_raw.json", "backend.json", "job.json", "render_spec.json",
                "provenance.json")
    for name in required:
        if not hashes.get(name):
            raise ValueError(f"manifest.json missing SHA-256 for {name}.")
    check_archived_hashes(run_dir, hashes)
    references = [
        ("render_spec.json", "artwork.png", spec["canonical_artifact"]["sha256"]),
        ("render_spec.json", "artwork_preview.png", spec["preview_artifact"]["sha256"]),
        ("render_spec.json", "counts.json", spec["counts_file_sha256"]),
        ("provenance.json", "counts.json", provenance.get("counts_sha256")),
        ("provenance.json", "result_raw.json", provenance.get("result_raw_sha256")),
        ("manifest.json", "artwork.png", manifest.get("artwork_sha256")),
        ("manifest.json", "artwork_preview.png", manifest.get("preview_sha256")),
    ]
    for record, name, expected in references:
        if expected != hashes[name]:
            raise ValueError(f"{record} SHA-256 for {name} disagrees with archived hash.")
    return hashes


def prepare_mint(run_dir: Path, *, allow_duplicate_artifact: bool = False) -> dict[str, Any]:
    with archive_lock(run_dir):
        return _prepare_mint(run_dir, allow_duplicate_artifact)


def _prepare_mint(run_dir: Path, allow_duplicate_artifact: bool) -> dict[str, Any]:
    manifest = confirmed_manifest(run_dir)
    artwork_path = run_dir / "artwork.png"
    preview_path = run_dir / "artwork_preview.png"
    if not artwork_path.exists() or not preview_path.exists():
        raise FileNotFoundError("Run must be rendered before mint-prep.")

    backend = read_json(run_dir / "backend.json")
    job = read_json(run_dir / "job.json")
    hashes = _validate_mint_evidence(run_dir, manifest, backend, job)
    counts_hash = hashes["counts.json"]
    result_hash = hashes["result_raw.json"]
    source_hash = hashes["circuit_source.qasm"]
    artifact_hash = hashes["artwork.png"]
    preview_hash = hashes["artwork_preview.png"]
    circuit_source_text = (run_dir / "circuit_source.txt").read_text(encoding="utf-8")
    with Image.open(artwork_path) as image:
        dimensions = [image.width, image.height]

    run_id = manifest["run_id"]
    backend_name = backend["backend_name"]
    backend_version = backend.get("backend_version")
    job_id = job["job_id"]
    submitted_at_utc = job.get("submitted_at_utc")
    completed_at_utc = job.get("completed_at_utc")
    shots = manifest.get("shots") or job.get("shots")
    confirmed_hardware = bool(manifest.get("confirmed_hardware"))
    simulator = bool(
        backend.get("simulator")
        if backend.get("simulator") is not None
        else job.get("simulator")
    )
    title = title_for_run(run_id)
    description = description_for_run(
        run_id,
        backend_name,
        completed_at_utc,
        job_id,
        circuit_source_text,
    )
    duplicate_artifact_warnings, advisory_duplicate_warnings = _duplicate_hash_warnings(
        run_dir,
        artifact_sha256=artifact_hash,
        preview_sha256=preview_hash,
        result_raw_sha256=result_hash,
    )
    duplicate_warnings = duplicate_artifact_warnings + advisory_duplicate_warnings
    if duplicate_artifact_warnings and not allow_duplicate_artifact:
        raise DuplicateArtifactError(
            "Duplicate canonical artifact detected; aborting mint-prep unless --allow-duplicate-artifact is set.",
            warnings=duplicate_warnings,
        )
    attributes = public_attributes_for_run(
        backend_name=backend_name,
        backend_version=backend_version,
        job_id=job_id,
        run_id=run_id,
        submitted_at_utc=submitted_at_utc,
        completed_at_utc=completed_at_utc,
        shots=shots,
        confirmed_hardware=confirmed_hardware,
        simulator=simulator,
        artifact_filename=artwork_path.name,
        mime_type="image/png",
        artifact_dimensions=dimensions,
        artifact_sha256=artifact_hash,
        source_circuit_sha256=source_hash,
        counts_sha256=counts_hash,
        raw_result_sha256=result_hash,
    )

    metadata = {
        "schema": "quantum-art.mint-metadata.v1",
        "collection": COLLECTION_NAME,
        "project": PROJECT_NAME,
        "title": title,
        "artist": ARTIST_NAME,
        "artist_objkt_profile": ARTIST_OBJKT_PROFILE,
        "description": description,
        "edition_size": EDITION_SIZE,
        "royalty_percentage": ROYALTIES_PERCENT,
        "rights_statement": RIGHTS_STATEMENT,
        "intended_objkt_category": OBJKT_CATEGORY,
        "minting_policy": "Manual only; this repository does not automate wallet or blockchain actions.",
        "artifact_filename": artwork_path.name,
        "mime_type": "image/png",
        "artifact_dimensions": dimensions,
        "artifact_sha256": artifact_hash,
        "preview_filename": preview_path.name,
        "preview_sha256": preview_hash,
        "source_circuit_sha256": source_hash,
        "counts_sha256": counts_hash,
        "result_raw_sha256": result_hash,
        "backend_name": backend_name,
        "backend_version": backend_version,
        "job_id": job_id,
        "submitted_at_utc": submitted_at_utc,
        "completed_at_utc": completed_at_utc,
        "confirmed_hardware": confirmed_hardware,
        "simulator": simulator,
        "run_id": run_id,
        "creation_timestamp_utc": completed_at_utc,
        "attributes": attributes,
        "provenance_summary": {
            "confirmed_hardware": confirmed_hardware,
            "backend_name": backend_name,
            "backend_version": backend_version,
            "job_id": job_id,
            "run_id": run_id,
            "submitted_at_utc": submitted_at_utc,
            "completed_at_utc": completed_at_utc,
            "source_circuit_sha256": source_hash,
            "counts_sha256": counts_hash,
            "result_raw_sha256": result_hash,
            "artifact_sha256": artifact_hash,
        },
        "duplicate_warnings": duplicate_warnings,
        "duplicate_artifact_warnings": duplicate_artifact_warnings,
        "duplicate_artifact_override_used": bool(
            duplicate_artifact_warnings and allow_duplicate_artifact
        ),
    }
    write_archive_json(run_dir, "mint_metadata.json", metadata)
    warning_text = (
        "\n\nDuplicate-artifact warning:\n"
        + "\n".join(f"- {warning}" for warning in duplicate_warnings)
        if duplicate_warnings
        else "\n\nDuplicate-artifact warning: no matching prior artifact, preview, or raw-result hash was found."
    )
    readme = f"""# Manual Minting Notes

This package prepares a manual objkt mint for the `Quantum Art` collection. It does not mint, sign, submit, or automate any blockchain or wallet action.

- Collection: {COLLECTION_NAME}
- Project / series: {PROJECT_NAME}
- Title: {title}
- Artist: {ARTIST_NAME}
- Artist objkt profile: {ARTIST_OBJKT_PROFILE}
- Edition size: {EDITION_SIZE}
- Rights: {RIGHTS_STATEMENT}
- Royalties: {ROYALTIES_PERCENT}%
- Intended objkt category: {OBJKT_CATEGORY}
- Artifact: `{artwork_path.name}`
- MIME type: `image/png`
- Dimensions: {dimensions[0]} x {dimensions[1]} px
- Artifact SHA-256: `{artifact_hash}`
- Preview SHA-256: `{preview_hash}`
- IBM backend: `{backend_name}`
- Backend version: `{backend_version}`
- IBM Runtime job ID: `{job_id}`
- Run ID: `{run_id}`

These are the intended public objkt Attributes for manual minting and historical posterity.

The default Description structure includes the provenance opening, IBM Runtime Job ID, Local Run ID, and the full source circuit text from `circuit_source.txt`.

## Intended public objkt Attributes

{chr(10).join(f"- {item['name']}: `{item['value']}`" for item in attributes)}

## Description

{description}

## Manual objkt workflow

1. Open objkt manually using the artist account.
2. Select or create the `Quantum Art` collection as appropriate.
3. Upload `{artwork_path.name}` as the artifact.
4. Use `mint_metadata.json` as the source of title, description, attributes, rights, edition size, royalties, and provenance fields.
5. Verify all displayed metadata against this archive before submitting any transaction.
6. Record any actual on-chain transaction separately after it occurs.

Human input still required before minting: wallet confirmation, final objkt form review, collection selection verification, pricing, listing status, and any transaction confirmation. No on-chain transaction should be claimed unless it actually occurs.
{warning_text}
"""
    write_archive_text(run_dir, "README_MINTING.md", readme)
    refresh_hashes(run_dir)
    update_manifest(
        run_dir,
        status="mint_prep_complete",
        title=title,
        description=description,
        mint_metadata_path=str(run_dir / "mint_metadata.json"),
    )
    return {"metadata": metadata, "metadata_path": run_dir / "mint_metadata.json", "readme_path": run_dir / "README_MINTING.md"}
