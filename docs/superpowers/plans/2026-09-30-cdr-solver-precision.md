# CDR Solver Precision Qualification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qualify the frozen CDR through explicit, observed ngspice precision settings, two identical nominal physical observations, and one stable refined physical run.

**Architecture:** Keep precision parsing, deterministic deck preparation, and saved-evidence checks in focused ngspice backend modules. Project execution owns input snapshots and publication; verification consumes captured evidence and emits schema 1.1 without changing the six comparison families. Physical-only helpers validate analytic RC behavior and full-CDR refinement.

**Tech Stack:** Python >=3.11, pytest, existing Lark frontend, OpenVAF 23.5.0, pinned ngspice 44.2 shared library, existing CI Docker image.

**Spec:** [Approved design](../specs/2026-09-30-cdr-solver-precision-design.md), committed as `623fed7` and approved by the user.

## Global Constraints

- Preserve the frozen six sources, project, bridge configuration, original testbench, stimulus, independent measurement and reference generation code, golden data, reference provenance, and numerical comparison policy.
- Nominal: RELTOL 1e-6, ABSTOL 1e-12 A, VNTOL 1e-9 V. Refined: 5e-7, 5e-13 A, 5e-10 V.
- Retain 1 ps maximum step, 1 fs event tick, zero event-time tolerance, 4096 UI / 4.096 us horizon, one configured OpenMP thread, and the existing 1800 s simulation timeout.
- Preserve ADR-020 `zero-origin-integral-modulo-v1`, forced breakpoints, synchronization, and endpoint normalization.
- Analytic maximum absolute error: at most 1e-6 V for both explicit profiles; no added oracle slack.
- Refinement: same acquisition window; frequency <=10 ppm; phase peak and signed bias <=5 ps; every Vctrl difference <=100 uV; each window's UP/DN counts <=1 pulse and high-time differences <=100 ps; each recovery >=512 compared bits and zero errors.
- No new dependencies, frontend constructs, reference regeneration, tolerance widening, native patch, automatic profile tuning, or timeout increase.
- Run manifest and input evidence remain schema 1.0; new verification results use 1.1; report keeps schema 1.0 compatibility.
- English project text and commits; Japanese user communication. Keep raw evidence ignored, outside clean exported build inputs.

## Review Focus

- JSON underflow to zero and overflow/nonfinite tokens must fail, including nested duplicate keys (Task 1).
- Managed deck options with continuations, inline comments, mixed case, or abbreviations must not bypass ownership checks (Task 1).
- Native audit responses longer than the streaming log tail, or interleaved status notifications, must retain the entire command response without advancing time (Task 2).
- A moved saved run with deleted original paths must verify; coherent manifest rehashing must not hide a changed runtime deck (Task 4).
- A 100 ps refinement boundary expressed with different rational denominators must have the same inclusive verdict (Task 7).

---

## File ownership and dependency order

New backend modules: `solver_profile.py` owns immutable settings and strict parsing; `runtime_deck.py` owns pure generation; `solver_evidence.py` owns native readback parsing and evidence integrity. Existing topology checks remain in `cosim_adapter.py`; no general adapter or coordinator rewrite.

Execution changes belong in `cli.py`, `project_commands.py`, and optional backend configuration. `cdr_evidence.py` captures the extra input. Verification changes belong in `inputs.py`, `result.py`, `report.py`, and `identity.py`. New physical-only helpers live under `tests/backend/` and `tests/integration/`, never in frozen reference code.

Dependencies: Task 1 -> Task 2 -> Task 3 -> Task 4 -> Task 5. Task 6 needs Tasks 1-3. Task 7 needs Tasks 4-6. Task 8 needs every earlier task. Implement sequentially because the evidence interfaces cross these boundaries.

## Execution preparation

- [ ] Read `AGENTS.md`, `README.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/CDR_BENCHMARK.md`, the approved spec, and existing tests named below. Summarize goal, requirements, affected files, tests, and risks before coding.
- [ ] Use `superpowers:using-git-worktrees` to create branch `feature/cdr-solver-precision` at the approved plan revision in `.worktrees/cdr-solver-precision`. Preserve the older `m4-cdr-correlation` worktree and its failure/probe evidence.
- [ ] Create ignored evidence ledger `.superpowers/sdd/2026-09-30-cdr-solver-precision/`. Record commands, exit codes, revision, red/green tests, limitations, and review findings there. Do not run product probes until the user reviews this plan and chooses execution.

### Task 1: Strict precision input and deterministic runtime deck

**Files:** Create `src/amsforge/backends/ngspice/solver_profile.py`, `src/amsforge/backends/ngspice/runtime_deck.py`, `tests/backend/test_solver_profile.py`, `tests/backend/test_runtime_deck.py`; modify `src/amsforge/backends/ngspice/cosim_config.py`, `src/amsforge/backends/ngspice/cosim_adapter.py`, `tests/backend/test_ngspice_cosim_config.py`, `tests/backend/test_ngspice_cosim_adapter.py`.

**Interfaces:**
- Frozen `NgspiceSolverPrecision(reltol: float, abstol: float, vntol: float)` with `options() -> dict[str, float]`; immutable `NgspiceCosimConfig.solver_precision: NgspiceSolverPrecision | None = None`, appended to preserve positional callers.
- `parse_solver_profile(content: bytes) -> NgspiceSolverPrecision`, strict complete schema 1.0; invalid input raises `ValueError`.
- `validate_solver_deck(deck_bytes: bytes, precision: NgspiceSolverPrecision | None) -> None` checks managed-option ownership before tools.
- `prepare_runtime_deck(deck_bytes: bytes, *, max_step_seconds: Fraction, save_none: bool, precision: NgspiceSolverPrecision | None) -> bytes` performs the existing strip/comment/pre_osdi/.tran/.save/control transformations plus explicit options. Adapter topology validation remains separate; generation uses the same original bytes later supplied by saved-run verification.

- [ ] Write tests `test_strict_profile_schema`, `test_profile_numeric_boundaries`, and `test_profile_nested_duplicates`: assert the nominal tuple equals `(1e-6, 1e-12, 1e-9)`; reject every missing/unknown key, backend/version mismatch, bool/string, NaN/Infinity/overflow, underflowed zero, and reltol >=1 or <=0.
- [ ] Write `test_managed_options_have_one_owner` for `.option`/`.options`, mixed case, continuation, inline-comment handling, equal duplicates, and managed abbreviations. Assert each actual managed definition raises; comment-only mentions and unrelated options remain accepted. Abbreviations of the managed names are unsupported in explicit mode.
- [ ] Write `test_runtime_deck_matches_legacy_without_profile` against literal expected output from the current generation path, including two/three/four-argument `.tran`, retained storage, and save-none modes. Write `test_profile_runtime_deck_is_round_trip` asserting three parsed generated values equal the requested floats, fixed order, one time-zero stop, unchanged maximum step, and unchanged original bytes.

  Core assertions for the positive profile case (the test defines `profile_bytes` from the spec's JSON):
  ```python
  precision = parse_solver_profile(profile_bytes)
  assert (precision.reltol, precision.abstol, precision.vntol) == (1e-6, 1e-12, 1e-9)
  assert precision.options() == {"reltol": 1e-6, "abstol": 1e-12, "vntol": 1e-9}
  ```
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_solver_profile.py tests/backend/test_runtime_deck.py`; expect missing new APIs/tests to fail before implementation.
- [ ] Implement the two focused modules, append the typed configuration field, and replace only the adapter's generation portion with the pure helper. Reject ambiguous/unrecognized profiled option syntax conservatively; never interpolate user strings into options.
- [ ] Run the two new suites plus `tests/backend/test_ngspice_cosim_config.py tests/backend/test_ngspice_cosim_adapter.py`; expect all pass and legacy command/endpoint assertions unchanged.
- [ ] Commit: `feat: add strict ngspice solver precision profiles`.

### Task 2: Observe actual options after transient initialization

**Files:** Create `src/amsforge/backends/ngspice/solver_evidence.py`, `tests/backend/test_solver_evidence.py`; modify `src/amsforge/backends/ngspice/shared.py`, `src/amsforge/backends/ngspice/cosim_adapter.py`, `tests/backend/test_ngspice_shared.py`, `tests/backend/test_ngspice_cosim_adapter.py`.

**Interfaces:**
- `NgspiceSharedLibrary.command_messages(text: str) -> tuple[str, ...]`: synchronous command-scoped message capture with existing command error handling; reject running/closed state and nested capture, retain streaming callbacks/tail behavior.
- `parse_solver_readback(content: bytes, requested: NgspiceSolverPrecision) -> dict[str, float]`: require exactly one finite matching value per managed option; raise `ValueError` on ambiguity/mismatch.
- Adapter read-only properties `runtime_deck_bytes: bytes | None`, `solver_readback_bytes: bytes | None`, `solver_observed_options: dict[str, float] | None`; successful explicit initialization supplies owned snapshots, unprofiled initialization leaves solver evidence absent. Return defensive copies for dictionaries.

- [ ] Write `test_command_capture_survives_bounded_tail` emitting >1024 native messages and interleaved status callbacks; assert every command message is captured once, existing callbacks receive messages, and the diagnostic tail stays bounded. Write cleanup tests for command exceptions and repeated capture.
- [ ] Write `test_solver_audit_after_time_zero` using the adapter fake: assert load/accepted time-zero sample precede `option`; no `resume`, reset, new stop, or time advance is introduced. Assert audit mismatch/missing/duplicate/nonfinite response causes terminal initialization failure and resource closure; unprofiled adapter sends no audit command.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_solver_evidence.py tests/backend/test_ngspice_shared.py tests/backend/test_ngspice_cosim_adapter.py`; expect new assertions fail first.
- [ ] Implement command capture and parser. Normalize response line endings to LF without adding paths/timestamps. After consuming the time-zero sample, issue read-only `option`, parse actual readings, and preserve the exact generated deck before its temporary file is deleted.
- [ ] Run the same command; expect pass. Native formatting/display precision is intentionally proved by Task 6, not inferred from fakes. Reject unsupported native output instead of treating requested values as observed.
- [ ] Commit: `feat: audit native solver options at transient initialization`.

### Task 3: Public project flag and atomic execution evidence

**Files:** Modify `src/amsforge/cli.py`, `src/amsforge/project_commands.py`, `src/amsforge/cdr_evidence.py`, `tests/integration/test_project_cli.py`, `tests/frontend/test_cli.py`, `tests/verification/test_evidence.py`, `docs/MIXED_SIGNAL_CONFIGURATION.md`, `docs/DECISIONS.md`; create `benchmarks/cdr/execution/solver-nominal.json`, `benchmarks/cdr/execution/solver-refined.json`.

**Interfaces:**
- Append keyword `solver_profile_bytes: bytes | None = None` to `run_project_simulation(...)` and `capture_cdr_inputs(...)`. CLI reads the file once and forwards its bytes; downstream code never reopens the original profile path.
- `build_solver_evidence(profile_bytes: bytes, runtime_deck: bytes, readback: bytes) -> tuple[dict, dict[str, bytes]]` in Task 2's module returns strict block plus three artifacts. Block fields: `schema_version`, `mode`, `requested_options`, `observed_options`, `artifacts`, `readback_method`; values `1.0`, `explicit`, exact option maps, exact three-path SHA-256 map, `current-options-after-time-zero-v1`.

- [ ] Write `test_solver_profile_cli_scope`: analyze/compile reject unknown flag with 2; simulate without project/bridges/testbench rejects with 2; event-only/analog-only project use returns 1 without starting tools or publishing output.
- [ ] Write `test_profile_validation_precedes_tools` and `test_solver_profile_bytes_captured_once`: monkeypatch tool startup to fail if invoked for invalid/conflicting input; change/remove original profile after first read; assert exact original bytes and hashes are saved. Include spaces/non-ASCII paths.
- [ ] Write `test_profiled_project_publishes_native_evidence` with explicit fake adapter snapshots; assert the three saved artifacts match the block and CDR inventory, manifest schema stays 1.0, frozen testbench stays byte-identical. Parameterize audit failure and publication collision: no successful destination or leaked staging output.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/integration/test_project_cli.py tests/verification/test_evidence.py tests/frontend/test_cli.py`; expect new cases fail.
- [ ] Implement CLI scope, strict snapshot parse, early deck conflict check, backend field propagation, and evidence publishing inside existing staging. For all profiled mixed projects save `inputs/solver-profile.json`; for CDR also add it to `cdr_input_evidence`. Capture adapter properties before closing; do not publish incomplete audit evidence.
- [ ] Add the two exact profile tuples; document units, scope, failure codes, and original-input preservation. Record the accepted precision boundary in a new ADR using the next free number in `docs/DECISIONS.md`; do not rewrite ADR-019/020.
- [ ] Run the command above plus Task 1-2 suites; expect pass. Confirm `verify_frozen` still passes using `PYTHONPATH=src:. python3 -m pytest -q tests/benchmarks/test_cdr_frozen.py`.
- [ ] Commit: `feat: expose auditable solver profiles for mixed project execution`.

### Task 4: Verify captured solver evidence without native execution

**Files:** Modify `src/amsforge/backends/ngspice/solver_evidence.py`, `src/amsforge/verification/inputs.py`, `tests/verification/conftest.py`, `tests/verification/test_inputs.py`, `tests/verification/test_evidence.py`.

**Interfaces:**
- `validate_solver_evidence(block: object, *, artifacts: dict[str, bytes], original_deck: bytes, max_step_seconds: Fraction, save_none: bool) -> NgspiceSolverPrecision`: strict block shape, artifact hashes, requested/observed/profile/readback agreement, and exact regenerated runtime bytes. It calls Task 1's pure helper, never a library.
- `load_cdr_run(...)` captures extra artifacts once; accepts only nominal/refined declared tuples when block present. Legacy absent block/inventory stays accepted; orphan profile inventory or partial explicit block is invalid.

- [ ] Extend a separately labeled synthetic profiled fixture with exact generated deck/readback/profile; it remains synthetic evidence and never a physical pass claim. Keep an untouched legacy fixture for compatibility.
- [ ] Write `test_profiled_saved_run_relocates_without_original_inputs`: delete original input paths and forbid native/tool invocation; assert verification succeeds solely from saved snapshots.
- [ ] Write `test_solver_evidence_rejects_coherent_runtime_tampering`: change maximum step/storage/solver control and rehash manifest artifact inventory; assert regenerated-deck mismatch still rejects. Parameterize changed profile/listing, missing artifacts, malformed nested block, orphan inventory, invalid units, and unsupported finite tuple.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_inputs.py tests/verification/test_evidence.py`; expect new cases fail.
- [ ] Implement validation and the optional inventory extension, preserving all frozen source/IR, bridge, storage, observation, and horizon checks. Profile bytes are new execution evidence, never part of frozen reference hashes.
- [ ] Run the same command; expect all legacy and new cases pass without ngspice/OpenVAF startup.
- [ ] Commit: `feat: validate saved solver settings and generated runtime controls`.

### Task 5: Schema 1.1 reports and complete verifier identity

**Files:** Modify `src/amsforge/verification/result.py`, `src/amsforge/verification/report.py`, `src/amsforge/verification/identity.py`, `tests/verification/test_result.py`, `tests/verification/test_report.py`, `tests/verification/test_identity.py`, `tests/verification/test_cli.py`, `docs/ARCHITECTURE.md`.

**Interfaces:**
- Existing `build_verification(...)` emits 1.1. Explicit result provenance adds `execution.ngspice_solver` and `solver_profile_json` (exact decoded UTF-8 profile bytes); unprofiled 1.1 uses `execution.ngspice_solver = {"schema_version":"1.0","mode":"unrecorded"}` and omits profile JSON. No observed values/hashes are invented.
- `validate_verification(value: object) -> dict` accepts 1.0 with unchanged historical requirements, and 1.1 with strict solver mode validation, embedded profile hash binding, option equality, and three artifact inventory bindings. Standalone validation does not claim to recheck unavailable raw native/deck bytes.
- `verifier_identity() -> dict` retains algorithm `cdr-correlation-v1`; add logical module keys `backends/ngspice/solver_profile.py`, `backends/ngspice/runtime_deck.py`, `backends/ngspice/solver_evidence.py` to existing module hash inventory using installed package paths.

- [ ] Write `test_result_11_solver_profile_hash_bound`, `test_result_11_unrecorded_has_no_fabricated_values`, and `test_result_10_remains_valid`; reject missing explicit artifacts, mismatched embedded bytes/options, malformed fields, and unknown schema versions.
- [ ] Write `test_reports_show_solver_units_and_legacy_unrecorded` for text/Markdown; retain schema 1.0 rendering validity. Write `test_identity_hashes_solver_validation_dependencies` asserting hashes match installed files and do not use working-directory paths.
- [ ] Extend installed-wheel smoke coverage with both schemas and a profiled synthetic result, running outside repository imports. Assert repeat verify/report bytes match, malformed nested result exits 2, numerical failure still publishes exit 1, and failed-result report returns 0.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/verification`; expect new tests fail first.
- [ ] Implement focused result/report changes and module identity additions. Document the schema difference and the distinction between saved-run validation and standalone hash-bound metadata.
- [ ] Run the same command; expect pass, including installed-wheel smoke. No family or comparison algorithm changes.
- [ ] Commit: `feat: report solver provenance with verification schema 1.1`.

### Task 6: Real compiled pulse response and native audit proof

**Files:** Create `tests/backend/cdr_solver_probe.py`, `tests/backend/test_cdr_solver_precision.py`; modify `tests/backend/test_ngspice_cosim_integration.py` only if an existing fixture can be reused without behavior changes.

**Interfaces:**
- `rc_value(voltage: float, charging_current: float, elapsed: Fraction, *, resistance: float = 100000.0, capacitance: float = 1e-12) -> float`: independent exp/expm1 formula from the spec.
- `run_pulse_probe(output: Path, precision: NgspiceSolverPrecision) -> dict`: compile an isolated fixture using the unchanged frozen charge-pump and loop-filter sources; retain exact model/deck/profile/library/audit/sample identities and sample-by-sample analytic errors. No reference generator import for the oracle.

- [ ] Write independent oracle single-pulse/release tests: current +2e-5 A for UP, -2e-5 A for DN, zero for equal levels; tau=1e-7 s; exact rational pulse clipping. Assert stable small-step formula and analytic closed forms agree within their floating evaluation error inside the total 1e-6 V budget. For the positive single pulse use `assert abs(rc_value(0.0, 2e-5, Fraction(1, 10**10)) - 2.0*(1.0-math.exp(-0.001))) <= 1e-6` and separately check negative symmetry and release decay.
- [ ] Write parameterized physical test for both tuples, UP, DN, simultaneous, overlap, release, and repeated stop/resume; pulse width 100 ps, voltage levels 0/1.8 V, accepted time-zero baseline 0 V, no UIC, max step 1 ps. Assert every retained actual-time sample's absolute oracle error <=1e-6 V and native observed settings exactly equal profile.
- [ ] Run oracle tests first and confirm missing helper fails. Implement the independent helper, then run the oracle tests to pass. Commit the candidate probe and passing host unit tests before exporting its clean snapshot; build using Task 8's immutable-context procedure. Run new physical tests in that mandatory pinned container; any application/readback failure or numeric defect blocks qualification.
- [ ] Retain native `option` output for nominal and refined values; prove parsing/display precision with real 44.2 output. If readings cannot substantiate values, stop with evidence and request a focused design revision; do not substitute requested settings for observed settings.
- [ ] Retain optional standard-precision characterization separately, without requiring it to fail on every build. Record compiler/library/image identities and unchanged synchronization commands. Physical skips count as unavailable qualification, never pass.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_cdr_solver_precision.py tests/backend/test_ngspice_cosim_integration.py tests/runtime/test_mixed_synchronization.py` with mandatory native tools in the pinned environment; expect all required cases pass.
- [ ] Commit: `test: qualify compiled CDR pulse responses at explicit precision`.

### Task 7: Deterministic full-CDR precision stability helper

**Files:** Create `tests/integration/cdr_precision_qualification.py`, `tests/integration/test_cdr_precision_qualification.py`; reuse `src/amsforge/verification/measure.py` and saved-run readers without modifying frozen measurement code.

**Interfaces:**
- `compare_precision(nominal: CDRRun, refined: CDRRun, nominal_measurements: dict, refined_measurements: dict) -> dict`: qualification schema 1.0, `status`, named check rows with values/limits/verdicts; numerical comparisons use spec limits, per-window high times computed from exact rational events.
- `write_precision_summary(path: Path, *, runs: tuple[dict, ...], comparisons: dict) -> None`: deterministic JSON with all three input/profile/observation/result identities. Runtime/memory metrics are evidence metadata, excluded from canonical verification results.

- [ ] Write `test_precision_limits_are_inclusive` with exact boundary and next-outside cases for 10 ppm, 5 ps peak/bias, 100 uV per sample, 1 pulse, 100 ps, and >=512 bits/zero errors. Assert different acquisition labels and unlocked runs fail; do not require identical recovery counts or global edge matching across precision profiles.
- [ ] Write `test_high_time_boundary_uses_rational_clipping`: compare equivalent rational denominators exactly at 100 ps and one rational increment above; assert same verdict for equivalent times and failure outside. Include pulses straddling window boundaries and initial high state.
- [ ] Write `test_precision_summary_binds_all_three_runs`: assert three distinct run/result identities, two declared profiles, per-check budgets/differences, missing/mismatched grid rejection, and deterministic serialization.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/integration/test_cdr_precision_qualification.py`; expect missing helper to fail.
- [ ] Implement the physical-only helper and exact high-time clipping; no public verify mode or seventh frozen family. Retain signed bias when computing differences, compare every corresponding grid sample, and express acquisition as the same 128 UI reporting window.
- [ ] Run the same command; expect pass. Commit: `test: add fixed CDR solver refinement qualification checks`.

### Task 8: Three full physical runs, regression, and acceptance record

**Files:** Modify `tests/integration/test_cdr_physical.py`, `tests/integration/cdr_precision_qualification.py`, `tests/integration/test_cdr_precision_qualification.py`, `README.md`, `docs/CDR_BENCHMARK.md`, `docs/PRD.md`, `docs/ROADMAP.md`, `docs/DEVELOPMENT_HANDOFF.md`; create `docs/acceptance/cdr-solver-precision.md`. Preserve `docs/acceptance/cdr-correlation.md` and older raw evidence.

**Interfaces:** Existing `test_cdr_physical_correlates_through_public_cli` selects nominal, nominal, refined profiles in that order; consumes Task 7's summary/comparison helpers. It retains every completed simulation and numerical verification, even if correlation fails.

- `run_measured_simulation(arguments: list[str], output: Path) -> dict` in `cdr_precision_qualification.py`: launches the current interpreter's public `python -m amsforge simulate` under `/usr/bin/time -v`, returns exit status, elapsed seconds, and child peak RSS KiB; preserves command/stdout/stderr/time files. No cumulative parent-process RSS substitution.

- [ ] Update the physical test first: append `--solver-profile` for each attempt; assert explicit audit evidence, all six passed families, 4097 real samples, complete source origin/input hashes, and actual applied tuple. Assert nominal event/grid files byte-identical and refined stability passes. Re-verify saved input and render JSON/text/Markdown deterministically. Write per-run summary immediately after each operation so failures retain context.
- [ ] Write `test_measured_simulation_preserves_failure_evidence` using an injected subprocess result: assert exit 1, recorded command/elapsed/RSS, retained logs, and no successful output claim. Run `PYTHONPATH=src:. python3 -m pytest -q tests/integration/test_cdr_precision_qualification.py`; the missing measurement helper must fail first. Keep the old standard-profile numerical failure as historical evidence, not a permanent failure in the routine gate.
- [ ] Implement the three-run harness and per-run child-process measurements using `/usr/bin/time -v` for RSS; preserve 1800 s simulation timeout. Required tool absence fails when `AMSFORGE_REQUIRE_NGSPICE_COSIM=1`. Verify frozen hashes before and after each run, including failures. Record partial attempts as incomplete, never qualifying.
- [ ] Run focused regression: `PYTHONPATH=src:. python3 -m pytest -q tests/frontend/test_cli.py tests/backend/test_ngspice_cosim_config.py tests/backend/test_ngspice_cosim_adapter.py tests/backend/test_ngspice_shared.py tests/integration/test_project_cli.py tests/verification tests/integration/test_cdr_precision_qualification.py tests/benchmarks tests/docs`. Expect all applicable cases pass; distinguish optional host skips.
- [ ] Run practical broad host regression: `PYTHONPATH=src:. python3 -m pytest -q --ignore=tests/backend/test_cdr_native_vco.py --ignore=tests/integration/test_cdr_physical.py`. Record the known raw native idtmod exclusion explicitly; existing container suites may be optional on host. Do not broaden exclusions to conceal new failures.
- [ ] Commit tested code before clean export: `test: run nominal repeat and refined CDR physical qualification`. Check clean Git status, then use `sh docker/prepare-context.sh`; build the exported context with unchanged `docker/Dockerfile.ci`, `AMSFORGE_REVISION` equal to full HEAD and `AMSFORGE_SOURCE_DIRTY_STATE=clean`. Record image ID and pinned base digest; no dirty mounts in qualification.
- [ ] Run mandatory analytic/audit tests first, then the full gate in the built image with OMP_NUM_THREADS=1 and writable ignored evidence mount. Use the container's installed package plus tests from its committed `/opt/amsforge/source`; record exact launch arguments, library identity, environment output, elapsed time and per-run peak RSS. Do not count copied old DUT traces as runs.
- [ ] For reproducible commands, bind an absolute ignored evidence directory to `/artifacts`, use a read-only image with writable `/tmp` tmpfs, `--entrypoint /bin/bash`, and working directory `/opt/amsforge/source`. Use `PYTHONPATH=/opt/amsforge/source/src:/opt/amsforge/source` for the image's committed source-package tests, matching prior acceptance. Run `python3 -m pytest -q -p no:cacheprovider tests/backend/test_cdr_solver_precision.py` followed by `python3 -m pytest -q -p no:cacheprovider tests/integration/test_cdr_physical.py --basetemp=/artifacts/physical`; disable bytecode writes. Set `AMSFORGE_REQUIRE_NGSPICE_COSIM=1`. Confirm pytest, `/usr/bin/time`, compiler, and native library before expensive execution; missing tools fail rather than trigger installs or skips. Save stdout/stderr and exit status. Installed-wheel behavior remains independently tested in Task 5.
- [ ] Require nominal runs 1/2: public simulate/verify/report success, six passed families, identical observation bytes. Require refined run 3: six passed families plus every Task 7 limit. Any failure preserves outputs and stops qualification; no profile/budget/model/native tuning without reviewed design revision.
- [ ] Write the new acceptance record with each run's exact tuples, native readbacks, six family values, refinement checks, frozen/input/model/result hashes, revisions, image/library IDs, commands, elapsed time/RSS, and retained evidence paths. Update public status only to the achieved gate; keep final Docker/Podman system acceptance, noise, release, and MVP incomplete.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q tests/docs tests/benchmarks/test_cdr_frozen.py` and `git diff --check`; expect pass. Commit: `docs: record CDR solver precision qualification evidence` (or a factual failure record if the gate fails).
- [ ] Review the whole branch using `superpowers:requesting-code-review` when an independent reviewer capability exists; otherwise perform a recorded whole-diff review and disclose that independent review is unavailable. Use `superpowers:verification-before-completion` before any success claim. Report implemented changes, executed tests, results, limitations, documentation, and next task in Japanese. Do not merge without authorization for this new branch.

## Plan self-review and handoff

Coverage: strict inputs/deck ownership (Task 1), actual native settings (Task 2), public API/read-once publication (Task 3), captured-run integrity (Task 4), schemas/reports/identity (Task 5), analytic physical proof (Task 6), fixed refinement limits (Task 7), repeated full physical acceptance and docs (Task 8). Five Review Focus conditions have owning tests. New signatures and evidence paths above are shared verbatim across tasks.

Native execution is recommended: these tasks share adapter, execution, and evidence interfaces, and this session exposes no subagent dispatch tool. If an independent reviewer cannot be invoked, do not claim independent review took place. Written plan review and execution-method selection are required before Task 1 or new product probes.
