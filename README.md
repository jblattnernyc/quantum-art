# Quantum Art

`Quantum Art` is a provenance-first computational art workflow. It generates a seeded quantum circuit, executes the production circuit on a real IBM quantum computer, archives the hardware result and execution provenance, renders a deterministic abstract artwork from the archived measurements, and prepares a manual mint-ready package for objkt on Tezos.

This repository does not mint NFTs, sign wallet transactions, automate browser interaction, or perform blockchain operations.

A fuller operational guide is available at [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md).
Repository-level release history is available at [`CHANGELOG.md`](CHANGELOG.md).

## Environment

The tested platform is Apple Silicon macOS. Use Python 3.13 with the project-local virtual environment. Python 3.13.12 was used for the archived example. The setup below assumes a Homebrew installation of Python 3.13.

## Dependencies

The baseline package set is intentionally small:

```text
qiskit==2.3.1
qiskit-aer==0.17.2
qiskit-ibm-runtime==0.46.1
Pillow
```

The package versions are recorded in each run provenance file.

## Setup

From the project root:

```bash
/opt/homebrew/bin/python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install .
```

The IBM Runtime account is loaded from the local saved account store by `QiskitRuntimeService()`. Credentials are not written to this repository.

If commands are launched from outside the project tree, set the project root explicitly:

```bash
# Run once from the repository root before changing directories.
export QUANTUM_ART_ROOT="$PWD"
```

Run the smoke tests with:

```bash
.venv/bin/python -m unittest discover
```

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

## Make Targets

The repository also provides a `Makefile` as a convenience interface for the standard local workflow:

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

These targets use the project-local `.venv`, preserve `QUANTUM_ART_ROOT`, and apply the required Aer environment variables for simulation commands.
`make test` now reinstalls the local package before running the suite so the validation path reflects the current source tree rather than a stale previously installed wheel.

## CLI

Verify the local environment and Runtime account without exposing credentials:

```bash
.venv/bin/python -m quantum_art.cli init
```

Create a simulation-only preview archive:

```bash
.venv/bin/python -m quantum_art.cli simulate
```

Execute one real IBM hardware run:

```bash
.venv/bin/python -m quantum_art.cli run-hardware
```

Render a confirmed hardware run:

```bash
.venv/bin/python -m quantum_art.cli render runs/<run-id>
```

Prepare the manual objkt mint package:

```bash
.venv/bin/python -m quantum_art.cli mint-prep runs/<run-id>
```

If you must intentionally bypass an exact canonical-artifact duplicate check for archival reasons, use:

```bash
.venv/bin/python -m quantum_art.cli mint-prep --allow-duplicate-artifact runs/<run-id>
```

Run the full sequence:

```bash
.venv/bin/python -m quantum_art.cli all
```

## Archive Format

Each run creates a directory under `runs/` named with a UTC timestamp and short identifier, for example:

```text
runs/2026-04-05T18-42-10Z_ab12cd34/
```

A confirmed production archive contains the source seed, source circuit, transpiled ISA circuit text, backend metadata, job metadata, raw result summary, counts, provenance, render specification, canonical PNG, preview PNG, mint metadata, and manual minting notes. Future hardware runs also write `bitstrings.json` when the Runtime result exposes per-shot bitstrings through the SamplerV2 result container.

Confirmed hardware archives also record `backend_selection.json`, which preserves the candidate set considered for the run, the backend-selection rule, and the attempted backend order.

The run manifest records SHA-256 hashes for important artifacts. Confirmed production runs should be treated as immutable except for additive documentation or checksum verification.

## Circuit Model

Each circuit is unique per run and reproducible from `seed.json`. The seed is derived from strong local entropy and the current time, then persisted immediately. The circuit uses a modest number of qubits and depth, seeded single-qubit rotations, deterministic entangling layers, and a measured classical register named `meas`.

The production path transpiles the source circuit with `generate_preset_pass_manager(...)` for the selected IBM backend. Simulators are explicitly rejected for confirmed hardware production.

## Artwork Model

The canonical artwork is a single square RGB PNG generated deterministically from the archived hardware counts and `render_spec.json`.

The mapping is data-driven:

- all possible measured bitstrings are ordered numerically and placed in a square grid;
- each bitstring's integer value determines its grid position;
- for observed states, radius scales with the square root of the count divided by the largest count, with a two-pixel minimum. Above this minimum, disk area is proportional to count. Unobserved states use a small fixed marker;
- observed relative frequency determines luminance through deterministic color blending;
- nonzero states are connected in descending observed-count order, with line width determined by count;
- the palette is deterministic from the counts hash, bitstring index, and Hamming weight.

The quantum output is therefore not a loose visual theme; it is the source data for the image geometry and visual weight.

## Collection and Metadata Policy

The fixed collection and project name is `Quantum Art`. The artist name is `AI Universe`, with objkt profile `https://objkt.com/@aiuniverse`.

Each work receives a run-specific title using this convention:

```text
Quantum Art — YYYY-MM-DD — <short-run-id>
```

Each work receives a concise controlled-template description identifying it as part of the `Quantum Art` collection and stating that it derives from a confirmed run on real IBM quantum hardware. The description includes the backend name, UTC completion date, and run identifier.

Publication defaults:

- collection: `Quantum Art`
- project / series: `Quantum Art`
- intended objkt category: `Art`
- edition size: `1`
- rights: `No License / All Rights Reserved`
- royalties: `10%`

## Manual Mint-Prep Workflow

`mint-prep` writes:

```text
mint_metadata.json
README_MINTING.md
```

These files are reference materials for a human minting workflow on objkt. They include title, description, provenance-heavy public attributes, artifact filename, MIME type, dimensions, backend name, IBM Runtime job ID, run ID, UTC creation timestamp, and SHA-256 hashes for the artifact, preview, source circuit, counts, and raw result summary.

The workflow now checks prior run archives, not only prior mint-prep metadata. It compares the canonical artifact hash, preview hash, and raw-result hash where available.

An exact canonical artifact hash match aborts `mint-prep` by default. Preview-hash and raw-result-hash matches produce warnings that are printed by the CLI and recorded in `mint_metadata.json`. The exact-artifact abort can be bypassed only with `--allow-duplicate-artifact`.

The public token page is intentionally used as a compact provenance record, not merely as a marketplace listing. Future default public objkt Attributes are generated in this exact order:

1. Backend
2. Backend Version
3. IBM Runtime Job ID
4. Run ID
5. Submitted UTC
6. Completed UTC
7. Shots
8. Confirmed Hardware
9. Simulator
10. Artifact Filename
11. MIME Type
12. Artifact Dimensions
13. Artifact SHA-256
14. Source Circuit SHA-256
15. Counts SHA-256
16. Raw Result SHA-256

Future default descriptions are also provenance-heavy. They begin with a confirmed-hardware provenance paragraph, then list the IBM Runtime Job ID and Local Run ID on separate lines, and then include the full contents of `circuit_source.txt`. The source circuit text may therefore be included intentionally in the public Description as score-like notation, rather than treated as private implementation detail.

## Troubleshooting

On Apple Silicon, use the explicit Python 3.13 interpreter and the project-local virtual environment. Avoid mixing packages from Python 3.14 with this environment.

For a simulation retry with the project's conservative OpenMP settings, run:

```bash
make simulate
```

If `init` cannot load the IBM Runtime account, verify that the account has already been saved locally outside this repository. Do not write tokens or CRNs into tracked files.

If `run-hardware` cannot find a backend, verify IBM service availability and account access. The production command refuses simulators and does not substitute simulation for a failed hardware run.

If an editable install does not add `src/` to `sys.path` from a project path containing spaces, use the regular local wheel install shown in the setup section.
