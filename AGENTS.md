# AGENTS.md

## Purpose

This repository implements **Quantum Art**, a provenance-first computational art workflow that:

1. generates a unique quantum circuit,
2. executes that circuit on a **real IBM quantum computer**,
3. archives the resulting data and execution provenance,
4. renders a deterministic artwork from the archived hardware results, and
5. prepares a **manual** mint-ready package for publication on objkt.

All agents working in this repository must preserve technical integrity, archival rigor, publication consistency, and security hygiene.

---

## Canonical Project Identity

Use the following public project defaults unless a maintainer explicitly overrides them in project configuration:

- **Collection name:** `Quantum Art`
- **Project / series name:** `Quantum Art`
- **Artist name:** `AI Universe`
- **Artist objkt profile:** `https://objkt.com/@aiuniverse`
- **Collection category on objkt:** `Art`
- **Edition size:** `1`
- **Rights statement:** `No License / All Rights Reserved`
- **Royalties:** `10%`

These values should remain consistent across:
- mint-prep metadata,
- public-facing documentation,
- per-work descriptions,
- archive manifests where relevant.

Do not invent alternate collection names, edition models, rights statements, or royalty values.

---

## Operating Principles

### 1. Provenance first
Every significant output must be traceable to:
- a specific source circuit,
- a specific transpiled circuit,
- a specific IBM hardware job,
- a specific archived result set, and
- a specific renderer configuration.

The artwork is not merely inspired by the run. It must be a documented and reproducible transformation of the archived hardware data.

### 2. Real hardware means real hardware
A successful production run must execute on a **real IBM QPU**, not a simulator. Simulators may be used only for local preview, testing, and development.

### 3. Deterministic rendering
The canonical artwork must be reproducible from archived run data and the saved render specification. Avoid hidden randomness in final rendering.

### 4. Minimal version churn
Do not upgrade or replace core dependencies without a concrete technical reason supported by current official documentation and validated locally on Apple Silicon.

### 5. No secrets in tracked files
Secrets must never be written to tracked files, logs, manifests, test fixtures, or documentation.

### 6. Manual minting only
This repository prepares materials for manual publication. It does not mint tokens, sign blockchain transactions, control wallets, or automate browser actions.

---

## Environment Requirements

### Platform
- Apple Silicon macOS
- Primary target machine: M4 Mac mini

### Python
- The repository must prefer **Python 3.13.12** or another known-good local **Python 3.13** interpreter.
- Do **not** use a bare `python3` if it resolves to an incompatible interpreter for this project.
- Do **not** silently fall back to Python 3.14 if compatibility is uncertain.

### Virtual environment
Use a **project-local** virtual environment at:

```bash
~/Documents/QUANTUM COMPUTING/QUANTUM ART/.venv
```

Always prefer explicit interpreter paths such as:

```bash
.venv/bin/python
.venv/bin/pip
```

For local package installation, prefer the regular project install:

```bash
.venv/bin/pip install .
```

Avoid relying on editable installation unless it has been verified locally. In this repository path, editable installs may fail to add `src/` to `sys.path` because the absolute path contains spaces.

If commands must be launched from outside the project tree, set `QUANTUM_ART_ROOT` to the project root:

```bash
export QUANTUM_ART_ROOT="$HOME/Documents/QUANTUM COMPUTING/QUANTUM ART"
```

### Baseline package versions
Use the known-good baseline unless a documented blocker requires change:

- `qiskit==2.3.1`
- `qiskit-aer==0.17.2`
- `qiskit-ibm-runtime==0.46.1`

Add as few extra dependencies as possible. Prefer the Python standard library and Pillow for rendering.

---

## Repository Expectations

Agents should maintain a structure equivalent to:

```text
QUANTUM ART/
  .gitignore
  AGENTS.md
  README.md
  pyproject.toml
  requirements.txt
  src/quantum_art/
  tests/
  runs/
  exports/
  docs/
```

### File hygiene
- Keep generated run artifacts out of version control unless explicitly directed otherwise.
- Use `.gitignore` to exclude:
  - `.venv/`
  - `__pycache__/`
  - `.DS_Store`
  - `*.egg-info/`
  - generated outputs
  - local scratch files
  - credential artifacts

### Source control boundaries
Agents must not:
- auto-commit,
- auto-push,
- rewrite git history,
- modify unrelated files.

---

## Security and Secret Handling

### Forbidden
Agents must **not**:
- write API keys, tokens, CRNs, wallet secrets, seed phrases, or private keys into tracked files;
- echo sensitive values into shell history, logs, or Markdown files;
- hard-code IBM account credentials;
- embed Tezos wallet credentials anywhere in the repository.

### Required behavior
- Reuse the locally saved IBM Runtime account securely.
- Load credentials from the local environment or saved account store only.
- Redact or hash sensitive account-identifying data if it appears in archived metadata.
- When in doubt, exclude sensitive fields from committed outputs.

---

## IBM Runtime and Hardware Execution Policy

### Account usage
The repository is allowed to use the locally saved IBM Runtime account already configured on the machine. Agents must not overwrite that configuration unless explicitly required and safe.

### Approved execution model
Use current Qiskit Runtime patterns, including:
- `QiskitRuntimeService`
- modern Runtime primitives
- `SamplerV2` for hardware sampling workflows
- appropriate preset pass managers for transpilation

Avoid deprecated execution flows.

### Backend selection
When selecting a backend for a production run:
- require a **real** IBM quantum device,
- reject simulators explicitly,
- prefer operational backends,
- require sufficient qubits for the selected circuit,
- prefer conservative queue and availability conditions where practical.

### Production run confirmation criteria
A run counts as a confirmed production run only if the archive contains, at minimum:
- backend name,
- explicit indication that the backend is not a simulator,
- job ID,
- submission timestamp,
- completion timestamp,
- shot count,
- raw or normalized measurement results,
- relevant backend and job metadata,
- software versions,
- Python interpreter path and version,
- cryptographic hashes of key artifacts.

Do not describe a run as a real-hardware success unless the archived evidence exists.

### Failure policy
If a hardware run fails:
- archive the failed attempt separately,
- preserve the failure details,
- do not render a canonical production artwork from the failed run,
- do not silently substitute simulation.

A simulated output may be kept only as a clearly labeled preview or development artifact.

---

## Circuit Generation Policy

### Goals
The project should generate a circuit that is:
- unique per run,
- reproducible from a saved seed,
- feasible on real hardware,
- artistically motivated but technically conservative.

### Requirements
- Derive the run seed from strong local entropy and current time.
- Persist the seed immediately.
- Use moderate qubit counts and circuit depths suitable for real IBM hardware.
- Persist both:
  - the conceptual/source circuit,
  - the transpiled/ISA circuit.

### Preferred style
Favor structured circuits built from:
- parameterized single-qubit rotations,
- entangling layers,
- seeded parameter generation,
- manageable measurement patterns.

Do not create needlessly deep or fragile circuits merely for novelty.

---

## Simulation Policy

Simulation is permitted for:
- local development,
- smoke testing,
- preview outputs,
- sanity checks.

Simulation is not a substitute for production execution. Simulated outputs must be labeled clearly as simulated.

---

## Archival and Provenance Standards

### Per-run archive
Each run should create its own directory under `runs/`, named using UTC time plus a short identifier, for example:

```text
runs/2026-04-05T18-42-10Z_ab12cd34/
```

### Archive immutability
Treat confirmed production run archives as immutable. Only additive documentation, checksum verification, or similarly non-destructive provenance-preserving updates are allowed after confirmation.

### Expected archive contents
Each production run archive should include, as applicable:
- `manifest.json`
- `seed.json`
- source circuit export
- source circuit text form
- transpiled circuit text form
- `backend.json`
- `job.json`
- `result_raw.json`
- `counts.json`
- `bitstrings.json` when SamplerV2 exposes per-shot bitstrings
- `provenance.json`
- `render_spec.json`
- canonical artwork PNG
- preview artwork PNG
- manual mint-prep metadata
- minting instructions

### Provenance fields
Record at minimum:
- UTC timestamps,
- package versions,
- Python version,
- Python interpreter path,
- machine architecture,
- backend name,
- job identifiers,
- relevant execution metadata,
- SHA-256 hashes of important artifacts.

### Hashing
Use SHA-256 for integrity checks on:
- seed files,
- source circuit exports,
- transpiled circuit exports,
- result payloads,
- per-shot bitstring exports when present,
- rendered artwork,
- mint-prep metadata.

---

## Artwork Policy

### Artwork type
The canonical output must be a **single-image abstract computational artwork** generated deterministically from the archived hardware results of a confirmed IBM quantum run.

### Authentic visualization requirement
The artwork must faithfully visualize the measured quantum output. Acceptable mappings include:
- bitstrings mapped to positions in a grid or radial structure,
- observed frequencies mapped to area, brightness, opacity, line density, or stroke weight,
- circuit-derived structural rules used only if deterministic and documented.

### Prohibited behavior
Do not:
- hand-wave the mapping,
- add arbitrary decorative elements unrelated to the archived data,
- treat the quantum output as a superficial theme,
- introduce uncontrolled randomness into the canonical output.

### Canonical artifact specification
The publication artifact for this repository must be:
- a square PNG,
- MIME type `image/png`,
- full-resolution,
- RGB,
- comfortably below the objkt artifact size limit,
- accompanied by a smaller preview PNG for local review and documentation.

Use no transparency unless it is intentional, documented, and conceptually justified.

### Public/private boundary
Public-facing outputs may include:
- canonical artwork PNG,
- preview PNG,
- mint-prep metadata,
- minting notes,
- concise provenance summary.

Operational/internal outputs may include:
- raw result archives,
- backend and job details,
- interpreter details,
- system validation notes,
- development logs.

---

## Collection, Title, and Description Policy

### Collection identity
Every individual artwork produced by this repository belongs to the **Quantum Art** collection.

### Per-work title policy
Each individual artwork must receive a run-specific title.

The title must:
- be generated per run,
- follow a fixed repository naming convention,
- remain consistent across metadata and documentation.

Approved title patterns include:
- `Quantum Art #0001`
- `Quantum Art — YYYY-MM-DD — <short-run-id>`

Do not generate arbitrary standalone poetic titles disconnected from the series identity.

### Per-work description policy
Each individual artwork must receive a run-specific description.

The description must:
- be generated per run,
- be based on a controlled template rather than unconstrained freewriting,
- identify the work as part of the **Quantum Art** collection,
- state that the work derives from a confirmed run on real IBM quantum hardware,
- remain concise, serious, and contemporary in tone,
- optionally incorporate limited run-specific provenance such as backend name, run identifier, or UTC creation date.

Do not generate hype-driven, inconsistent, or excessively poetic descriptions.

### Collection-level framing
The conceptual framing of the collection should remain stable across works. Per-work metadata may vary only to reflect genuine run-specific differences.

---

## Mint-Prep Policy

### No automation
There is **no NFT minting automation** in this repository.

Agents must not:
- automate wallet actions,
- initiate blockchain transactions,
- claim that minting has occurred unless a real on-chain transaction has in fact been executed outside this repository and recorded separately,
- automate browser interaction with objkt or any wallet tool.

### Collection assumptions
Prepare metadata and documentation suitable for manual publication on objkt.

### Fixed publication settings
Unless explicitly changed by repository maintainers, use:
- collection name: **Quantum Art**
- edition size: **1**
- rights statement: **No License / All Rights Reserved**
- royalties: **10%**
- category: **Art**

### Mint-prep outputs
Prepare:
- machine-readable metadata,
- a clear manual minting guide,
- artifact hash records,
- duplicate-artifact warnings if the same canonical artwork hash has already been prepared.

Future manual objkt mints should use the following provenance-heavy public attribute set on the public token page, in this exact order:
- `Backend`
- `Backend Version`
- `IBM Runtime Job ID`
- `Run ID`
- `Submitted UTC`
- `Completed UTC`
- `Shots`
- `Confirmed Hardware`
- `Simulator`
- `Artifact Filename`
- `MIME Type`
- `Artifact Dimensions`
- `Artifact SHA-256`
- `Source Circuit SHA-256`
- `Counts SHA-256`
- `Raw Result SHA-256`

Future manual objkt mints should use the default Description structure below, populated from archived run data:

```text
Part of the Quantum Art collection, this 1/1 computational artwork derives from a confirmed run on real IBM quantum hardware (<backend>) completed on <date> UTC.

IBM Runtime Job ID: <job_id>
Local Run ID: <run_id>

The source circuit is preserved here as score and trace of the event:

<entire contents of circuit_source.txt>
```

Use the source text from `circuit_source.txt`, not `circuit_isa.txt` and not `circuit_source.qasm`.

### Duplicate-work prevention
Agents must check for potential duplication by comparing, where possible:
- canonical artwork hash,
- preview hash,
- result hash,
- prior mint-prep records.

A 1/1 workflow must not quietly prepare the same canonical artifact twice.

### Human-authored overrides
Human-authored curatorial text may override generated public-facing text, but must not alter technical provenance fields, archive hashes, or execution facts.

---

## Coding Standards

### General
- Prefer clear, modular Python.
- Use `pathlib` for filesystem operations.
- Use UTF-8 for text files.
- Use JSON for manifests and machine-readable metadata.
- Keep modules focused.
- Write docstrings where they improve maintainability.

### CLI
Use a standard, explicit command-line interface with well-scoped commands for:
- environment verification,
- simulation,
- hardware execution,
- rendering,
- mint-prep generation.

### Error handling
Fail clearly when:
- no suitable Python 3.13 interpreter is available,
- the IBM Runtime account cannot be loaded,
- a backend is a simulator,
- a production run does not complete,
- required archive artifacts cannot be written.

Do not mask production failures with success messages.

---

## Testing Standards

### Minimum requirements
Maintain at least one smoke test that exercises a non-network path, such as:
- package import,
- seed generation,
- archive creation,
- deterministic render behavior from fixture data.

Use the standard smoke-test command:

```bash
.venv/bin/python -m unittest discover
```

### Validation workflow
Before considering repository work complete, agents should validate:
1. environment initialization,
2. local simulation path,
3. rendering path,
4. archive generation,
5. production hardware path when authorized and feasible.

Keep tests lightweight and avoid unnecessary network dependence except where real hardware execution is explicitly required.

---

## Documentation Standards

The root `README.md` should explain:
- the project purpose,
- environment assumptions,
- why Python 3.13 is required,
- setup steps,
- CLI usage,
- archive structure,
- provenance model,
- deterministic artwork mapping,
- collection identity,
- title policy,
- per-work description policy,
- manual mint-prep workflow,
- troubleshooting notes for Apple Silicon, Qiskit, and IBM Runtime access.

Keep documentation factual and operational. Avoid vague marketing language.

### Public-facing language standard
Generated public-facing text should be:
- concise,
- formal,
- serious,
- contemporary-art oriented,
- free of startup hype,
- free of unverifiable claims.

---

## Change Management

Before changing any of the following, document the reason clearly:
- Python version policy,
- Qiskit package versions,
- hardware execution model,
- artwork mapping model,
- archive schema,
- collection identity defaults,
- title or description policy,
- mint-prep metadata schema.

For substantial changes, update:
- code,
- tests,
- README,
- archive/provenance logic,
- any relevant validation steps.

---

## Agent Priorities

When tradeoffs arise, prioritize in this order:

1. security of credentials and local environment,
2. truthfulness about hardware execution and archival state,
3. provenance completeness,
4. deterministic reproducibility,
5. compatibility with the known-good Apple Silicon environment,
6. consistency of collection identity and publication metadata,
7. code clarity and maintainability,
8. aesthetic refinement.

If an output is visually compelling but provenance-poor, it is not acceptable.
If a run is technically interesting but not confirmed as real hardware, it is not a production artwork.
