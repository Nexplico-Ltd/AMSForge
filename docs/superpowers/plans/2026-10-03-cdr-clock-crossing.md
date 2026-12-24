# CDR Clock Crossing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Repair CDR Vctrl correlation by refining native clock trips before acceptance.

**Architecture:** Circuit-scoped native threshold monitors use the existing
ngspice transient rejection path. The Python adapter arms proven model-output
trips and records verified refinement evidence; frontend and DES ordering stay
unchanged.

**Tech Stack:** Python, ctypes, pinned ngspice C patch, OpenVAF, pytest, Docker/Podman.

**Spec:** `docs/superpowers/specs/2026-10-03-cdr-clock-crossing-design.md`

## Global Constraints

- Crossing bracket: 0.1 fs; at most 64 circuit-scoped monitors.
- CDR maximum step 1 ps; event tick 1 fs; grouping tolerance zero.
- Preserve source models, bridges, solver profiles and budgets. The user
  explicitly approved correction of the independently defective reference;
  preserve the original reference bundle and limits.
- Heavy native/container jobs run sequentially on the four-core host.
- Preserve all physical evidence in ignored directories.
- Native inline execution continues under the user's explicit fix request.

## Review Focus

- Invalid or already-tripped registration must not mutate monitor state.
- Simultaneous crossings must retain coherent earliest-arrival behavior.
- Rejected native trials must not leak callbacks or mutate accepted baselines.
- Restart/circuit replacement must not inherit monitors.
- Forged/partial result evidence must not publish as a corrected run.

### Task 1: Native refinement and verified Python interface

**Files:** `docker/ngspice/{crossing-refinement.patch,source.json,build.sh}`,
`src/amsforge/backends/ngspice/{shared.py,crossing.py}`,
`tests/backend/test_ngspice_crossing_refinement.py`.

**Interfaces:** Boolean native ClearCrossings/AddCrossing ABI; Python
`configure_crossings(tuple[tuple[str,float,int,float],...]) -> None`;
`verify_crossing_capability(Path) -> dict` and
`validate_crossing_evidence(dict, library_sha256=str) -> dict`.

- [x] Write pure validation and compiled near-boundary registration tests.
- [x] Run against original binary/code; confirm missing refinement fails.
- [x] Implement native pre-accept retry and exact identity bindings.
- [x] Build a diagnostic binary with two make jobs; run both polarities,
      repeated pauses, invalid registration and state checks.
- [x] Commit native/interface changes after focused tests pass.

### Task 2: Arm model-output crossings and validate saved evidence

**Files:** `cosim_adapter.py`, `project_commands.py`,
`project_job_publish.py`, `verification/execution_evidence.py`,
`tests/backend/test_ngspice_cosim_adapter.py`, relevant publication/verifier tests.

**Interfaces:** Adapter `crossing_refinement_evidence` dictionary or None;
manifest `ngspice_crossing_refinement`; validated captured endpoint inventory.

- [x] Write failing tests for arming, capability requirement, terminal errors,
      strict evidence/publication and old saved runs.
- [x] Verify RED, implement immutable evidence and native arming at positive
      advances; preserve same-time behavior and source locations.
- [x] Run focused backend, publication, verification and synchronization suites.
- [x] Commit after GREEN.

### Task 3: Physical qualification and documentation

**Files:** Native crossing physical tests, acceptance record, COSIM_PROTOCOL,
ARCHITECTURE, DECISIONS and DEVELOPMENT_HANDOFF.

**Interfaces:** Existing public CLI physical CDR and CP-PLL gates consume the
new verified native build and manifest evidence.

- [x] Run the compiled close-boundary regression; establish old-route failure
      and corrected ordering at unchanged source/solver controls.
- [x] Correct and independently regenerate the approved defective reference,
      preserving the original bundle and unchanged benchmark controls.
- [x] Run complete CDR nominal-repeat/refinement under each launcher.
- [x] Run CP-PLL compatibility sequentially.
- [x] Record exact outcomes/identities and limitations in the acceptance record.
- [x] Commit documentation and the corrected output expectation before the
      clean-checkout broad regression gate.
- [x] Obtain one independent whole-branch review; reproduce and fix material
      findings with RED/GREEN tests and focused regression.
