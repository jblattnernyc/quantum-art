# Quantum Art User Guide

## Purpose

`Quantum Art` is a provenance-first workflow for generating a quantum circuit, executing it on real IBM quantum hardware, archiving the run, rendering a deterministic artwork from the archived hardware result, and preparing a manual mint-prep package for objkt.

This repository does not mint tokens, automate wallet actions, automate browser actions, or submit blockchain transactions.

## System Requirements

- Apple Silicon macOS
- A compatible Python 3.13 interpreter, preferably Python 3.13.12
- A project-local virtual environment at `.venv`
- A locally saved IBM Runtime account available to `QiskitRuntimeService()`

Do not rely on the machine's default `python3` if it resolves to Python 3.14.

## Setup

From the project root:

```bash
/opt/homebrew/bin/python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install .
```

If commands are launched from outside the project tree:

```bash
# Run once from the repository root before changing directories.
export QUANTUM_ART_ROOT="$PWD"
```

Run the smoke tests:

```bash
.venv/bin/python -m unittest discover
```

The repository also includes a `Makefile` for the same local workflow:

```bash
make help
make install
make test
make init
make simulate
make run-hardware
make render RUN_DIR=runs/<run-id>
make mint-prep RUN_DIR=runs/<run-id>
make all
```

`make test` reinstalls the local package before running the suite so the tests exercise the current code, not a stale installed copy.

## Reopen the submitted circuit

New hardware runs use manifest v2. Before submission, the workflow writes the exact transpiled circuit passed to the sampler to `circuit_isa.qpy` and records its SHA-256 in `manifest.json` under `artifact_hashes`. The text drawing in `circuit_isa.txt` remains available for inspection. Historical v1 archives retain their original evidence.

With the project's Qiskit installation, load the archived circuit offline:

```python
from qiskit import qpy

with open("runs/<run-id>/circuit_isa.qpy", "rb") as stream:
    (submitted_circuit,) = qpy.load(stream)
```

## Recover an interrupted IBM job

If result collection stops after IBM accepts a job, the archive retains the job ID, backend and submission time in `job.json`. Retrieve the original job using your saved Runtime account:

```bash
.venv/bin/python -m quantum_art.cli recover runs/<run-id>
```

Recovery checks the returned job ID and backend. A successful collection records IBM's completion timestamp and finalizes the original archive. If the submission outcome is unresolved and the archive lacks a job ID, check your IBM Runtime job history before starting another run.

Use `render` for the first render and `verify` for subsequent checks. After an interruption, repeat the original render command with the same dimensions. The renderer checks existing outputs against a fresh replay and completes matching partial renders. A completed render is protected from replacement. Before generating publication metadata, `mint-prep` checks the hardware records and archived hashes, including the required seed and transpiled circuit files. Investigate any reported discrepancy against the original evidence before publication.

## Verify the archived example offline

From the repository root, after setup, run:

```bash
.venv/bin/python -m pip install Pillow==12.2.0
.venv/bin/python -m quantum_art.cli verify examples/2026-04-15T02-49-07Z_e7d48d8d
```

The example contains the archived measurement counts, v1 render specification, source circuit and job record for 1,024 shots on `ibm_fez`. Verification uses the archived image size and renderer version to reproduce the canonical PNG in a temporary directory. Its expected SHA-256 is `7cbb9349e3be0a562af266c8c411ed93279391174a13e2362b2d00d01ff9a936`. Use `verify` on completed archives as well. It also checks the existing canonical PNG when present. The job record documents hardware execution. The hash comparison verifies the rendering step and requires no IBM account.

## Core Commands

### 1. Verify the environment

```bash
.venv/bin/python -m quantum_art.cli init
```

This verifies:
- the active Python interpreter,
- installed package versions,
- machine architecture,
- IBM Runtime account loading,
- visible real operational IBM backends.

### 2. Create a simulation-only preview

```bash
env KMP_DUPLICATE_LIB_OK=TRUE KMP_INIT_AT_FORK=FALSE OMP_NUM_THREADS=1 .venv/bin/python -m quantum_art.cli simulate
```

This creates a labeled simulation archive for local preview and development. It is not a production run and must not be presented as real hardware.

### 3. Execute one real hardware run

```bash
.venv/bin/python -m quantum_art.cli run-hardware
```

This command:
- generates a seeded source circuit,
- selects an operational non-simulator IBM backend,
- transpiles the circuit for that backend,
- runs it with Runtime `SamplerV2`,
- archives the result and provenance.

It refuses simulators for confirmed production execution.

### 4. Render a confirmed hardware run

```bash
.venv/bin/python -m quantum_art.cli render runs/<run-id>
```

This creates:
- `artwork.png`
- `artwork_preview.png`
- `render_spec.json`

The artwork is deterministic from the archived hardware result.

### 5. Prepare the manual mint package

```bash
.venv/bin/python -m quantum_art.cli mint-prep runs/<run-id>
```

This creates:
- `mint_metadata.json`
- `README_MINTING.md`

These files are for manual publication on objkt only.

If you must intentionally bypass an exact canonical-artifact duplicate check, use:

```bash
.venv/bin/python -m quantum_art.cli mint-prep --allow-duplicate-artifact runs/<run-id>
```

### 6. Run the full workflow

```bash
env KMP_DUPLICATE_LIB_OK=TRUE KMP_INIT_AT_FORK=FALSE OMP_NUM_THREADS=1 .venv/bin/python -m quantum_art.cli all
```

This runs:
1. simulation preview,
2. one real hardware execution,
3. rendering,
4. mint-prep.

Use this command only when you intend to submit a new IBM Runtime hardware job.

On success, the command now prints the selected backend, IBM Runtime job ID, preview path, mint metadata path, minting-notes path, and any duplicate warnings surfaced during mint-prep.

## Output Structure

Each run creates a directory under `runs/`, for example:

```text
runs/2026-04-05T18-42-10Z_ab12cd34/
```

A confirmed production run archive may include:
- `manifest.json`
- `seed.json`
- `circuit_source.qasm`
- `circuit_source.txt`
- `circuit_isa.txt`
- `backend.json`
- `backend_selection.json`
- `job.json`
- `result_raw.json`
- `counts.json`
- `bitstrings.json` when available from the Runtime result
- `provenance.json`
- `render_spec.json`
- `artwork.png`
- `artwork_preview.png`
- `mint_metadata.json`
- `README_MINTING.md`

## Confirmed Hardware Runs

A run should be treated as confirmed hardware only when the archive records:
- a real IBM backend name,
- explicit non-simulator status,
- IBM Runtime job ID,
- submitted and completed UTC timestamps,
- shot count,
- archived measurement results,
- archived provenance and hashes.

Do not treat a simulation archive as a production artwork archive.

## Public Mint-Prep Policy

Future manual objkt mint-prep outputs use the public token page as a compact provenance record.

The default public Attributes are:
1. `Backend`
2. `Backend Version`
3. `IBM Runtime Job ID`
4. `Run ID`
5. `Submitted UTC`
6. `Completed UTC`
7. `Shots`
8. `Confirmed Hardware`
9. `Simulator`
10. `Artifact Filename`
11. `MIME Type`
12. `Artifact Dimensions`
13. `Artifact SHA-256`
14. `Source Circuit SHA-256`
15. `Counts SHA-256`
16. `Raw Result SHA-256`

The default Description structure is:

```text
Part of the Quantum Art collection, this 1/1 computational artwork derives from a confirmed run on real IBM quantum hardware (<backend>) completed on <date> UTC.

IBM Runtime Job ID: <job_id>
Local Run ID: <run_id>

The source circuit is preserved here as score and trace of the event:

<entire contents of circuit_source.txt>
```

The source circuit text is taken from `circuit_source.txt`, not from `circuit_isa.txt` and not from `circuit_source.qasm`.

## Manual objkt Publication

The repository prepares documentation and metadata for manual publication only. A human must still:
- sign into the appropriate objkt account,
- upload the canonical PNG,
- copy the generated metadata into the objkt form,
- verify the collection and royalty settings,
- review the description and public attributes,
- confirm any wallet transaction,
- record any actual on-chain event separately after it occurs.

Do not claim that minting occurred unless an actual on-chain transaction has been completed outside this repository.

## Troubleshooting

### Python version

If a command resolves to Python 3.14, stop and use the explicit Python 3.13 interpreter or `.venv/bin/python`.

### IBM Runtime account

If `init` cannot load the IBM Runtime account, verify that the account was already saved locally on the machine. Do not write tokens or credentials into repository files.

### Aer simulation on macOS

For a simulation retry with the project's conservative OpenMP settings, run:

```bash
make simulate
```

### Duplicate 1/1 prevention

`mint-prep` compares the current run against prior run archives using:
- the canonical artwork hash,
- the preview hash,
- the raw-result hash.

An exact canonical artwork hash match aborts `mint-prep` unless `--allow-duplicate-artifact` is supplied. Preview-hash and raw-result-hash matches produce explicit warnings and are recorded in the generated mint metadata.

### Backend availability

If no suitable real backend is available, wait for availability to improve and rerun `run-hardware`. The program should not substitute simulation for a failed hardware execution.
