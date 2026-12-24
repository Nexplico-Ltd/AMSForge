# M4 CDR Correlation and Public Verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure the frozen CDR run against its independent reference and expose reproducible public `verify` and `report` commands.

**Architecture:** Capture execution input evidence, validate saved runs and the frozen reference, measure six CDR families independently of the analog backend, and publish a versioned verification result. Render standalone text/Markdown from that result without simulation or remeasurement.

**Tech Stack:** Python 3.11+, standard-library dataclasses/Fraction/JSON/SHA-256, pytest, existing atomic publication helpers, pinned OpenVAF/ngspice CI image for physical validation.

**Spec:** `docs/superpowers/specs/2026-09-30-m4-cdr-correlation-design.md`, approved by the user on 2026-09-30.

**Execution status:** Tasks 1-6 are implemented and committed. Task 7 has
measured and retained physical failure evidence and completed host regression,
public-command validation, documentation, and self-review. Physical correlation
qualification remains incomplete: frequency, Vctrl, and activity fail the frozen
policy, and the mandatory gate stops before the second source simulation. See
`docs/acceptance/cdr-correlation.md` and the ignored execution ledger for actual
commands and results. The step checkboxes below retain the original plan.

## Global Constraints

- First profile: frozen nominal six-source CDR, schema 1.11, ADR-019/020.
- Horizon 4096 UI; UI 1 ns; 4097 actual Vctrl samples; zero event-time tolerance.
- Half-open 128 UI windows; four-window steady tail and acquisition persistence; at least 512 postlock bits.
- Read limits from the frozen policy: 128 ns acquisition, 100 ppm frequency, separate 50 ps phase peak/bias, 10 pulses and 1 ns high-time difference per signal per window, zero bit errors.
- Vctrl requires both `abs(dut-reference) <= absolute + relative*abs(reference)` and `abs(dut-reference) <= engineering_limits.control_volts` (1 mV, 1%, 1 mV).
- Preserve all frozen source, measurement, policy, stimulus, golden, convergence, and reference provenance bytes.
- No fabricated phase samples, resampling, reference regeneration, tolerance widening, or additional edge-by-edge DUT acceptance gate.
- Installed commands import neither `benchmarks` nor `tests`, and start no analog tool.
- Verification exit codes: 0 pass, 1 numerical failure, 2 invalid/unverifiable input or processing failure. Report exit codes: 0 rendered, 2 error.
- Canonical finite results; no current timestamp, random identifier, output destination, or added checkout path.
- New output destinations only; atomic publication; no partial result on input or processing failure.
- Follow AGENTS.md task summaries, English project text/license headers, test-first semantics, and small commits.

## Review Focus

- Relocated or removed original checkouts: verify saved snapshots without consulting manifest absolute paths (Tasks 1/2).
- Paths containing spaces, non-ASCII characters, traversal, or dangling symlinks: valid paths work; unsafe input references and existing output links fail without overwrite (Tasks 1/2/6).
- Input mutation after loading: capture bytes once and validate/measure that snapshot; hashes must describe precisely the consumed bytes (Tasks 1/2).
- Equal-time initializer, edge, and repeated data-decision records: distinguish initialization from real transitions and preserve decision multiplicity (Task 3).
- Modified saved results: report rejects inconsistent check/metric/overall statuses and malformed dimensions before writing any output (Tasks 5/6).

## File Structure and Dependencies

- Modify `src/amsforge/project.py`: retain captured project manifest bytes alongside captured source bytes.
- Create `src/amsforge/cdr_evidence.py`: snapshot original CDR inputs and serialize artifact hash inventory; integrate in `project_commands.py` only for CDR observation runs.
- Create `src/amsforge/verification/{__init__,model,jsonio,reference,inputs,identity,measure,compare,result,report,publish,commands}.py`.
- `model.py` owns immutable captured-input records and `VerificationError`; `jsonio.py` strict finite JSON and canonical encoding; `reference.py` frozen-bundle checks; `inputs.py` saved-run checks; `identity.py` verifier identity.
- `measure.py` computes benchmark quantities; `compare.py` judges policy limits; `result.py` owns schema 1.0 and validation; `report.py` presentation; `publish.py` atomic outputs; `commands.py` orchestration.
- Modify `src/amsforge/cli.py` to dispatch the two commands before source/project argument validation.
- Tests: `tests/verification/` owns host tests and reusable fixtures; extend existing project and CDR physical tests for capture and real public verification.
- Tasks execute in order: 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7. Keep native inline execution from the preceding work; no subagent tool is available.

Before coding, read README, PRD, ARCHITECTURE, DECISIONS, this spec/plan, and existing tests cited below. Create an isolated worktree at execution time. Track task evidence in `.superpowers/sdd/2026-09-30-m4-cdr-correlation/progress.md`; raw evidence stays ignored.

### Task 1: Preserve CDR Execution Input Evidence

**Files:** Modify `src/amsforge/{project,project_commands}.py`; create `src/amsforge/cdr_evidence.py`, `tests/verification/test_evidence.py`; extend `tests/integration/test_project_cli.py`.

**Interfaces:**
- Append `ProjectInput.manifest_content: bytes = b''` for constructor compatibility; `load_project` fills it from the same read used to compute the manifest digest.
- Add `capture_cdr_inputs(input: ProjectInput, *, bridge_bytes: bytes, deck_bytes: bytes, policy_bytes: bytes | None) -> dict[str, bytes]`.
- Return original bytes at `inputs/project.json`, `inputs/bridges.json`, `inputs/testbench.cir`, `inputs/source/<frozen-name>.vams`, and optional `inputs/policy.json`.
- Add manifest `cdr_input_evidence = {'schema_version': '1.0', 'artifacts': {logical_path: sha256}}` from those exact bytes. Existing `bridges.json` remains resolved configuration.

- [ ] **Step 1: Write failing evidence tests.** Name `test_cdr_snapshots_original_inputs`, `test_captured_project_bytes_survive_mutation`, `test_cdr_snapshot_failure_publishes_nothing`, and `test_non_cdr_artifacts_unchanged`. Assert original bridge digest matches `bridges_sha256`, resolved bridges need not equal original bytes, all six source digests match captured sources, and mutated disk files never replace captured bytes. Exercise a checkout path containing spaces/non-ASCII; reject missing manifest bytes or a digest mismatch rather than reread changed data.
- [ ] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_evidence.py tests/integration/test_project_cli.py`; expect missing capture interface or evidence assertions to fail.
- [ ] **Step 3: Implement capture and staging integration.** Validate the six logical paths in captured project JSON, map each source by captured project-relative identity, and preserve the original content. Store evidence inside the existing private stage before manifest publication. Do not copy live source paths or alter compilation input. Optional policy absence is recorded by absence; later verification supplies and hashes the frozen comparison policy separately.
- [ ] **Step 4: Run GREEN.** Repeat Step 2 plus `tests/benchmarks/test_cdr_observations.py` and existing project loader tests discovered with `rg --files tests | rg project`. Assert unchanged non-CDR behavior and atomic failure cleanup.
- [ ] **Step 5: Commit.** Stage only Task 1 files, run `git diff --cached --check`, and commit `feat: preserve CDR execution input evidence`.

### Task 2: Validate Frozen Reference and Saved Run Inputs

**Files:** Create verification `__init__.py`, `model.py`, `jsonio.py`, `reference.py`, `inputs.py`, `identity.py`; create `tests/verification/{conftest,test_reference,test_inputs,test_identity}.py`.

**Interfaces:**
- `VerificationError(ValueError)` represents explicit input/processing diagnostics.
- Frozen dataclass `CapturedArtifact(name: str, content: bytes, sha256: str)` and `ReferenceBundle(policy: dict, stimulus: tuple[dict, ...], golden: dict, provenance: dict, artifacts: tuple[CapturedArtifact, ...])`.
- Frozen dataclass `CDRRun(manifest: dict, events: tuple[dict, ...], vctrl: tuple[dict, ...], artifacts: tuple[CapturedArtifact, ...])`; nested dictionaries are owned snapshots, never caller aliases.
- `load_reference(root: Path) -> ReferenceBundle`, `load_cdr_run(root: Path, reference: ReferenceBundle) -> CDRRun`.
- `strict_json(content: bytes, label: str) -> object`, `canonical_json(value: object) -> bytes` (sorted compact JSON, finite, UTF-8, final newline).
- `verifier_identity() -> dict`: package/Python version, algorithm `cdr-correlation-v1`, revision, and deterministic verification-module digest inventory. Resolve revision from explicit `AMSFORGE_REVISION`, or the Git repository containing the loaded source package, never arbitrary cwd. Missing/invalid revision fails.

- [ ] **Step 1: Write failing validators.** `test_product_frozen_checks_match_independent_verifier` accepts the unchanged bundle and rejects modified source, policy, golden, convergence, or reference scripts. `test_saved_run_verifies_after_checkout_removal` uses Task 1 snapshots. `test_original_and_resolved_bridge_evidence_checked` validates original hash and resolved IR bindings. `test_inputs_read_once` mutates files after capture and asserts consumed hashes/bytes remain aligned. Parametrize duplicate keys, nonfinite numbers, unknown schemas, missing origins, missing metadata, unsafe paths/symlinks, and observation digest mismatch. Identity tests reject placeholder revision strings and prove cwd does not select a different repository.
- [ ] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_reference.py tests/verification/test_inputs.py tests/verification/test_identity.py`; confirm failures are the absent validators.
- [ ] **Step 3: Implement strict byte-snapshot validation.** Reproduce frozen verifier hash and uncertainty checks without importing it. Require exact logical input set, source-tree hash and project identity, full horizon/UI, complete meaningful tool/container/revision/library/strategy metadata, input evidence and observation digests. Cross-check IR, origin map, source identities, resolved bridges and original deck/config with the supported CDR profile using existing parsers. Require original bindings/settings to match `reference/../bridges.json` and `testbench.cir` read from the explicit bundle root; hash these execution-profile inputs separately because frozen reference provenance does not list them. An optional captured policy must match the comparison policy; absence is not substituted with a claimed execution-policy hash. Reject legacy runs lacking snapshots with an actionable rerun diagnostic.
- [ ] **Step 4: Run GREEN.** Repeat Step 2 plus `PYTHONPATH=src:. python3 -m pytest -q tests/benchmarks/test_cdr_frozen.py tests/verification/test_evidence.py`. Validate finite golden measurements and complete dimensions before returning a bundle. Check hash inventory includes every consumed artifact; diagnostics name logical file/field.
- [ ] **Step 5: Commit.** Stage Task 2 files, check staged whitespace, and commit `feat: validate frozen CDR references and saved execution evidence`.

### Task 3: Deterministic Product CDR Measurement

**Files:** Create `src/amsforge/verification/measure.py`, `tests/verification/test_measure.py`; extend `tests/verification/conftest.py`.

**Interfaces:** Consume `CDRRun` and `ReferenceBundle`; produce `measure_cdr_run(run: CDRRun, reference: ReferenceBundle) -> dict` with frozen measurement field names, units, per-window values, and Vctrl trajectory. No phase sample field is added.

- [ ] **Step 1: Write failing oracle and observation tests.** `test_product_measurements_match_frozen_oracle` converts golden records to product change observations with explicit baselines, compares all measurement fields to `benchmarks.cdr.measure.measure_cdr` invoked only by tests, and asserts 32 windows/4097 control values. Add `test_equal_time_initializer_and_repeated_decisions`, `test_observed_input_matches_every_stimulus_bit`, `test_window_spanning_pulse_clipped`, `test_nearest_edge_tie_uses_earlier_edge`, `test_unlocked_run_has_no_postlock_measurements`, and `test_locked_short_postlock_is_measured_for_failure`. Missing states/edges, bad order, extra/missing decisions, duplicate grid times, and nonfinite observations must raise `VerificationError`.
- [ ] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_measure.py`; confirm absent measurement implementation is the cause.
- [ ] **Step 3: Implement the independent product measurement flow.** Use exact rational windows and edge pairing, established-state carry forward validated against stimulus, and operation-tag initializer filtering. Preserve every rising-edge decision even if data does not change. Use frozen frequency, phase, activity, acquisition and latency definitions. For valid unlocked runs return null acquisition and reasoned unavailable recovery, retaining other measurements. Do not throw an input error solely for too few postlock bits; Task 4 reports numerical failure.
- [ ] **Step 4: Run GREEN.** Run Step 2 and `PYTHONPATH=src:. python3 -m pytest -q tests/benchmarks/test_cdr_measure.py tests/benchmarks/test_cdr_observations.py tests/verification/test_inputs.py`. Assert canonical repeated measurements and prove no synthetic phase is supplied.
- [ ] **Step 5: Commit.** Stage Task 3 files and commit `feat: measure saved CDR observations with frozen definitions` after staged diff review.

### Task 4: Six-Family Comparison and Explicit Numerical Failure

**Files:** Create `src/amsforge/verification/compare.py`, `tests/verification/test_compare.py`.

**Interfaces:** `compare_cdr(dut: dict, reference: ReferenceBundle) -> dict` returns six family records named `acquisition`, `frequency`, `phase`, `control`, `activity`, `recovered_data`. Each contains `status` (`passed`, `failed`, `unavailable`) and uniquely named `checks` with units, DUT/reference values, difference, limits, status, and reason. Compare against `reference.golden['measurements']`.

- [ ] **Step 1: Write failing boundary tests.** `test_all_families_pass_exact_reference`; parametrize each limit at equality and one representable float beyond equality using `math.nextafter`. Test phase bias independently from peak, UP/DN and every window separately, and both Vctrl inequalities. `test_window_failures_cannot_cancel_in_aggregate` injects opposite changes in adjacent windows. `test_acquisition_difference_allows_different_recovery_counts` accepts different valid postlock counts; `test_no_lock_is_failure_with_unavailable_recovery` and `test_too_few_bits_fails_recovery` require explicit reasons. Reference-corruption errors remain distinct from DUT numerical failure.
- [ ] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_compare.py`; expect absent comparison implementation.
- [ ] **Step 3: Implement comparison with per-check evidence.** Read each independent limit from policy; keep signed measured values but absolute differences. Generate control checks for all 4097 points and separate comparison/engineering limits. Emit count and high-time checks for both signals in each window. Apply lock and minimum-bit guards and zero-error requirement. Do not impose reference edge counts or equal recovered-bit counts as extra gates.
- [ ] **Step 4: Run GREEN.** Repeat Step 2 plus `tests/verification/test_measure.py`. Confirm all families must pass; no unavailable check can count as passing.
- [ ] **Step 5: Commit.** Stage only Task 4 files and commit `feat: judge six CDR metric families against frozen budgets`.

### Task 5: Versioned Results and Standalone Reports

**Files:** Create `src/amsforge/verification/{result,report}.py`, `tests/verification/{test_result,test_report}.py`.

**Interfaces:**
- `build_verification(run: CDRRun, reference: ReferenceBundle, dut: dict, families: dict, identity: dict) -> dict` produces schema `1.0`, profile `cdr-nominal-4096ui-v1`, `status`, `families`, `dut_measurements`, `reference_measurements`, and `provenance` with `execution`, `verifier`, `run_artifacts`, `reference_artifacts`.
- `validate_verification(value: object) -> dict` returns validated owned data; `render_verification(value: dict, *, format: str) -> str` supports `text`/`markdown`, newline-terminated English.

- [ ] **Step 1: Write failing result/report tests.** `test_result_preserves_execution_and_verifier_identities` distinguishes revisions and native identities. `test_result_bytes_ignore_output_location` excludes added checkout/destination paths while preserving raw artifact digests and origin identity. `test_report_renders_without_original_inputs` removes run/reference inputs and asserts all six rows, units, limits, reasons, and provenance still render. Parametrize status tampering, duplicate/missing check IDs, wrong dimensions, null without reason, unsupported schema/profile, and unsafe Markdown/path text; reject malformed structure and escape display text.
- [ ] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_result.py tests/verification/test_report.py`; expect absent result/render interfaces.
- [ ] **Step 3: Implement result construction, validation, and presentation.** Normalize added provenance to logical artifact names; recorded source origins retain their evidence identity inside hashed artifacts. Validate family/check sets, numeric fields and units, policy-derived check dimensions, overall status, unavailable reasons, and measurement/check consistency. Treat saved JSON as structured untrusted input; `report` never resolves recorded source paths or loads original files. Show summaries and failing checks prominently, with detailed windows/control evidence available in JSON.
- [ ] **Step 4: Run GREEN.** Repeat Step 2 plus all existing `tests/verification`. Confirm canonical finite encoding, repeated report bytes, and self-contained numerical-failure rendering.
- [ ] **Step 5: Commit.** Stage Task 5 files and commit `feat: serialize and render versioned CDR verification results`.

### Task 6: Public CLI and Atomic Publication

**Files:** Create `src/amsforge/verification/{publish,commands}.py`, `tests/verification/{test_publish,test_cli}.py`; modify `src/amsforge/cli.py`.

**Interfaces:**
- `publish_verification(destination: Path, result: dict) -> None` publishes only `verification.json` using existing no-replace directory utility.
- `publish_report(destination: Path, rendered: str) -> None` writes a same-parent temporary file and atomically hard-links it to a new final path, cleaning its temporary file on all exits.
- `run_verify(run_dir: Path, reference_dir: Path, output_dir: Path) -> int`; `run_report(verification_dir: Path, *, format: str, output: Path | None) -> int`.
- Extend `main` with required `verify RUN_DIR --reference DIR --output-dir DIR` and `report VERIFY_DIR --format {text,markdown} [--output FILE]`; dispatch before old source/project checks.

- [ ] **Step 1: Write failing CLI/publication tests.** `test_verify_pass_exit_zero`, `test_verify_numerical_failure_publishes_exit_one`, `test_verify_input_error_exit_two_no_output`, `test_report_failed_verification_exit_zero`, and `test_report_error_exit_two_no_output`. Test stdout default text, Markdown output, spaces/non-ASCII paths, missing parent, existing directory/file/dangling link, destination created during publication, and injected write failure. Assert no overwrite, staging cleanup, unchanged run/reference hashes, and no analog-tool subprocess. Run an installed-wheel smoke test from a cwd without repo `benchmarks`/`tests` access, supplying explicit fixture directories and verifier identity.
- [ ] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification/test_publish.py tests/verification/test_cli.py`; expect unrecognized commands/missing services.
- [ ] **Step 3: Implement orchestration and dispatch.** Capture/validate inputs and identity, measure, compare, build/validate/serialize, then publish. Catch explicit validation, filesystem, JSON/encoding and processing failures into actionable stderr and exit 2; numerical failure publishes complete evidence and returns 1. Report validates the saved file before stdout or atomic file output. Do not refactor unrelated CLI behavior.
- [ ] **Step 4: Run GREEN and CLI compatibility.** Run Step 2, installed-wheel smoke test, then `PYTHONPATH=src:. python3 -m pytest -q tests/frontend/test_cli.py tests/backend/test_cli.py tests/ir/test_ir_cli.py tests/integration/test_project_cli.py tests/integration/test_mixed_cli.py tests/verification`. All focused checks must pass; package smoke cannot succeed through repository import leakage.
- [ ] **Step 5: Commit.** Stage Task 6 files and commit `feat: expose atomic CDR verify and report commands`.

### Task 7: Real CDR Correlation Evidence and Documentation

**Files:** Extend `tests/integration/test_cdr_physical.py`; modify `README.md`, `docs/{PRD,ROADMAP,CDR_BENCHMARK,DEVELOPMENT_HANDOFF}.md`, `benchmarks/cdr/README.md`; create `docs/acceptance/cdr-correlation.md`; update plan/ledger status with actual results.

**Interfaces:** Consume public Task 6 commands and Task 1 evidence. Keep existing full-source horizon, solver policy, two-run observation determinism and mandatory-tool behavior. Add verification directories separate from execution directories.

- [ ] **Step 1: Add a failing physical correlation integration case.** `test_cdr_physical_correlates_through_public_cli` verifies each new full-horizon run against the frozen bundle, renders Markdown, and checks all six statuses, real provenance/hashes, and retained input snapshots. Verify the same saved run twice in separate verification destinations and assert identical JSON/report bytes. Between distinct simulation runs, compare measurements and family outcomes separately from provenance: raw manifest hashes can differ because execution paths differ. Require exact command success only after actual correlation passes. Verify frozen hashes before and after. Use the existing physical fixture/run pair rather than adding redundant full runs. A numerical failure retains the verification artifact and makes the acceptance assertion fail; do not reinterpret it as execution failure.
- [ ] **Step 2: Run focused host regression and commit gate tests.** `PYTHONPATH=src:. python3 -m pytest -q tests/verification tests/benchmarks tests/integration/test_project_cli.py tests/docs`; document optional tool/interpreter skips. Commit gate assertions before exporting a clean acceptance snapshot; use an accurate test-definition commit message rather than claiming acceptance.
- [ ] **Step 3: Build a clean pinned CI image and run the mandatory physical gate.** Use `sh docker/prepare-context.sh` and unchanged `docker/Dockerfile.ci`, recording the exact committed revision and clean-state build arguments from `docs/CONTAINER_RUNTIME.md`. Run `python3 -m pytest -q tests/integration/test_cdr_physical.py` inside the new image with `AMSFORGE_REQUIRE_NGSPICE_COSIM=1`, source-package PYTHONPATH, a writable `/artifacts` mount, and immutable `AMSFORGE_REVISION`. Save both complete verification JSONs/Markdown, image/library identities, commands, elapsed time/RSS, and logs under ignored ledger evidence. Preserve the existing 1800 s simulation timeout. Numerical failure requires diagnosis under the approved semantics; do not modify frozen data or relax any budget.
- [ ] **Step 4: Run applicable broader regression and review.** `PYTHONPATH=src:. python3 -m pytest -q --ignore=tests/backend/test_cdr_native_vco.py`; retain raw-native failure characterization separately. If tests need unavailable native tools, record skips separately from the mandatory physical result. Review all staged code and public documentation; use an independent reviewer only if available and authorized, otherwise explicitly report self-review. Confirm all consumed frozen hashes unchanged and no generated artifacts staged.
- [ ] **Step 5: Record measured outcome, documentation, and commit.** Describe public arguments, exit codes, evidence schema, strict legacy-run rejection, Vctrl dual limits, and comparison-profile limits. Correct obsolete non-frozen execution-failure prose while retaining native-path defect history. Add actual six-family values/limits/statuses and exact evidence identities to the acceptance record. Do not claim clean Docker/Podman final acceptance, release readiness, or MVP completion. `git diff --check` must pass. Commit `feat: document qualified CDR correlation and verification workflow` only if qualified; otherwise use an accurate failure-evidence message and leave acceptance work incomplete.

## Self-Review and Execution Handoff

Coverage: Task 1 closes saved-input evidence gaps; Task 2 covers reference/run
integrity, identities and profile qualification; Task 3 preserves frozen
measurement definitions without phase fabrication; Task 4 covers every
numerical condition; Task 5 covers schema/provenance/standalone rendering;
Task 6 covers public commands and atomic failure; Task 7 covers physical
correlation and accurate documentation. Every Review Focus item has an owning
test. Interfaces use the same record/function names throughout. No runtime
language semantics, IR schema, analog solver controls, or frozen baseline
changes are planned.

The saved-run evidence gap is an implementation requirement of the approved
spec, not permission to reinterpret old artifacts as verified. A fresh run is
required for the physical correlation checkpoint. Input hashes demonstrate
consistency, not signed authenticity. Later Docker/Podman system acceptance
must evaluate all v0.4 criteria independently of this checkpoint.

Review this plan before implementation. Preserve native inline execution from
the preceding plan; create the worktree and ledger at execution time. Use
`superpowers:executing-plans` only after the user approves this written plan.
