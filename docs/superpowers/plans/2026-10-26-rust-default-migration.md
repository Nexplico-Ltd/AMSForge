# Rust Native Default Migration Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task by task.

**Goal:** Make native Rust the default project-mixed backend and freeze legacy execution backends.

**Architecture:** Reuse the existing native prepared worker and publication path. Keep explicit legacy selectors for reference compatibility, with an archive tag and documented frozen status.

**Tech Stack:** Python CLI/frontend/supervisor, standalone Rust worker, pytest, pinned Docker/Podman.

**Spec:** `docs/superpowers/specs/2026-10-26-rust-default-migration-design.md`

## Global Constraints

No fallback, semantic changes, tolerance relaxation, or modified golden data. Event-only defaults and offline verification remain compatible. Archive tag is local until explicitly pushed.

## Review Focus

- Omitted selector must create a prepared bundle for native, including captured bridge bytes.
- Explicit event engine rust must choose native mixed ownership without loading PyO3.
- Missing native worker must fail before any publication or reference worker launch.
- Explicit frozen references and saved evidence must remain usable.
- CI must exercise the new default and install the native worker for live native checks.

### Task 1: Default selection and native prepared routing

Files: `src/amsforge/runtime/cosim_backend.py`, `src/amsforge/project_commands.py`, `tests/integration/test_cosim_backend_selection.py`, `tests/backend/test_native_worker_route.py`.

- [x] Update selection matrix tests and add public CLI/API missing-worker and prepared-route tests; run them to observe the old default fail.
- [x] Select native for omitted mixed backend with omitted/rust engine; preserve explicit references and event-only selection.
- [x] Enable prepared bundle capture for native selected by default; run focused tests.

### Task 2: Archive policy, CLI, documentation and CI

Files: `src/amsforge/cli.py`, `.github/workflows/ci.yml`, `docs/DECISIONS.md`, `README.md`, `docs/INSTALLATION.md`, `docs/NATIVE_COSIM_HANDOFF.md`, `docs/ARCHITECTURE.md`, `docs/REFERENCE_BACKEND_ARCHIVE.md`, `tests/release/test_ci_contract.py`.

- [x] Test native default help and CI build/default-test inclusion.
- [x] Label reference selectors frozen and document tag, active scope and dependency installation.
- [x] Add ADR-036 superseding mixed defaults; add native-worker build and default routing tests to native CI.
- [x] Make old reference tests explicitly select their frozen engine where necessary; retain golden data.

### Task 3: Regression, physical defaults and final review

- [x] Run focused and broad regressions; investigate unexpected failures without weakening assertions.
- [x] Run short pinned Docker and Podman mixed CLI jobs with no backend selector; verify native identity and publication.
- [x] Review the complete diff, record results and limitations, and leave reviewable committed changes on the migration branch.

## Execution ledger

Pre-flight: the owner approved the migration scope in conversation. Explicit legacy selectors remain reference-only compatibility interfaces rather than moving shared verification modules. Work proceeds in the isolated `rust-default-migration` branch.

Task 1: complete. Selection tests observed the Python/hybrid old defaults fail, then passed with native defaults; prepared routing and missing-worker cleanup are covered.
Task 2: complete. Archive tag, ADR-036, installation/architecture/help and native CI contracts are in place.
Task 3: complete within the documented regression scope. Four physical default jobs and two installed mixed tests passed; see docs/acceptance/rust-default-migration-20261026.md for exact counts and environmental exclusions.
Final review: fixed stale installed mixed identity expectations and added required real native worker CLI/API failure-path checks. Installed test environments now explicitly isolate wheel dependencies and remove inherited PYTHONPATH during base installation.
Ruling: keep explicit Python/hybrid selectors as frozen reference compatibility interfaces, matching the approved migration proposal; the cost is retaining their code in the source distribution.
Ruling: report compiler-dependent broad tests as unverified rather than relaxing fixtures or changing production code for a runtime-only image; the cost is that 37 unchanged Rust coordinator/output cases are not requalified in this task.
