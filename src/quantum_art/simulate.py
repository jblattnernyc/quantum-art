"""Local Aer simulation for development and preview archives."""

from __future__ import annotations

import os
from typing import Any

from qiskit import transpile

from .archive import create_run_archive, refresh_hashes, update_manifest, write_archive_json
from .circuit_factory import build_circuit, generate_seed_record, persist_source_circuit
from .config import DEFAULT_DEPTH, DEFAULT_QUBITS, DEFAULT_SHOTS
from .provenance import add_path_summary, base_provenance
from .utils import coerce_jsonable, package_versions, utc_timestamp


def run_simulation(
    *,
    qubits: int = DEFAULT_QUBITS,
    depth: int = DEFAULT_DEPTH,
    shots: int = DEFAULT_SHOTS,
) -> dict[str, Any]:
    run_dir, run_id = create_run_archive("simulation")
    seed = generate_seed_record(run_id, qubits=qubits, depth=depth)
    circuit = build_circuit(seed)
    seed_summary = persist_source_circuit(run_dir, seed, circuit)

    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    os.environ.setdefault("KMP_INIT_AT_FORK", "FALSE")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    from qiskit_aer import AerSimulator

    simulator = AerSimulator()
    compiled = transpile(circuit, simulator, seed_transpiler=seed.seed_int % (2**32))
    result = simulator.run(compiled, shots=shots).result()
    counts = {str(key): int(value) for key, value in result.get_counts().items()}

    write_archive_json(
        run_dir,
        "backend.json",
        {
            "backend_name": "AerSimulator",
            "simulator": True,
            "hardware": False,
            "purpose": "simulation-only preview",
        },
    )
    write_archive_json(
        run_dir,
        "job.json",
        {
            "job_type": "local_aer_simulation",
            "submitted_at_utc": utc_timestamp(),
            "completed_at_utc": utc_timestamp(),
            "shots": shots,
            "hardware": False,
        },
    )
    write_archive_json(run_dir, "counts.json", {"counts": counts, "shots": shots})
    write_archive_json(run_dir, "result_raw.json", coerce_jsonable(result.to_dict()))
    provenance = base_provenance(run_id, run_kind="simulation", seed_hash=seed_summary["seed_sha256"])
    provenance.update(
        {
            "confirmed_hardware": False,
            "simulation_only": True,
            "packages": package_versions(),
        }
    )
    write_archive_json(run_dir, "provenance.json", add_path_summary(provenance, run_dir))
    refresh_hashes(run_dir)
    update_manifest(
        run_dir,
        status="simulation_preview_complete",
        confirmed_hardware=False,
        simulator=True,
        shots=shots,
    )
    return {"run_dir": run_dir, "run_id": run_id, "counts": counts}

