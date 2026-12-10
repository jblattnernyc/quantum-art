# Changelog

All notable repository-level changes to `Quantum Art` are documented in this file.

The format follows a concise release-style structure. Dates use UTC calendar dates.

## [Unreleased]

### Added
- Hardware manifest v2 adds a hashed QPY copy of the exact circuit submitted to the sampler so the transpiled instructions and physical layout can be reconstructed offline.
- Retain accepted IBM job identifiers for recovery after interrupted collection, validate mint provenance before generating public metadata, and protect previously rendered work from replacement.
- Offline, read-only artwork verification and a reproducible example from the April 15, 2026 IBM hardware run.

### Changed
- Interrupted first renders can resume after validating existing outputs. Mint preparation now requires the archived seed and transpiled circuit and their recorded SHA-256 hashes.
- Future-facing artist identity defaults now use `AI Universe` and `https://objkt.com/@aiuniverse`; prior run archives remain historical records and are not rewritten.
- `mint-prep` now compares prior run archives for canonical-artifact, preview, and raw-result hash duplication instead of checking only prior mint metadata.
- Exact canonical-artifact duplication now aborts mint-prep by default unless `--allow-duplicate-artifact` is supplied.
- The `all` command now prints the selected backend, IBM Runtime job ID, preview path, minting-notes path, and duplicate warnings.
- Confirmed hardware runs now archive `backend_selection.json` and summarize backend version and submitted UTC in the manifest.
- `make test` now reinstalls the local package before running the suite so validation uses the current source tree rather than a stale installed wheel.

### Documentation
- Updated the README and user guide to describe the stricter duplicate-prevention policy, the archived backend-selection record, and the fuller `all` command output.

### Testing
- Expanded smoke tests to cover duplicate-prevention behavior, CLI reporting, and backend-selection provenance recording.

## [0.1.0] - 2026-04-08

### Added
- Initial project scaffold for the `Quantum Art` provenance-first workflow.
- A Python package under `src/quantum_art/` with CLI commands for environment verification, simulation, real hardware execution, rendering, and manual mint-prep generation.
- Deterministic rendering from archived hardware counts with saved render specifications and artifact hashing.
- Manual objkt mint-prep generation with collection defaults, duplicate-artifact checks, and machine-readable metadata.
- Non-network smoke and regression tests covering circuit generation, rendering determinism, mint-prep metadata, and minting-note generation.
- A project-specific `Makefile` for local setup, testing, simulation, hardware execution, rendering, and mint-prep commands.
- A dedicated user guide at `docs/USER_GUIDE.md`.

### Changed
- The repository now standardizes on an explicit Python 3.13 workflow using a project-local virtual environment.
- Future manual objkt mint-prep outputs now use a provenance-heavy public attribute set intended to function as a compact public provenance record.
- Future default descriptions now use a provenance-first structure that includes the confirmed-hardware opening, IBM Runtime Job ID, Local Run ID, and the full source circuit text from `circuit_source.txt`.
- Documentation now reflects the current operational workflow, the provenance-heavy public token-page policy, and the manual-only publication boundary.
- Root-resolution behavior now supports commands launched from subdirectories and from outside the project tree via `QUANTUM_ART_ROOT`.

### Documentation
- Added and expanded repository guidance in `README.md`, `AGENTS.md`, and `docs/USER_GUIDE.md`.
- Documented standard testing, installation, and Makefile-based local workflows.

### Policy
- Confirmed production archives are treated as historically intact records; future-facing policy and documentation updates do not rewrite prior execution facts, artifacts, hashes, or previously generated public-facing text.
