"""Seeded quantum circuit generation."""

from __future__ import annotations

import hashlib
import math
import random
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

import qiskit.qasm2 as qasm2
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister

from .archive import write_archive_json, write_archive_text
from .config import DEFAULT_DEPTH, DEFAULT_QUBITS
from .utils import sha256_json, utc_timestamp


@dataclass(frozen=True)
class SeedRecord:
    run_id: str
    created_at_utc: str
    entropy_hex: str
    time_ns: int
    seed_material_sha256: str
    seed_int: int
    qubits: int
    depth: int

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": "quantum-art.seed.v1",
            "run_id": self.run_id,
            "created_at_utc": self.created_at_utc,
            "entropy_hex": self.entropy_hex,
            "time_ns": self.time_ns,
            "seed_material_sha256": self.seed_material_sha256,
            "seed_int": self.seed_int,
            "qubits": self.qubits,
            "depth": self.depth,
        }


def generate_seed_record(
    run_id: str,
    *,
    qubits: int = DEFAULT_QUBITS,
    depth: int = DEFAULT_DEPTH,
) -> SeedRecord:
    entropy_hex = secrets.token_hex(32)
    time_ns = time.time_ns()
    material = f"{run_id}:{entropy_hex}:{time_ns}:{qubits}:{depth}".encode("utf-8")
    digest = hashlib.sha256(material).hexdigest()
    return SeedRecord(
        run_id=run_id,
        created_at_utc=utc_timestamp(),
        entropy_hex=entropy_hex,
        time_ns=time_ns,
        seed_material_sha256=digest,
        seed_int=int(digest, 16),
        qubits=qubits,
        depth=depth,
    )


def load_seed_record(seed_data: dict[str, object]) -> SeedRecord:
    return SeedRecord(
        run_id=str(seed_data["run_id"]),
        created_at_utc=str(seed_data["created_at_utc"]),
        entropy_hex=str(seed_data["entropy_hex"]),
        time_ns=int(seed_data["time_ns"]),
        seed_material_sha256=str(seed_data["seed_material_sha256"]),
        seed_int=int(seed_data["seed_int"]),
        qubits=int(seed_data["qubits"]),
        depth=int(seed_data["depth"]),
    )


def build_circuit(seed: SeedRecord) -> QuantumCircuit:
    rng = random.Random(seed.seed_int)
    qreg = QuantumRegister(seed.qubits, "q")
    creg = ClassicalRegister(seed.qubits, "meas")
    circuit = QuantumCircuit(qreg, creg, name="quantum_art_source")

    for qubit in range(seed.qubits):
        theta = rng.uniform(0.0, math.pi)
        phi = rng.uniform(0.0, 2.0 * math.pi)
        circuit.ry(theta, qreg[qubit])
        circuit.rz(phi, qreg[qubit])

    for layer in range(seed.depth):
        parity = layer % 2
        for qubit in range(seed.qubits):
            theta = rng.uniform(-math.pi, math.pi)
            phi = rng.uniform(-math.pi, math.pi)
            circuit.rx(theta, qreg[qubit])
            circuit.rz(phi, qreg[qubit])

        start = parity
        for control in range(start, seed.qubits - 1, 2):
            circuit.cx(qreg[control], qreg[control + 1])

        if seed.qubits > 2 and layer % 3 == 2:
            circuit.cx(qreg[seed.qubits - 1], qreg[0])

    circuit.measure(qreg, creg)
    return circuit


def persist_source_circuit(run_dir: Path, seed: SeedRecord, circuit: QuantumCircuit) -> dict[str, str]:
    seed_data = seed.to_dict()
    write_archive_json(run_dir, "seed.json", seed_data)
    write_archive_text(run_dir, "circuit_source.qasm", qasm2.dumps(circuit))
    write_archive_text(run_dir, "circuit_source.txt", circuit.draw(output="text").single_string())
    return {"seed_sha256": sha256_json(seed_data)}

