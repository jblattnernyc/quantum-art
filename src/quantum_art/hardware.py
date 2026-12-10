"""IBM Runtime hardware execution."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from qiskit import qpy
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2

from .archive import (
    archive_lock,
    check_isa_qpy,
    create_run_archive,
    refresh_hashes,
    update_manifest,
    write_archive_json,
    write_archive_text,
)
from .circuit_factory import build_circuit, generate_seed_record, persist_source_circuit
from .config import DEFAULT_DEPTH, DEFAULT_QUBITS, DEFAULT_SHOTS
from .provenance import add_path_summary, base_provenance
from .utils import coerce_jsonable, package_versions, read_json, sha256_file, sha256_json, utc_timestamp


def load_service() -> QiskitRuntimeService:
    """Load the locally saved IBM Runtime account without exposing credentials."""
    return QiskitRuntimeService()


def _backend_status(backend: Any) -> dict[str, Any]:
    try:
        status = backend.status()
        return coerce_jsonable(status.to_dict())
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def _backend_configuration(backend: Any) -> dict[str, Any]:
    config = backend.configuration().to_dict()
    safe_keys = [
        "backend_name",
        "backend_version",
        "n_qubits",
        "basis_gates",
        "local",
        "simulator",
        "conditional",
        "open_pulse",
        "memory",
        "meas_levels",
        "supported_instructions",
        "processor_type",
        "quantum_volume",
        "max_shots",
        "coupling_map",
    ]
    return {key: coerce_jsonable(config.get(key)) for key in safe_keys if key in config}


def backend_metadata(backend: Any) -> dict[str, Any]:
    config = _backend_configuration(backend)
    status = _backend_status(backend)
    simulator = config.get("simulator", getattr(backend, "simulator", None)) is not False
    return {
        "backend_name": getattr(backend, "name", config.get("backend_name")),
        "backend_version": getattr(backend, "backend_version", config.get("backend_version")),
        "num_qubits": getattr(backend, "num_qubits", config.get("n_qubits")),
        "simulator": simulator,
        "hardware": not simulator,
        "status": status,
        "configuration": config,
    }


def is_real_operational_backend(backend: Any, *, min_qubits: int) -> bool:
    metadata = backend_metadata(backend)
    status = metadata.get("status", {})
    return (
        metadata.get("hardware") is True
        and status.get("operational") is True
        and int(metadata.get("num_qubits") or 0) >= min_qubits
    )


def candidate_backends(
    service: QiskitRuntimeService,
    *,
    min_qubits: int,
    limit: int = 3,
) -> list[Any]:
    def backend_filter(backend: Any) -> bool:
        try:
            return is_real_operational_backend(backend, min_qubits=min_qubits)
        except Exception:
            return False

    backends = service.backends(min_num_qubits=min_qubits, filters=backend_filter)

    def sort_key(backend: Any) -> tuple[int, int, str]:
        status = _backend_status(backend)
        return (
            int(status.get("pending_jobs") or 0),
            int(getattr(backend, "num_qubits", 9999) or 9999),
            str(getattr(backend, "name", "")),
        )

    return sorted(backends, key=sort_key)[:limit]


def _backend_selection_candidate(backend: Any) -> dict[str, Any]:
    metadata = backend_metadata(backend)
    status = metadata.get("status", {})
    return {
        "backend_name": metadata.get("backend_name"),
        "backend_version": metadata.get("backend_version"),
        "num_qubits": metadata.get("num_qubits"),
        "simulator": metadata.get("simulator"),
        "operational": status.get("operational"),
        "pending_jobs": status.get("pending_jobs"),
    }


def backend_selection_record(
    candidates: list[Any],
    *,
    min_qubits: int,
    selected_backend_name: str | None = None,
    attempted_backends: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "schema": "quantum-art.backend-selection.v1",
        "recorded_at_utc": utc_timestamp(),
        "minimum_required_qubits": min_qubits,
        "selection_rule": (
            "Candidates are limited to real operational IBM backends with sufficient qubits, "
            "then ordered by pending_jobs ascending, num_qubits ascending, and backend name ascending."
        ),
        "selected_backend_name": selected_backend_name,
        "attempted_backends": attempted_backends or [],
        "candidates": [_backend_selection_candidate(backend) for backend in candidates],
    }


def verify_runtime_environment() -> dict[str, Any]:
    service = load_service()
    backends = candidate_backends(service, min_qubits=DEFAULT_QUBITS, limit=10)
    return {
        "account_loaded": True,
        "visible_real_operational_backends": [
            {
                "name": backend.name,
                "num_qubits": getattr(backend, "num_qubits", None),
                "pending_jobs": _backend_status(backend).get("pending_jobs"),
                "operational": _backend_status(backend).get("operational"),
                "simulator": backend_metadata(backend).get("simulator"),
            }
            for backend in backends
        ],
    }


def extract_sampler_counts(result: Any) -> dict[str, int]:
    for _register_name, register in _sampler_classical_registers(result):
        if hasattr(register, "get_counts"):
            return {str(key): int(value) for key, value in register.get_counts().items()}
    raise RuntimeError("SamplerV2 result did not expose a classical register with counts.")


def extract_sampler_bitstrings(result: Any) -> dict[str, Any] | None:
    for register_name, register in _sampler_classical_registers(result):
        if hasattr(register, "get_bitstrings"):
            return {
                "register": register_name,
                "bitstrings": [str(bitstring) for bitstring in register.get_bitstrings()],
            }
    return None


def _sampler_classical_registers(result: Any) -> list[tuple[str, Any]]:
    pub_result = result[0]
    data = pub_result.data
    registers: list[tuple[str, Any]] = []
    for register_name in ("meas", "c"):
        register = getattr(data, register_name, None)
        if register is not None:
            registers.append((register_name, register))
    if hasattr(data, "items"):
        for name, register in data.items():
            if not any(register is existing_register for _existing_name, existing_register in registers):
                registers.append((str(name), register))
    return registers


def _job_id(job: Any) -> str:
    job_id = getattr(job, "job_id", None)
    value = job_id() if callable(job_id) else job_id
    if not isinstance(value, str) or not value.strip() or value == "unknown":
        raise ValueError("IBM Runtime did not supply a job ID.")
    return value


def _job_status(job: Any) -> str:
    try:
        return str(job.status())
    except Exception as exc:
        return f"status_unavailable: {type(exc).__name__}: {exc}"


def _raw_result_summary(result: Any) -> dict[str, Any]:
    pub_results: list[Any] = []
    try:
        for item in result:
            pub_results.append(coerce_jsonable(item))
    except TypeError:
        pub_results = [repr(result)]
    return {
        "result_class": type(result).__name__,
        "repr": repr(result),
        "metadata": coerce_jsonable(getattr(result, "metadata", None)),
        "pub_results": pub_results,
    }


def run_hardware(
    *,
    qubits: int = DEFAULT_QUBITS,
    depth: int = DEFAULT_DEPTH,
    shots: int = DEFAULT_SHOTS,
    timeout: float | None = 7200.0,
) -> dict[str, Any]:
    run_dir, run_id = create_run_archive("hardware")
    seed = generate_seed_record(run_id, qubits=qubits, depth=depth)
    circuit = build_circuit(seed)
    persist_source_circuit(run_dir, seed, circuit)

    service = load_service()
    candidates = candidate_backends(service, min_qubits=qubits, limit=3)
    attempted_backends: list[str] = []
    write_archive_json(
        run_dir,
        "backend_selection.json",
        backend_selection_record(candidates, min_qubits=qubits),
    )
    if not candidates:
        failure = {
            "failed_at_utc": utc_timestamp(),
            "error": f"No real operational IBM backend with at least {qubits} qubits was available.",
        }
        write_archive_json(run_dir, "job.json", failure)
        update_manifest(run_dir, status="hardware_failed", confirmed_hardware=False)
        refresh_hashes(run_dir)
        raise RuntimeError(failure["error"])

    failures: list[dict[str, Any]] = []
    for backend in candidates:
        metadata = backend_metadata(backend)
        if metadata["simulator"]:
            raise RuntimeError(f"Refusing to run on simulator backend {metadata['backend_name']}.")

        attempted_backends.append(str(metadata["backend_name"]))
        write_archive_json(
            run_dir,
            "backend_selection.json",
            backend_selection_record(
                candidates,
                min_qubits=qubits,
                selected_backend_name=str(metadata["backend_name"]),
                attempted_backends=attempted_backends,
            ),
        )
        write_archive_json(run_dir, "backend.json", metadata)
        try:
            pass_manager = generate_preset_pass_manager(
                optimization_level=1,
                backend=backend,
                seed_transpiler=seed.seed_int % (2**32),
            )
            isa_circuit = pass_manager.run(circuit)
            write_archive_text(
                run_dir,
                "circuit_isa.txt",
                isa_circuit.draw(output="text", idle_wires=False).single_string(),
            )

        except Exception as exc:
            failure = {
                "backend_name": metadata.get("backend_name"),
                "failed_at_utc": utc_timestamp(),
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
            failures.append(failure)
            write_archive_json(run_dir, "hardware_failures.json", failures)
            update_manifest(
                run_dir,
                status="hardware_retry_after_backend_failure",
                confirmed_hardware=False,
                last_failure=failure,
            )
            continue

        # Once submission begins, a transport failure can leave its outcome unknown.
        # Never try a second backend after crossing this boundary.
        with archive_lock(run_dir):
            try:
                with TemporaryDirectory(dir=run_dir) as staging:
                    staged = Path(staging) / "circuit_isa.qpy"
                    with staged.open("wb") as stream:
                        qpy.dump(isa_circuit, stream)
                    staged.replace(run_dir / staged.name)
                submission_hashes = refresh_hashes(run_dir)
            except Exception as exc:
                update_manifest(run_dir, status="hardware_failed", error_type=type(exc).__name__)
                raise RuntimeError(f"Could not archive the submission circuit in {run_dir}.") from exc
            submitted_at = utc_timestamp()
            try:
                job = SamplerV2(mode=backend).run([isa_circuit], shots=shots)
                job_id = _job_id(job)
            except Exception as exc:
                update_manifest(run_dir, status="submission_unresolved", backend_name=metadata["backend_name"],
                                submitted_at_utc=submitted_at, error_type=type(exc).__name__)
                raise RuntimeError(f"Submission outcome unresolved. Check IBM Runtime for {run_dir}.") from exc
            submission = {
                "backend_name": metadata["backend_name"], "job_id": job_id,
                "submitted_at_utc": submitted_at, "shots": shots, "simulator": False,
            }
            write_archive_json(run_dir, "job.json", submission)
            submission_hashes["job.json"] = sha256_file(run_dir / "job.json")
            update_manifest(
                run_dir, status="hardware_submitted", artifact_hashes=submission_hashes, job_id=job_id,
                backend_name=metadata["backend_name"], submitted_at_utc=submitted_at, shots=shots,
            )
            return _collect_job(run_dir, job, submission, metadata, run_id, timeout)

    write_archive_json(
        run_dir,
        "job.json",
        {
            "failed_at_utc": utc_timestamp(),
            "failures": failures,
            "confirmed_hardware": False,
        },
    )
    refresh_hashes(run_dir)
    update_manifest(run_dir, status="hardware_failed", confirmed_hardware=False)
    raise RuntimeError(f"Hardware run failed; archived failure details in {run_dir}.")


def recover_hardware(run_dir: Path, *, timeout: float | None = 7200.0) -> dict[str, Any]:
    """Retrieve the submitted job by ID and complete its original archive."""
    with archive_lock(run_dir):
        manifest = read_json(run_dir / "manifest.json")
        if manifest.get("confirmed_hardware") or manifest.get("run_kind") != "hardware":
            raise ValueError("Recovery requires an unconfirmed hardware archive.")
        check_isa_qpy(run_dir, manifest)
        submission = read_json(run_dir / "job.json")
        job_id = submission.get("job_id")
        if not job_id or job_id == "unknown":
            raise ValueError("No recoverable IBM job ID in job.json.")
        metadata = read_json(run_dir / "backend.json")
        if submission.get("simulator") is not False or metadata.get("simulator") is not False:
            raise ValueError("Recovery requires explicit non-simulator evidence.")
        for field in ("job_id", "backend_name", "shots", "submitted_at_utc"):
            if field in manifest and manifest[field] != submission.get(field):
                raise ValueError(f"job.json {field} disagrees with manifest.json.")
        for name, digest in manifest.get("artifact_hashes", {}).items():
            # Result files can be incomplete after an interrupted collection.
            if name in {"seed.json", "circuit_source.txt", "circuit_source.qasm", "circuit_isa.txt",
                        "backend.json", "backend_selection.json"} and sha256_file(run_dir / name) != digest:
                raise ValueError(f"{name} SHA-256 mismatch.")
        job = load_service().job(job_id)
        if (_job_id(job) != job_id or job.backend().name != submission["backend_name"]
                or metadata["backend_name"] != submission["backend_name"]):
            raise ValueError("Retrieved job ID or backend disagrees with the archive.")
        return _collect_job(run_dir, job, submission, metadata, manifest["run_id"], timeout)


def _collect_job(run_dir, job, submission, metadata, run_id, timeout):
    try:
        return _archive_job_result(run_dir, job, submission, metadata, run_id, timeout)
    except Exception as exc:
        status = _job_status(job)
        terminal = status.upper() in {"ERROR", "CANCELLED"}
        update_manifest(run_dir, status="hardware_failed" if terminal else "hardware_recovery_needed",
                        last_failure={"error_type": type(exc).__name__, "job_status": status,
                                      "recorded_at_utc": utc_timestamp()})
        raise RuntimeError(f"Collection failed for job {submission['job_id']} ({status}). "
                           f"Submission details preserved in {run_dir}/job.json.") from exc


def _archive_job_result(run_dir, job, submission, metadata, run_id, timeout):
    shots = submission["shots"]
    submitted_at = submission["submitted_at_utc"]
    job_id = submission["job_id"]
    result = job.result(timeout=timeout)
    check_isa_qpy(run_dir, read_json(run_dir / "manifest.json"))
    completed_at = submission.get("completed_at_utc")
    if not completed_at:
        finished = job.metrics().get("timestamps", {}).get("finished")
        if not finished:
            raise ValueError("IBM Runtime has not supplied a completion timestamp.")
        stamp = datetime.fromisoformat(finished)
        if stamp.tzinfo is None:
            raise ValueError("IBM completion timestamp lacks a timezone.")
        completed_at = stamp.astimezone(UTC).isoformat().replace("+00:00", "Z")
    counts = extract_sampler_counts(result)
    if sum(counts.values()) != shots:
        raise ValueError("Result shot count disagrees with job.json")
    bitstrings = extract_sampler_bitstrings(result)
    write_archive_json(
        run_dir,
        "job.json",
        {
            "backend_name": metadata["backend_name"],
            "job_id": job_id,
            "submitted_at_utc": submitted_at,
            "completed_at_utc": completed_at,
            "shots": shots,
            "final_status": _job_status(job),
            "simulator": False,
        },
    )
    write_archive_json(run_dir, "counts.json", {"counts": counts, "shots": shots})
    if bitstrings is not None:
        write_archive_json(
            run_dir,
            "bitstrings.json",
            {
                "schema": "quantum-art.bitstrings.v1",
                "register": bitstrings["register"],
                "shots": shots,
                "bitstrings": bitstrings["bitstrings"],
            },
        )
    write_archive_json(run_dir, "result_raw.json", _raw_result_summary(result))
    provenance = base_provenance(
        run_id,
        run_kind="hardware",
        seed_hash=sha256_json(read_json(run_dir / "seed.json")),
    )
    provenance.update(
        {
            "confirmed_hardware": True,
            "backend_name": metadata["backend_name"],
            "backend_simulator": False,
            "job_id": job_id,
            "submitted_at_utc": submitted_at,
            "completed_at_utc": completed_at,
            "shots": shots,
            "counts_sha256": sha256_file(run_dir / "counts.json"),
            "result_raw_sha256": sha256_file(run_dir / "result_raw.json"),
            "packages": package_versions(),
        }
    )
    if (run_dir / "backend_selection.json").is_file():
        provenance["backend_selection_sha256"] = sha256_file(run_dir / "backend_selection.json")
    if bitstrings is not None:
        provenance["bitstrings_sha256"] = sha256_file(run_dir / "bitstrings.json")
    write_archive_json(run_dir, "provenance.json", add_path_summary(provenance, run_dir))
    refresh_hashes(run_dir)
    update_manifest(
        run_dir,
        status="confirmed_hardware_complete",
        confirmed_hardware=True,
        simulator=False,
        backend_name=metadata["backend_name"],
        backend_version=metadata.get("backend_version"),
        job_id=job_id,
        submitted_at_utc=submitted_at,
        shots=shots,
        completed_at_utc=completed_at,
    )
    return {
        "run_dir": run_dir,
        "run_id": run_id,
        "backend_name": metadata["backend_name"],
        "job_id": job_id,
        "counts": counts,
    }


def confirmed_manifest(run_dir: Path) -> dict[str, Any]:
    manifest = read_json(run_dir / "manifest.json")
    if manifest.get("confirmed_hardware") is not True:
        raise ValueError(f"{run_dir} is not a confirmed hardware run.")
    check_isa_qpy(run_dir, manifest)
    return manifest
