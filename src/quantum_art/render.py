"""Deterministic rendering from archived measurement counts."""

from __future__ import annotations

import colorsys
import hashlib
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image, ImageDraw

from .archive import archive_lock, check_archived_hashes, update_manifest, write_archive_json
from .config import DEFAULT_PREVIEW_SIZE, DEFAULT_RENDER_SIZE
from .hardware import confirmed_manifest
from .utils import read_json, sha256_file, utc_timestamp


def _blend(base: tuple[int, int, int], color: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    alpha = max(0.0, min(1.0, alpha))
    return tuple(int(base[index] * (1.0 - alpha) + color[index] * alpha) for index in range(3))


def _palette_color(index: int, bitstring: str, palette_seed: int) -> tuple[int, int, int]:
    hamming = bitstring.count("1")
    hue = ((palette_seed % 360) / 360.0 + (index * 0.037) + (hamming * 0.071)) % 1.0
    saturation = 0.55 + 0.25 * ((hamming % 3) / 2.0)
    value = 0.72 + 0.2 * ((index % 5) / 4.0)
    rgb = colorsys.hsv_to_rgb(hue, saturation, value)
    return tuple(int(channel * 255) for channel in rgb)


def _all_bitstrings(width: int) -> list[str]:
    return [format(index, f"0{width}b") for index in range(2**width)]


def build_artwork(
    counts: dict[str, int],
    *,
    size: int,
) -> tuple[Image.Image, dict[str, Any]]:
    normalized_counts = {str(key): int(value) for key, value in counts.items()}
    bit_width = max(len(key) for key in normalized_counts)
    bitstrings = _all_bitstrings(bit_width)
    total_shots = sum(normalized_counts.values())
    max_count = max(normalized_counts.values()) if normalized_counts else 1
    counts_hash = hashlib.sha256(
        repr(sorted(normalized_counts.items())).encode("utf-8")
    ).hexdigest()
    palette_seed = int(counts_hash[:8], 16)

    background = (8, 12, 16)
    image = Image.new("RGB", (size, size), background)
    draw = ImageDraw.Draw(image)

    grid = math.ceil(math.sqrt(len(bitstrings)))
    margin = int(size * 0.08)
    cell = (size - 2 * margin) / grid

    point_records: list[dict[str, Any]] = []
    for index, bitstring in enumerate(bitstrings):
        row, column = divmod(index, grid)
        center_x = margin + column * cell + cell / 2.0
        center_y = margin + row * cell + cell / 2.0
        count = normalized_counts.get(bitstring, 0)
        frequency = count / total_shots if total_shots else 0.0
        radius = max(2.0, math.sqrt(count / max_count) * cell * 0.38) if count else cell * 0.035
        base_color = _palette_color(index, bitstring, palette_seed)
        fill = _blend(background, base_color, 0.18 + 0.72 * frequency * len(bitstrings))
        outline = _blend(background, base_color, 0.38 + 0.62 * (count / max_count if max_count else 0.0))
        draw.ellipse(
            (
                center_x - radius,
                center_y - radius,
                center_x + radius,
                center_y + radius,
            ),
            fill=fill,
            outline=outline,
            width=max(1, int(size * 0.0018)),
        )
        point_records.append(
            {
                "bitstring": bitstring,
                "count": count,
                "frequency": frequency,
                "center": [round(center_x, 4), round(center_y, 4)],
                "radius": round(radius, 4),
            }
        )

    ranked = [
        record
        for record in sorted(point_records, key=lambda item: (-item["count"], item["bitstring"]))
        if record["count"] > 0
    ]
    for left, right in zip(ranked, ranked[1:]):
        weight = (left["count"] + right["count"]) / (2 * max_count)
        line_color = _blend(background, (220, 232, 244), 0.18 + 0.54 * weight)
        draw.line(
            (tuple(left["center"]), tuple(right["center"])),
            fill=line_color,
            width=max(1, int(size * (0.001 + 0.005 * weight))),
        )

    spec = {
        "schema": "quantum-art.render-spec.v1",
        "created_at_utc": utc_timestamp(),
        "image_size_px": size,
        "mode": "RGB",
        "counts_mapping_sha256": counts_hash,
        "bit_width": bit_width,
        "total_shots": total_shots,
        "mapping": {
            "layout": "All possible measured bitstrings are ordered numerically and placed in a square grid.",
            "position": "The integer value of each bitstring determines its grid cell.",
            "area": "The observed count determines disk radius using square-root scaling.",
            "luminance": "Observed relative frequency determines color blending against the background.",
            "path": "Nonzero states are connected in descending observed-count order; line width is count-derived.",
            "palette": "Hue is deterministic from the counts hash, bitstring index, and Hamming weight.",
        },
        "points": point_records,
    }
    return image, spec


def verify_run(run_dir: Path) -> str:
    """Replay the v1 renderer and verify the archived digests without writing to the run."""
    spec = read_json(run_dir / "render_spec.json")
    if spec["schema"] != "quantum-art.render-spec.v1":
        raise ValueError("Unsupported render specification.")
    counts_file = run_dir / "counts.json"
    if sha256_file(counts_file) != spec["counts_file_sha256"]:
        raise ValueError("Archived counts SHA-256 mismatch.")
    artifact = spec["canonical_artifact"]
    size = spec["image_size_px"]
    if artifact["dimensions"] != [size, size] or spec["mode"] != "RGB":
        raise ValueError("Inconsistent canonical image specification.")
    expected = artifact["sha256"]
    archived_png = run_dir / "artwork.png"
    if archived_png.exists() and sha256_file(archived_png) != expected:
        raise ValueError("Archived artwork SHA-256 mismatch.")
    counts = read_json(counts_file)["counts"]
    image, _ = build_artwork(counts, size=size)
    with TemporaryDirectory() as temp_dir:
        replay = Path(temp_dir) / "artwork.png"
        image.save(replay, format="PNG")
        actual = sha256_file(replay)
    if actual != expected:
        raise ValueError(f"Reproduced artwork SHA-256 mismatch: expected {expected}, got {actual}.")
    return actual


def render_run(
    run_dir: Path,
    *,
    size: int = DEFAULT_RENDER_SIZE,
    preview_size: int = DEFAULT_PREVIEW_SIZE,
) -> dict[str, Any]:
    with archive_lock(run_dir):
        manifest = confirmed_manifest(run_dir)
        names = ("artwork.png", "render_spec.json", "artwork_preview.png")
        recorded = manifest.get("artifact_hashes", {})
        finalized = manifest.get("status") in {"artwork_rendered", "mint_prep_complete"}
        # Older renderers could record the output hashes just before updating status.
        legacy_pending = manifest.get("status") == "confirmed_hardware_complete"
        recorded_render = any(name in recorded for name in names)
        if finalized or manifest.get("artwork_sha256") or (recorded_render and not legacy_pending):
            raise FileExistsError("Archived render_spec.json or artwork record exists. Use verify.")
        check_archived_hashes(run_dir, recorded)
        if min(size, preview_size) < 1:
            raise ValueError("Image dimensions must be positive.")

        with TemporaryDirectory(dir=run_dir, prefix=".render-") as temp:
            stage = Path(temp)
            spec = _stage_render(run_dir, stage, size, preview_size)
            # Earlier renderers could stop after writing one or both PNGs. Adopt
            # existing files only when they match this replay of the hardware data.
            for name in names:
                target = run_dir / name
                if target.exists():
                    if name == "render_spec.json":
                        previous = read_json(target)
                        candidate = {**spec, "created_at_utc": previous["created_at_utc"]}
                        if candidate != previous:
                            raise ValueError(f"Interrupted render has a conflicting {name}.")
                        spec = previous
                    elif sha256_file(target) != sha256_file(stage / name):
                        raise ValueError(f"Interrupted render has a conflicting {name}.")
            for name in names:
                target = run_dir / name
                if not target.exists():
                    target.hardlink_to(stage / name)

        artwork_path = run_dir / "artwork.png"
        preview_path = run_dir / "artwork_preview.png"
        hashes = {**recorded, **{name: sha256_file(run_dir / name) for name in names}}
        update_manifest(
            run_dir, status="artwork_rendered", artifact_hashes=hashes,
            artwork_path=str(artwork_path), artwork_sha256=hashes["artwork.png"],
            preview_path=str(preview_path), preview_sha256=hashes["artwork_preview.png"],
        )
        return {"artwork_path": artwork_path, "preview_path": preview_path, "render_spec": spec}


def _stage_render(run_dir: Path, stage: Path, size: int, preview_size: int) -> dict[str, Any]:
    counts_payload = read_json(run_dir / "counts.json")
    counts = counts_payload["counts"]
    image, spec = build_artwork(counts, size=size)
    artwork_path = stage / "artwork.png"
    preview_path = stage / "artwork_preview.png"
    image.save(artwork_path, format="PNG")
    image.resize((preview_size, preview_size), Image.Resampling.LANCZOS).save(preview_path, format="PNG")
    spec.update(
        {
            "counts_file_sha256": sha256_file(run_dir / "counts.json"),
            "canonical_artifact": {
                "filename": artwork_path.name,
                "mime_type": "image/png",
                "dimensions": [size, size],
                "sha256": sha256_file(artwork_path),
            },
            "preview_artifact": {
                "filename": preview_path.name,
                "mime_type": "image/png",
                "dimensions": [preview_size, preview_size],
                "sha256": sha256_file(preview_path),
            },
        }
    )
    write_archive_json(stage, "render_spec.json", spec)
    return spec
