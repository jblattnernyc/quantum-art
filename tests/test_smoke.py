from __future__ import annotations

import argparse
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image
from qiskit import qpy
from qiskit.transpiler import CouplingMap, generate_preset_pass_manager

from quantum_art.archive import HARDWARE_MANIFEST_V2, create_run_archive, refresh_hashes, update_manifest
from quantum_art.utils import sha256_file

import quantum_art.hardware as hardware_module
import quantum_art.cli as cli_module
import quantum_art.metadata as metadata_module
from quantum_art.circuit_factory import build_circuit, generate_seed_record
from quantum_art.hardware import backend_selection_record, extract_sampler_bitstrings
from quantum_art.metadata import DuplicateArtifactError, prepare_mint
from quantum_art.render import build_artwork
from quantum_art.utils import package_versions, read_json, write_json


class SmokeTests(unittest.TestCase):
    def _patch_runs_dir(self, runs_dir: Path) -> None:
        original_runs_dir = metadata_module.RUNS_DIR
        metadata_module.RUNS_DIR = runs_dir
        self.addCleanup(setattr, metadata_module, "RUNS_DIR", original_runs_dir)

    def _write_confirmed_run(
        self,
        run_dir: Path,
        *,
        run_id: str,
        artwork_color: tuple[int, int, int] = (8, 12, 16),
        preview_color: tuple[int, int, int] = (8, 12, 16),
        result_payload: dict[str, object] | None = None,
        circuit_source_text: str = "q_0: ┤ H ├\nmeas: 1/═╩═",
    ) -> None:
        run_dir.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (3000, 3000), artwork_color).save(run_dir / "artwork.png")
        Image.new("RGB", (1000, 1000), preview_color).save(run_dir / "artwork_preview.png")
        write_json(
            run_dir / "manifest.json",
            {
                "run_id": run_id,
                "confirmed_hardware": True,
                "shots": 1024,
            },
        )
        write_json(
            run_dir / "backend.json",
            {
                "backend_name": "ibm_fez",
                "backend_version": "1.3.37",
                "simulator": False,
            },
        )
        write_json(
            run_dir / "job.json",
            {
                "job_id": "job-123",
                "submitted_at_utc": "2026-04-08T04:16:21Z",
                "completed_at_utc": "2026-04-08T04:16:29Z",
                "shots": 1024,
                "simulator": False,
            },
        )
        write_json(run_dir / "counts.json", {"counts": {"00000": 5}, "shots": 1024})
        write_json(
            run_dir / "result_raw.json",
            result_payload or {"result_class": "PrimitiveResult", "value": 1},
        )
        (run_dir / "circuit_source.qasm").write_text("OPENQASM 2.0;\n", encoding="utf-8")
        (run_dir / "circuit_source.txt").write_text(circuit_source_text, encoding="utf-8")

        write_json(run_dir / "seed.json", {"seed": 1})
        (run_dir / "circuit_isa.txt").write_text("fixture ISA circuit", encoding="utf-8")
        job = read_json(run_dir / "job.json")
        job["backend_name"] = "ibm_fez"
        write_json(run_dir / "job.json", job)
        counts_hash = sha256_file(run_dir / "counts.json")
        artifact_hash = sha256_file(run_dir / "artwork.png")
        preview_hash = sha256_file(run_dir / "artwork_preview.png")
        write_json(run_dir / "provenance.json", {
            **job, "backend_simulator": False, "confirmed_hardware": True, "run_id": run_id,
            "counts_sha256": counts_hash, "result_raw_sha256": sha256_file(run_dir / "result_raw.json"),
        })
        write_json(run_dir / "render_spec.json", {
            "counts_file_sha256": counts_hash, "canonical_artifact": {"sha256": artifact_hash},
            "preview_artifact": {"sha256": preview_hash},
        })
        update_manifest(run_dir, **job, artwork_sha256=artifact_hash, preview_sha256=preview_hash)
        refresh_hashes(run_dir)

    def test_mint_evidence_errors_precede_publication(self):
        for file, field, value, message in [
            ("job.json", "simulator", None, "simulator=false"),
            ("backend.json", "backend_name", "other", "backend_name disagrees"),
            ("provenance.json", "job_id", "other", "job_id disagrees"),
            ("counts.json", "shots", 1, "counts.json SHA-256"),
        ]:
            with self.subTest(file=file, field=field), tempfile.TemporaryDirectory() as tmp:
                run = Path(tmp)
                self._write_confirmed_run(run, run_id="example")
                payload = read_json(run / file)
                payload[field] = value
                write_json(run / file, payload)
                before = {p: p.read_bytes() for p in run.iterdir()}
                with self.assertRaisesRegex(ValueError, message):
                    prepare_mint(run)
                self.assertEqual(before, {p: p.read_bytes() for p in run.iterdir()})

    def test_mint_requires_seed_and_isa_evidence(self):
        for name in ("seed.json", "circuit_isa.txt"):
            for failure in ("missing entry", "missing file", "missing both", "altered file"):
                with self.subTest(name=name, failure=failure), tempfile.TemporaryDirectory() as tmp:
                    run = Path(tmp)
                    self._write_confirmed_run(run, run_id="example")
                    manifest = read_json(run / "manifest.json")
                    if failure in ("missing entry", "missing both"):
                        del manifest["artifact_hashes"][name]
                        write_json(run / "manifest.json", manifest)
                    if failure in ("missing file", "missing both"):
                        (run / name).unlink()
                    if failure == "altered file":
                        (run / name).write_bytes(b"changed")
                    before = {p: p.read_bytes() for p in run.iterdir()}
                    with self.assertRaisesRegex((FileNotFoundError, ValueError), name):
                        prepare_mint(run)
                    self.assertEqual(before, {p: p.read_bytes() for p in run.iterdir()})

    def test_v2_mint_requires_qpy_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            self._write_confirmed_run(run, run_id="example")
            update_manifest(run, schema=HARDWARE_MANIFEST_V2)
            with self.assertRaisesRegex(ValueError, "missing SHA-256 for circuit_isa.qpy"):
                prepare_mint(run)
            self.assertFalse((run / "mint_metadata.json").exists())

    def test_timeout_and_recovery_use_single_submission(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            def patch(name, **kwargs):
                return stack.enter_context(mock.patch.object(hardware_module, name, **kwargs))

            run, run_id = create_run_archive("hardware", runs_dir=Path(tmp))
            patch("create_run_archive", return_value=(run, run_id))
            service = patch("load_service").return_value
            backend = SimpleNamespace(name="test_qpu")
            patch("candidate_backends", return_value=[backend, backend])
            patch("backend_metadata", return_value={"backend_name": backend.name, "simulator": False})
            manager = generate_preset_pass_manager(
                optimization_level=1, coupling_map=CouplingMap.from_line(3),
                basis_gates=["sx", "rz", "cx", "x"], initial_layout=[2, 1], seed_transpiler=5,
            )
            patch("generate_preset_pass_manager", return_value=manager)
            sampler = patch("SamplerV2").return_value
            job = sampler.run.return_value
            def check_submission(circuits, *, shots):
                (submitted,) = circuits
                archive = run / "circuit_isa.qpy"
                manifest = read_json(run / "manifest.json")
                self.assertEqual(manifest["artifact_hashes"][archive.name], sha256_file(archive))
                with archive.open("rb") as stream:
                    (restored,) = qpy.load(stream)
                self.assertEqual(restored, submitted)
                self.assertEqual(restored.num_qubits, 3)
                self.assertEqual(restored.layout.initial_index_layout(), submitted.layout.initial_index_layout())
                self.assertEqual(restored.layout.final_index_layout(), submitted.layout.final_index_layout())
                for saved, sent in zip(restored.data, submitted.data, strict=True):
                    self.assertEqual(saved.operation.name, sent.operation.name)
                    self.assertEqual(saved.operation.params, sent.operation.params)
                    self.assertEqual([restored.find_bit(q).index for q in saved.qubits],
                                     [submitted.find_bit(q).index for q in sent.qubits])
                    self.assertEqual([restored.find_bit(c).index for c in saved.clbits],
                                     [submitted.find_bit(c).index for c in sent.clbits])
                return job

            sampler.run.side_effect = check_submission
            job.job_id.return_value = "test-job"
            job.backend.return_value = backend
            job.status.return_value = "RUNNING"
            job.result.side_effect = TimeoutError()
            with self.assertRaisesRegex(RuntimeError, "test-job"):
                hardware_module.run_hardware(qubits=2, depth=1, shots=4, timeout=0)
            submission = read_json(run / "job.json")
            self.assertEqual(submission["job_id"], "test-job")
            self.assertEqual(submission["backend_name"], backend.name)
            manifest = read_json(run / "manifest.json")
            self.assertEqual(manifest["status"], "hardware_recovery_needed")
            self.assertEqual(manifest["last_failure"]["error_type"], "TimeoutError")
            qpy_path = run / "circuit_isa.qpy"
            original = qpy_path.read_bytes()
            qpy_path.write_bytes(b"altered")
            with self.assertRaisesRegex(ValueError, "circuit_isa.qpy SHA-256"):
                hardware_module.recover_hardware(run)
            service.job.assert_not_called()
            qpy_path.write_bytes(original)
            service.job.return_value = job
            job.result.side_effect = None
            register = SimpleNamespace(get_counts=lambda: {"00": 4})
            job.result.return_value = [SimpleNamespace(data=SimpleNamespace(meas=register))]
            job.status.return_value = "DONE"
            job.metrics.return_value = {"timestamps": {"finished": "2026-12-10T18:01:00Z"}}
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli_module.main(["recover", str(run)]), 0)
            service.job.assert_called_once_with("test-job")
            sampler.run.assert_called_once()
            completed = read_json(run / "job.json")
            self.assertEqual(completed["submitted_at_utc"], submission["submitted_at_utc"])
            self.assertEqual(completed["completed_at_utc"], "2026-12-10T18:01:00Z")
            self.assertTrue(read_json(run / "manifest.json")["confirmed_hardware"])
            with self.assertRaisesRegex(ValueError, "unconfirmed"):
                hardware_module.recover_hardware(run)

    def test_seeded_circuit_has_expected_registers(self) -> None:
        seed = generate_seed_record("test-run", qubits=5, depth=2)
        circuit = build_circuit(seed)
        self.assertEqual(circuit.num_qubits, 5)
        self.assertEqual(circuit.num_clbits, 5)
        self.assertIn("meas", [register.name for register in circuit.cregs])

    def test_render_is_deterministic_for_counts(self) -> None:
        counts = {"00000": 10, "11111": 4, "00101": 2}
        first, first_spec = build_artwork(counts, size=300)
        second, second_spec = build_artwork(counts, size=300)
        self.assertEqual(first.tobytes(), second.tobytes())
        self.assertEqual(first_spec["counts_mapping_sha256"], second_spec["counts_mapping_sha256"])
        self.assertEqual(first.mode, "RGB")

    def test_json_round_trip_and_versions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            write_json(path, {"name": "Quantum Art"})
            self.assertEqual(read_json(path)["name"], "Quantum Art")
        versions = package_versions()
        self.assertEqual(versions["qiskit"], "2.3.1")

    def test_sampler_bitstrings_extraction_is_duck_typed(self) -> None:
        class Register:
            def get_bitstrings(self) -> list[str]:
                return ["00", "11"]

        class Data:
            meas = Register()

        class PubResult:
            data = Data()

        result = [PubResult()]
        self.assertEqual(
            extract_sampler_bitstrings(result),
            {"register": "meas", "bitstrings": ["00", "11"]},
        )

    def test_prepare_mint_uses_provenance_heavy_attributes_and_description(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            self._patch_runs_dir(runs_dir)
            run_dir = runs_dir / "current"
            circuit_source_text = "q_0: ┤ H ├\nmeas: 1/═╩═"
            self._write_confirmed_run(
                run_dir,
                run_id="2026-04-08T04-16-04Z_5c71e74a",
                circuit_source_text=circuit_source_text,
            )

            result = prepare_mint(run_dir)
            metadata = result["metadata"]
            attributes = metadata["attributes"]

            self.assertEqual(
                [item["name"] for item in attributes],
                [
                    "Backend",
                    "Backend Version",
                    "IBM Runtime Job ID",
                    "Run ID",
                    "Submitted UTC",
                    "Completed UTC",
                    "Shots",
                    "Confirmed Hardware",
                    "Simulator",
                    "Artifact Filename",
                    "MIME Type",
                    "Artifact Dimensions",
                    "Artifact SHA-256",
                    "Source Circuit SHA-256",
                    "Counts SHA-256",
                    "Raw Result SHA-256",
                ],
            )
            self.assertEqual(attributes[11]["value"], "3000 x 3000 px")
            self.assertEqual(metadata["duplicate_warnings"], [])
            self.assertEqual(metadata["duplicate_artifact_warnings"], [])
            self.assertFalse(metadata["duplicate_artifact_override_used"])
            self.assertEqual(metadata["artist"], "AI Universe")
            self.assertEqual(metadata["artist_objkt_profile"], "https://objkt.com/@aiuniverse")
            self.assertEqual(
                metadata["description"],
                "Part of the Quantum Art collection, this 1/1 computational artwork derives from "
                "a confirmed run on real IBM quantum hardware (ibm_fez) completed on 2026-04-08 UTC.\n\n"
                "IBM Runtime Job ID: job-123\n"
                "Local Run ID: 2026-04-08T04-16-04Z_5c71e74a\n\n"
                "The source circuit is preserved here as score and trace of the event:\n\n"
                f"{circuit_source_text}",
            )

    def test_prepare_mint_readme_documents_public_attributes_and_description_structure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            self._patch_runs_dir(runs_dir)
            run_dir = runs_dir / "current"
            self._write_confirmed_run(run_dir, run_id="2026-04-08T04-16-04Z_5c71e74a")

            result = prepare_mint(run_dir)
            metadata = result["metadata"]
            readme_text = result["readme_path"].read_text(encoding="utf-8")

            self.assertIn(
                "These are the intended public objkt Attributes for manual minting and historical posterity.",
                readme_text,
            )
            self.assertIn(
                "The default Description structure includes the provenance opening, IBM Runtime Job ID, "
                "Local Run ID, and the full source circuit text from `circuit_source.txt`.",
                readme_text,
            )
            self.assertIn("## Intended public objkt Attributes", readme_text)
            self.assertIn("- Backend: `ibm_fez`", readme_text)
            self.assertIn("- Artifact Dimensions: `3000 x 3000 px`", readme_text)
            self.assertIn("- Artist: AI Universe", readme_text)
            self.assertIn("- Artist objkt profile: https://objkt.com/@aiuniverse", readme_text)
            self.assertIn(
                f"- Raw Result SHA-256: `{metadata['result_raw_sha256']}`",
                readme_text,
            )
            self.assertIn(metadata["description"], readme_text)

    def test_prepare_mint_aborts_on_duplicate_canonical_artifact_hash_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            self._patch_runs_dir(runs_dir)
            current_run = runs_dir / "current"
            prior_run = runs_dir / "prior"
            self._write_confirmed_run(current_run, run_id="2026-04-09T04-29-09Z_d30fc5ee")
            self._write_confirmed_run(prior_run, run_id="2026-04-08T04-16-04Z_5c71e74a")

            with self.assertRaises(DuplicateArtifactError) as context:
                prepare_mint(current_run)

            self.assertIn("Duplicate canonical artifact detected", str(context.exception))
            self.assertTrue(
                any(
                    "Exact duplicate canonical artifact hash matched prior run" in warning
                    for warning in context.exception.warnings
                )
            )
            self.assertFalse((current_run / "mint_metadata.json").exists())

    def test_prepare_mint_allows_duplicate_canonical_artifact_with_explicit_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            self._patch_runs_dir(runs_dir)
            current_run = runs_dir / "current"
            prior_run = runs_dir / "prior"
            self._write_confirmed_run(current_run, run_id="2026-04-09T04-29-09Z_d30fc5ee")
            self._write_confirmed_run(prior_run, run_id="2026-04-08T04-16-04Z_5c71e74a")

            result = prepare_mint(current_run, allow_duplicate_artifact=True)

            self.assertTrue(result["metadata"]["duplicate_artifact_override_used"])
            self.assertTrue(result["metadata"]["duplicate_artifact_warnings"])
            self.assertTrue(
                any(
                    "Exact duplicate canonical artifact hash matched prior run" in warning
                    for warning in result["metadata"]["duplicate_artifact_warnings"]
                )
            )

    def test_prepare_mint_warns_on_duplicate_preview_and_raw_result_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            self._patch_runs_dir(runs_dir)
            current_run = runs_dir / "current"
            prior_run = runs_dir / "prior"
            shared_result = {"result_class": "PrimitiveResult", "value": 7}
            self._write_confirmed_run(
                current_run,
                run_id="2026-04-09T04-29-09Z_d30fc5ee",
                artwork_color=(8, 12, 16),
                preview_color=(120, 100, 80),
                result_payload=shared_result,
            )
            self._write_confirmed_run(
                prior_run,
                run_id="2026-04-08T04-16-04Z_5c71e74a",
                artwork_color=(16, 20, 24),
                preview_color=(120, 100, 80),
                result_payload=shared_result,
            )

            result = prepare_mint(current_run)
            warnings = result["metadata"]["duplicate_warnings"]

            self.assertEqual(result["metadata"]["duplicate_artifact_warnings"], [])
            self.assertTrue(
                any("Preview artifact hash matched prior run" in warning for warning in warnings)
            )
            self.assertTrue(
                any("Raw result hash matched prior run" in warning for warning in warnings)
            )

    def test_command_all_prints_backend_job_preview_readme_and_duplicate_warnings(self) -> None:
        args = argparse.Namespace(
            qubits=5,
            depth=4,
            shots=1024,
            timeout=7200.0,
            size=3000,
            preview_size=1000,
            allow_duplicate_artifact=False,
        )
        fake_mint = {
            "metadata": {
                "title": "Quantum Art — 2026-04-09 — d30fc5ee",
                "description": "Description",
                "duplicate_warnings": ["Raw result hash matched prior run 2026-04-08T04-16-04Z_5c71e74a"],
            },
            "metadata_path": Path("/tmp/mint_metadata.json"),
            "readme_path": Path("/tmp/README_MINTING.md"),
        }

        with (
            mock.patch.object(cli_module, "run_simulation", return_value={"run_dir": Path("/tmp/sim-run")}),
            mock.patch.object(
                cli_module,
                "run_hardware",
                return_value={
                    "run_dir": Path("/tmp/hw-run"),
                    "backend_name": "ibm_fez",
                    "job_id": "job-123",
                },
            ),
            mock.patch.object(
                cli_module,
                "render_run",
                return_value={
                    "artwork_path": Path("/tmp/artwork.png"),
                    "preview_path": Path("/tmp/artwork_preview.png"),
                },
            ),
            mock.patch.object(cli_module, "prepare_mint", return_value=fake_mint),
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = cli_module.command_all(args)

        text = output.getvalue()
        self.assertEqual(exit_code, 0)
        self.assertIn("backend_name: ibm_fez", text)
        self.assertIn("job_id: job-123", text)
        self.assertIn("preview_path: /tmp/artwork_preview.png", text)
        self.assertIn("mint_readme_path: /tmp/README_MINTING.md", text)
        self.assertIn("duplicate_warning: Raw result hash matched prior run", text)

    def test_command_mint_prep_prints_duplicate_abort_reason(self) -> None:
        args = argparse.Namespace(run_dir="/tmp/hw-run", allow_duplicate_artifact=False)
        with (
            mock.patch.object(cli_module, "_resolve_run_dir", return_value=Path("/tmp/hw-run")),
            mock.patch.object(
                cli_module,
                "prepare_mint",
                side_effect=DuplicateArtifactError(
                    "Duplicate canonical artifact detected; aborting mint-prep unless --allow-duplicate-artifact is set.",
                    warnings=["Exact duplicate canonical artifact hash matched prior run 2026-04-08T04-16-04Z_5c71e74a"],
                ),
            ),
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = cli_module.command_mint_prep(args)

        text = output.getvalue()
        self.assertEqual(exit_code, 1)
        self.assertIn("duplicate_warning: Exact duplicate canonical artifact hash matched prior run", text)
        self.assertIn("duplicate_abort_reason: Duplicate canonical artifact detected", text)

    def test_backend_selection_record_includes_candidates_and_attempt_history(self) -> None:
        class FakeStatus:
            def __init__(self, pending_jobs: int, operational: bool) -> None:
                self.pending_jobs = pending_jobs
                self.operational = operational

            def to_dict(self) -> dict[str, object]:
                return {
                    "pending_jobs": self.pending_jobs,
                    "operational": self.operational,
                }

        class FakeConfiguration:
            def __init__(self, backend_name: str, backend_version: str, n_qubits: int) -> None:
                self.backend_name = backend_name
                self.backend_version = backend_version
                self.n_qubits = n_qubits

            def to_dict(self) -> dict[str, object]:
                return {
                    "backend_name": self.backend_name,
                    "backend_version": self.backend_version,
                    "n_qubits": self.n_qubits,
                    "simulator": False,
                }

        class FakeBackend:
            def __init__(
                self,
                *,
                name: str,
                backend_version: str,
                num_qubits: int,
                pending_jobs: int,
                operational: bool = True,
            ) -> None:
                self.name = name
                self.backend_version = backend_version
                self.num_qubits = num_qubits
                self._status = FakeStatus(pending_jobs=pending_jobs, operational=operational)
                self._configuration = FakeConfiguration(name, backend_version, num_qubits)

            def status(self) -> FakeStatus:
                return self._status

            def configuration(self) -> FakeConfiguration:
                return self._configuration

        record = backend_selection_record(
            [
                FakeBackend(name="ibm_fez", backend_version="1.3.37", num_qubits=156, pending_jobs=0),
                FakeBackend(name="ibm_kingston", backend_version="1.3.12", num_qubits=156, pending_jobs=1),
            ],
            min_qubits=5,
            selected_backend_name="ibm_fez",
            attempted_backends=["ibm_fez"],
        )

        self.assertEqual(record["schema"], "quantum-art.backend-selection.v1")
        self.assertEqual(record["minimum_required_qubits"], 5)
        self.assertEqual(record["selected_backend_name"], "ibm_fez")
        self.assertEqual(record["attempted_backends"], ["ibm_fez"])
        self.assertEqual(record["candidates"][0]["backend_name"], "ibm_fez")
        self.assertEqual(record["candidates"][0]["pending_jobs"], 0)
        self.assertEqual(record["candidates"][1]["backend_version"], "1.3.12")
