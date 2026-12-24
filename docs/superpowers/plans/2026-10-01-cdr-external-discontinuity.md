# CDR External-Input Discontinuity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Correct post-D2A integration startup without resetting accepted analog state, then measure full frozen CDR qualification.

**Architecture:** A circuit-scoped native pending notification selects first-order startup on the next resume. The ngspice adapter coalesces final changed source values before advancing. A separate verified native capability is recorded in new runs and validated offline while retaining legacy saved-run support.

**Tech Stack:** Python/pytest, ctypes, pinned ngspice 44.2 C source, OpenVAF 23.5.0 OSDI, Docker/Podman.

**Spec:** [Approved design](../specs/2026-10-01-cdr-external-discontinuity-design.md), approved by the user after commit `e002fcc`.

## Global Constraints

- Preserve frontend semantics, AMS-IR and the generic AnalogAdapter interface.
- Preserve upstream revision `80d22fc802557f8068d83637be905e1536e1c2a4`, pinned base image and configure flags.
- Preserve frozen sources, project, bridges, original testbench, stimulus, reference generation, golden data and comparison policy.
- Preserve ADR-020 zero-origin integral lowering; never copy, zero or overwrite native charge/current/phase history.
- Preserve 1 ps maximum step, 1 fs event tick, zero event-time tolerance, 1800 s simulation timeout and one OpenMP thread.
- Nominal precision is `(1e-6, 1e-12 A, 1e-9 V)`; refined precision is `(5e-7, 5e-13 A, 5e-10 V)`.
- Every short-test RC sample must satisfy the existing 1e-6 V analytic budget; modulo phase error must be at most 1e-6 cycles.
- Full nominal/refined runs must pass all six frozen metric families, including the 1 mV Vctrl engineering cap.
- Refinement: same 128 UI acquisition window; frequency difference <=10 ppm; phase peak and signed bias differences <=5 ps; every Vctrl difference <=100 uV; per-window UP/DN count differences <=1 pulse and high-time differences <=100 ps; each recovery >=512 postlock bits and zero errors.
- Stop after any local qualification or full-run acceptance/refinement failure, preserve evidence and diagnose; do not tune settings or budgets.
- Project text and commit messages are English. Do not commit generated binaries or raw evidence.

## Review Focus

- Synchronous solve activity must reject native notification even when `ngSpice_running()` is false: Task 1 native readiness test.
- A changed source restored before resume must not trigger extra numerical damping: Task 2 final-value restoration test.
- Native retry and coincident predeclared breakpoints must preserve one-time startup semantics: Task 1 retry/coincident tests.
- Legacy runs and malformed optional provenance must not be confused with qualified new runs: Task 3 offline/legacy report tests.
- Fresh-process success must not hide same-process precision or pending-state leakage: Task 4 lifecycle test in both launchers.

---

### Task 1: Native notification, build identity and shared ABI

**Files:**
- Create: `docker/ngspice/external-discontinuity.patch`.
- Modify: `docker/ngspice/source.json`, `docker/ngspice/build.sh`, `docker/ngspice/README.md`, `src/amsforge/backends/ngspice/shared.py`.
- Create: `src/amsforge/backends/ngspice/discontinuity.py`, `tests/backend/test_ngspice_discontinuity.py`, `tests/backend/run_ngspice_discontinuity_native.py`, `tests/backend/native_discontinuity_observer.c`.
- Modify: `tests/backend/test_ngspice_shared.py`.

**Interfaces:**
- Produces native `NG_BOOL ngSpice_NotifyExternalDiscontinuity(void)` and Python `NgspiceSharedLibrary.notify_external_discontinuity() -> None`.
- Produces `verify_discontinuity_capability(library_path: Path) -> dict[str, object]` and `validate_discontinuity_evidence(block: object, *, library_sha256: str) -> dict[str, object]`.
- Produces `run_ngspice_discontinuity_native.py OUTPUT --library PATH`, exiting nonzero for any native-contract failure and writing structured results.

- [ ] **Step 1: Add failing shared-ABI, sidecar and native-contract tests.** `test_notification_abi` asserts zero arguments and native Boolean result; `test_notification_rejects_missing_running_closed_and_false` covers each failure without entering native solve. `test_discontinuity_manifest_exact_identity` requires schema 1, capability `external-discontinuity-v1`, exact pinned source/patch/configure identity, actual binary SHA-256 and computed sidecar SHA-256. Reject duplicate/unknown/missing keys, Boolean schema version, changed patches and corrupt bytes. Native runner checks unloaded, OP-only, time-zero, completed and synchronous/background-running rejection; positive-time paused acceptance; repeated calls; new-circuit/restart isolation; no unintended timestep change without notification; coincident breakpoint behavior and rejected-first-trial startup.
- [ ] **Step 2: Demonstrate RED.** Run `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_ngspice_discontinuity.py tests/backend/test_ngspice_shared.py`. Run the native runner against the retained old library image; record absent-symbol rejection separately from the previously reproduced half-response, not as a numerical test pass.
- [ ] **Step 3: Implement the native patch and build artifacts.** Add explicitly initialized circuit readiness/pending fields in `cktdefs.h` and `cktinit.c`; set readiness only on accepted DCtran pause and clear it on entry/solve/completion/restart. Export the no-argument API through `sharedspice.c` and its public header. Consume pending before history rotation; preserve existing post-breakpoint handling if already active, otherwise select order one and `min(delta, max(0.1*delta, 2*CKTdelmin))`. Retain normal retry/error handling. Apply both hash-checked patches with zero fuzz and emit the separate strict `.discontinuity.json` sidecar. Bind the optional symbol and implement the two pure identity validators using the storage verifier's duplicate-key pattern; copied evidence must not expose internal mutable state.
- [ ] **Step 4: Verify native state preservation with the test-only observer.** The native runner creates an ignored diagnostic build from the same pinned source and production patches, adding observer calls only in its temporary source copy. The observer snapshots accepted time, solution vectors and all initialized integration-history arrays and compares bytes before/after notification and before/after pending consumption, before ordinary state rotation. Emit stage results through captured test output; do not add a production debug/state mutation export. Drive a synchronous callback that attempts notification during solve, a rejected trial, restart and circuit replacement. Require unchanged state snapshots, a single pending consumption and rejected illegal calls. Native build artifacts remain ignored.
- [ ] **Step 5: Run GREEN and commit.** Repeat focused host tests and the native runner on the new binary. Inspect final production exports and verify the production binary omits observer instrumentation. Preserve source/image/library identities and native results. Commit `feat: add state-preserving native discontinuity notification`.

### Task 2: Final-value notification batching and maintained physical probe

**Files:**
- Modify: `src/amsforge/backends/ngspice/cosim_adapter.py`, `tests/backend/test_ngspice_cosim_adapter.py`.
- Create: `tests/backend/ngspice_discontinuity_probe.py`, `tests/backend/test_ngspice_discontinuity_physical.py`.
- Modify affected fake-library fixtures in mixed/shared adapter tests to implement and verify the new contract.

**Interfaces:**
- Consumes Task 1 notification and verified capability.
- Produces `NgspiceAnalogAdapter.discontinuity_capability` and terminal failure handling.
- Produces `run_discontinuity_probe(output: Path, *, library_path: Path, precision: NgspiceSolverPrecision) -> dict` with fresh-process cases, original observations, actual rational times, first-step error and phase/state results.

- [ ] **Step 1: Write failing adapter semantics tests.** `test_final_changed_sources_notify_once_before_resume` asserts one notification before installing/resuming stops for multiple same-time changes. `test_restored_empty_unchanged_and_zero_time_updates_do_not_notify` checks final equality against last integrated source values. `test_update_batch_is_atomic` supplies a valid first update followed by invalid channel/nonfinite/duplicate input and asserts all providers remain unchanged. `test_notification_failure_is_terminal` asserts library close, time/bridge context and no resume after false/missing support. `test_d2a_requires_capability_before_load` and `test_no_d2a_needs_no_capability` pin initialization behavior. Assert reevaluation time and cached voltage do not advance.
- [ ] **Step 2: Run RED.** Run `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_ngspice_cosim_adapter.py`; capture failures matching the missing behavior.
- [ ] **Step 3: Implement final-value batching.** Verify capability before loading any D2A transient, keep an integrated-source snapshot, validate full batches before mutation, compare final values only when a later advance will resume, notify once for positive-time changes and refresh the snapshot after native advance. Keep time-zero and sampled operating-point rules. Fail terminally on notification errors. Keep generic runtime scheduling unchanged.
- [ ] **Step 4: Promote the paired probe and verify RED/GREEN physically.** Maintain the frozen compiled pump/filter plus constant-frequency oscillator witness; run matched A2D and predeclared-stop cases with each precision in fresh processes. Include UP/DN, release, overlap, repeated pauses and nonzero initial control voltage established by a real operating point. Assert every observed RC error <=1e-6 V, modulo phase error <=1e-6 cycles, preserved boundary outputs and actual first voltage matching first-order startup rather than the old half-response. Use a test-only legacy-library adapter harness to retain the old numerical failure independently of capability rejection. Run `AMSFORGE_REQUIRE_NGSPICE_COSIM=1 PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_ngspice_discontinuity_physical.py tests/backend/test_cdr_solver_precision.py tests/backend/test_ngspice_cosim_integration.py` inside the candidate runtime; no mandatory skips.
- [ ] **Step 5: Run focused synchronization regression and commit.** Run `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_ngspice_cosim_adapter.py tests/backend/test_ngspice_shared.py tests/runtime/test_mixed_synchronization.py`. Commit `fix: restart integration order after final D2A changes`.

### Task 3: New-run provenance and offline legacy compatibility

**Files:**
- Modify: `src/amsforge/project_commands.py`, `src/amsforge/backends/ngspice/mixed_simulate.py`, `src/amsforge/verification/inputs.py`, `src/amsforge/verification/result.py`, `src/amsforge/verification/report.py`, `src/amsforge/verification/identity.py`.
- Modify: `tests/verification/test_evidence.py`, `tests/verification/test_inputs.py`, `tests/verification/test_result.py`, `tests/verification/test_report.py`, `tests/verification/test_identity.py`, affected project/mixed CLI tests.

**Interfaces:**
- Consumes Task 1 `validate_discontinuity_evidence` and Task 2 copied capability property.
- Produces optional manifest/execution field `ngspice_discontinuity_capability`; absent legacy metadata means unrecorded correction.
- Existing verification result schema 1.1 and legacy 1.0 remain readable; a new optional field does not imply numerical acceptance.

- [ ] **Step 1: Add failing provenance tests.** New completed mixed/project runs record verified capability matching native-library digest. Corrupt/unknown/inconsistent blocks fail saved-input and result validation. Offline validation succeeds after removing the original live library path. Legacy 1.0/1.1 evidence without the block remains readable and reports `not recorded`; a present invalid block must fail rather than downgrade to legacy. Valid recorded capability does not turn failed Vctrl into a passing family. Verifier identity includes the new validation module.
- [ ] **Step 2: Run RED.** Run `PYTHONPATH=src:. python3 -m pytest -q tests/verification tests/backend/test_ngspice_discontinuity.py` and retain relevant failures.
- [ ] **Step 3: Implement evidence capture, validation and report display.** Copy the verified block into new run manifests; propagate it to verification execution metadata and validate when present using the pure validator and recorded library digest. Preserve absence for legacy data and explicit text/Markdown reporting. Do not require live native execution or alter frozen comparison semantics.
- [ ] **Step 4: Run GREEN and CLI regression.** Repeat `tests/verification`, related project/mixed CLI suites and installed-wheel smoke tests. Check repeated verify/report bytes using retained old physical evidence; the previous failure must remain a failure. Commit `feat: record and validate native discontinuity provenance`.

### Task 4: Native compatibility, full CDR qualification and documentation

**Files:**
- Create: `tests/integration/test_container_ngspice_discontinuity.py`, `docs/acceptance/cdr-external-discontinuity.md`.
- Modify: `tests/integration/test_cdr_physical.py`, `tests/integration/test_container_ngspice_storage.py` as needed for capability assertions.
- Modify: `docs/DECISIONS.md`, `docs/COSIM_PROTOCOL.md`, `docs/ARCHITECTURE.md`, `docs/CONTAINER_RUNTIME.md`, `docs/DEVELOPMENT_HANDOFF.md`, `docker/ngspice/README.md`.

**Interfaces:**
- Consumes Tasks 1-3 candidate binary, probes and provenance.
- Produces measured compatibility/qualification evidence and accurately stated completion or retained failure.

- [ ] **Step 1: Add mandatory launcher tests and native provenance assertions.** Reuse `tests/integration/cp_pll_containers.py` to build clean source snapshots in both launchers. Run the native and compiled physical probes, including same-process circuit reuse with both precision readbacks and ordinary/streamed/ordinary histories. Require no pending-state leakage, no history/storage regression, correct native option readback, copied capability identity and no observer instrumentation in production.
- [ ] **Step 2: Run compatibility gates.** In Docker and Podman run `test_container_ngspice_discontinuity.py`, existing native storage lifecycle/physical feedback, pure-analog simulation, derivative, mixed CLI and sampled-voltage gates. Run `test_cdr_lowered_vco_shared.py`, `test_cdr_integral_lowering.py` and both compiled solver probes in the required runtime. Run CP-PLL block gates and `test_container_cp_pll_closed_loop.py` with `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1`; record actual launcher coverage and stop on any physical failure.
- [ ] **Step 3: Commit tested execution source and build a clean full-CDR image.** Confirm hashes of all frozen inputs and candidate native/library identities. Run the existing three-run `tests/integration/test_cdr_physical.py` gate with `AMSFORGE_REQUIRE_NGSPICE_COSIM=1`, retaining command arrays, child RSS/wall measurements, manifests, observations and verify/report outputs. Require two byte-identical nominal observations, six passing families for all runs and every stated refinement limit. Add capability checks to this test without changing thresholds. After the first nominal run inspect DUT-own-pulse analytic RC error and data/clock/pulse records near 225 ns. Numerical failure must retain its report and stop subsequent trials.
- [ ] **Step 4: Run appropriate host regression and review.** Run `PYTHONPATH=src:. python3 -m pytest -q --ignore=tests/backend/test_cdr_native_vco.py --ignore=tests/integration/test_cdr_physical.py`; retain optional host skips separately from mandatory container results. Run `git diff --check`, license/doc checks and frozen-input checks. Obtain one independent whole-branch review using requesting-code-review; fix material findings with focused RED/GREEN tests. Re-run affected physical gates when runtime changes, without claiming old evidence tests a new revision.
- [ ] **Step 5: Record the measured result and commit.** Add accepted ADR-022 for the backend notification, update synchronization/build/provenance guidance and the handoff. Report native hidden-state checks, lifecycle/CP-PLL compatibility, each full CDR result, refinement bounds, exact revisions and raw evidence locations. If full qualification fails, explicitly retain that limitation and propose a focused follow-up; do not mark the Vctrl issue resolved. Commit `docs: record CDR discontinuity qualification results` with wording matching the measured outcome.

## Execution handoff

Recommended method is Native: these four tasks share one native ABI/build identity
and require sequential physical gates. The implementer should use an isolated
worktree, then run each RED/GREEN cycle and retain evidence. A fresh whole-branch
review follows the implementation. The previous session also used Native;
preserve that preference unless the user chooses otherwise. Product changes
start only after the user reviews this plan.
