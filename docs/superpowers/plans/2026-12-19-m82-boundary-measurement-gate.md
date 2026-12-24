# M8.2 Boundary Measurement Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure how much simulation-loop wall time the Rust/ngspice worker spends at the ngspice boundary (halt/resume plus callbacks), apply the frozen 30% gate on the RC feedback workload, and record a proceed/no-go verdict.

**Architecture:** A diagnostic-only, thread-local span recorder (`boundary.rs`) attributes loop time to non-overlapping categories by self-time accounting. `NativeNgspice::advance` and the ngspice callbacks open spans; `worker::run` writes a JSON report only when `AMSFORGE_BOUNDARY_TIMING_FILE` is set. A pure-Python analysis module applies the gate, slope fit and validation checks; a runner script drives the existing M7.1 `workloads` fixtures through the native CLI.

**Tech Stack:** Rust 1.75 (`native/cosim-worker`, `std::time::Instant`, serde_json), Python 3.12 + pytest (`scripts/performance`, `tests/performance`), run through `scripts/nix-run`.

**Spec:** `docs/superpowers/specs/2026-12-19-m82-boundary-measurement-gate-design.md`

## Global Constraints

- Gate threshold: `boundary = halt_resume + callback` is at least **0.30** of simulation-loop wall time on the RC feedback workload, as the median over repeated trials; frozen in code and committed before any measurement is taken.
- Denominator is simulation-loop time (after `adapter.initialize()` returns until `execute` ends); end-to-end share is reported, not gated. `event_runtime` is reported, not counted toward the gate.
- Instrumentation is off by default and diagnostic-only; ordinary result bytes (including `manifest.json`) are identical with diagnostics off and on.
- At least 5 repeated trials per cell; raw samples and quartiles retained; ngspice, OpenVAF, library SHA-256 and environment identity recorded.
- No tolerance, golden file or reference data is modified; no production semantics, ordering or fallback behavior changes.
- Docs, comments and commit messages in English. Commit trailers: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01G6mCSXG7PxPF3x4t4Qx57p`.
- Run tests via `scripts/nix-run`; heavy runs sequential; native builds `-j 2`.

## Review Focus

- A report file path that already exists: the run must fail before simulating, not overwrite (Task 3).
- A run that errors mid-loop (`?` return inside an open span): spans must still pop; no report is written and the runner treats the trial as failed, never as zero time (Tasks 1, 2, 5).
- Zero `advance` calls or zero loop time: shares are reported unavailable, not NaN or a divide-by-zero (Task 4).
- Callbacks arriving on a thread with no active recorder: they must not be silently lost; the integration test asserts a nonzero callback count (Task 2).
- Sweep with fewer than 3 distinct event counts or a constant x: slope fit raises a clear error, not NaN (Task 4).

---

### Task 1: Span recorder and spec refinement

The code reality differs from the spec's wording: ngspice runs synchronously inside `ngSpice_Command("resume")` with breakpoints and callbacks firing inside it; there is no `bg_halt` in the advance loop. Categories are therefore defined as below and the spec is amended.

**Files:**
- Create: `native/cosim-worker/src/boundary.rs`
- Modify: `native/cosim-worker/src/lib.rs` (add `pub mod boundary;`)
- Modify: `docs/superpowers/specs/2026-12-19-m82-boundary-measurement-gate-design.md` (category table)

**Interfaces:**
- Produces (all in `amsforge_cosim_worker::boundary`):
  - `pub enum Category { EventRuntime, Other, HaltResume, Solver, Callback }` with `pub fn name(self) -> &'static str` returning `"event_runtime" | "other" | "halt_resume" | "solver" | "callback"`.
  - `pub struct Recorder` with `pub fn new(clock: Box<dyn FnMut() -> u64>) -> Recorder` (starts with `EventRuntime` as the base category), `pub fn enter(&mut self, c: Category)`, `pub fn exit(&mut self)`, `pub fn finish(self) -> BoundaryReport`.
  - `pub struct CategoryTotals { pub ns: u64, pub count: u64 }` and `pub struct BoundaryReport { pub schema_version: String /* "1.0" */, pub loop_ns: u64, pub categories: BTreeMap<String, CategoryTotals> }`, both `Serialize`.
  - Thread-local API: `pub fn begin()`, `pub fn span(c: Category) -> Span` (RAII; inert when no recorder is active on this thread), `pub fn finish() -> Option<BoundaryReport>`.

**Semantics:** every transition charges the time since the previous transition to the category on top of the stack, so category `ns` sum to `loop_ns` exactly. `count` is the number of spans entered (for `Other`, the number of `advance` calls; the base category count is 1).

- [ ] **Step 1: Write failing unit tests** in `boundary.rs` `#[cfg(test)]` with a scripted clock (`Vec<u64>` popped in order): `nested_spans_charge_self_time_to_innermost` (enter Other@10, Solver@20, Callback@25, exit@30, exit@50, exit@60 gives callback 5, solver 5+... assert exact per-category ns), `category_ns_sum_to_loop_ns`, `counts_equal_spans_entered`, `exit_on_early_return_pops_via_guard` (a closure returning `Err` through `?` while a `Span` is live; afterwards the stack is back to base), `span_is_inert_without_begin`.
- [ ] **Step 2:** Run `scripts/nix-run cargo test --manifest-path native/cosim-worker/Cargo.toml boundary -j 2`. Expected: FAIL to compile (module missing).
- [ ] **Step 3:** Implement `boundary.rs` per the interface. The thread-local holds `RefCell<Option<Recorder>>`; `begin()` panics if already active only in debug via `debug_assert!`; the real clock is `Instant`-based nanoseconds since `begin()`. `Span::drop` calls `exit`.
- [ ] **Step 4:** Re-run the same command. Expected: PASS.
- [ ] **Step 5:** Amend the spec's Instrumentation table: `solver` = self-time inside the `resume` command excluding callbacks (includes ngspice's fixed per-resume cost; that cost is separated only by the density sweep); `halt_resume` = the per-advance breakpoint, discontinuity-notification and command-history round trips around `resume`; `callback` = ngspice-invoked callbacks; `event_runtime` = coordinator time outside `advance` (includes output writing); `other` = `advance` self-time not otherwise attributed. Replace the `bg_halt` wording.
- [ ] **Step 6: Commit** `boundary.rs`, `lib.rs` and the spec.

### Task 2: Instrument the adapter and callbacks

**Files:**
- Modify: `native/cosim-worker/src/ngspice/adapter.rs` (`advance`, around lines 451-500)
- Modify: `native/cosim-worker/src/ngspice/callbacks.rs` (`send_data`, `sync`, `voltage`, `current`)
- Modify: `native/cosim-worker/src/coordinator.rs` (`execute`)
- Test: `native/cosim-worker/tests/ngspice_adapter.rs`

**Interfaces:**
- Consumes: Task 1 `boundary::{begin, span, finish, Category}`.
- Produces: with `boundary::begin()` called before use, an adapter run populates a report whose `other.count` equals the number of `advance` calls and `solver.count` equals the number of `resume` commands.

- [ ] **Step 1: Write failing integration test** `boundary_report_attributes_a_native_run` in `tests/ngspice_adapter.rs` reusing `config()` and the existing drive helper of that file: call `boundary::begin()`, run the fixture to completion, `boundary::finish()`; assert `categories` sum to `loop_ns`, `callback.count > 0`, `solver.ns > 0`, `other.count >= 1`, `solver.count >= other.count`. Add `boundary_span_pops_when_advance_errors`: force `advance` to fail with a limit in the past; assert `finish()` still returns a report whose category totals sum to `loop_ns`.
- [ ] **Step 2:** Run `scripts/nix-run cargo test --manifest-path native/cosim-worker/Cargo.toml --test ngspice_adapter boundary -j 2`. Expected: FAIL (no spans recorded).
- [ ] **Step 3:** Implement: `advance` opens `Other` for its whole body; `stops`, `notify_discontinuity` and `clear_command_history` calls open `HaltResume`; the `library.command("resume")` call opens `Solver`; each callback body opens `Callback`. In `execute`, call `boundary::begin()` immediately after the `initial.time != zero` check and leave `finish` to the caller (Task 3).
- [ ] **Step 4:** Re-run. Expected: PASS. Then run `scripts/nix-run cargo test --manifest-path native/cosim-worker/Cargo.toml -j 2`. Expected: whole worker suite passes unchanged.
- [ ] **Step 5: Commit** the four files.

### Task 3: Report output through an environment variable

**Files:**
- Modify: `native/cosim-worker/src/boundary.rs` (add `report_path_from_env`, `write_report`)
- Modify: `native/cosim-worker/src/worker.rs` (`run`, around line 127)
- Test: unit tests in `boundary.rs`; `native/cosim-worker/tests/output.rs` for the worker path

**Interfaces:**
- Produces: `pub fn report_path_from_env() -> Result<Option<PathBuf>, WorkerError>` (reads `AMSFORGE_BOUNDARY_TIMING_FILE`; error if the path already exists or its parent is missing) and `pub fn write_report(path: &Path, report: &BoundaryReport) -> Result<(), WorkerError>` (`create_new`, sorted-key JSON plus newline).

- [ ] **Step 1: Write failing tests:** `report_path_absent_when_variable_unset`, `existing_report_path_is_rejected_before_run`, `write_report_refuses_overwrite`, and in `tests/output.rs` `ordinary_result_is_identical_with_and_without_timing_file` (run the existing output fixture twice, once with the variable pointing outside the result directory; assert every file in the result directory is byte-identical, including `manifest.json`, and that the timing file exists only in the second run).
- [ ] **Step 2:** Run `scripts/nix-run cargo test --manifest-path native/cosim-worker/Cargo.toml -j 2 boundary output`. Expected: FAIL.
- [ ] **Step 3:** Implement. In `worker::run`, resolve the path first and fail before any simulation work if invalid; after a successful `coordinator.run`, call `boundary::finish()` and `write_report`. On error paths write nothing.
- [ ] **Step 4:** Re-run, then the full worker suite. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 4: Analysis module with the frozen gate

**Files:**
- Create: `scripts/performance/m82_boundary_analysis.py`
- Test: `tests/performance/test_m82_boundary_analysis.py`

**Interfaces:**
- Produces:
  - `GATE_THRESHOLD = 0.30` and `GATE_WORKLOAD = "m82-rc-feedback"`.
  - `shares(report: dict) -> dict` with keys `lower` (= `(halt_resume+callback)/loop_ns`), `upper` (= lower plus `other`), `event_runtime`, `solver`; raises `ValueError` when `loop_ns == 0` or `other.count == 0` ("unavailable").
  - `verdict(reports: list[dict]) -> str` returning `"PROCEED"` if the median `lower` is at least the threshold, `"NO_GO"` if the median `upper` is below it, otherwise `"INCONCLUSIVE"`.
  - `overhead_check(off_wall: list[float], on_wall: list[float]) -> dict` with `accepted: bool`; tolerance is `max(IQR(off), 0.01*median(off))`; needs at least 5 samples per arm.
  - `slope(points: list[tuple[int, float]]) -> dict` least-squares `{"slope": float, "intercept": float}`; raises `ValueError` for fewer than 3 distinct x values.
  - `quartiles(values: list[float]) -> dict` with `min, q1, median, q3, max`.

- [ ] **Step 1: Write failing tests:** `test_threshold_is_frozen` (asserts `GATE_THRESHOLD == 0.30`), `test_shares_sum_to_one_with_event_runtime_and_solver`, `test_verdict_proceed_at_exactly_threshold`, `test_verdict_no_go_when_upper_below_threshold`, `test_verdict_inconclusive_when_bounds_straddle`, `test_zero_loop_time_is_unavailable`, `test_overhead_check_rejects_shift_beyond_spread`, `test_overhead_check_requires_five_samples`, `test_slope_exact_line`, `test_slope_needs_three_distinct_x`.
- [ ] **Step 2:** Run `scripts/nix-run python -m pytest tests/performance/test_m82_boundary_analysis.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement with the standard library only (`statistics`).
- [ ] **Step 4:** Re-run. Expected: PASS.
- [ ] **Step 5: Commit.** This commit freezes the gate before any measurement.

### Task 5: Measurement runner

**Files:**
- Create: `scripts/performance/m82_boundary.py`
- Test: `tests/performance/test_m82_boundary_runner.py`

**Interfaces:**
- Consumes: `workloads.materialize(scenario, dir)`, `workloads.simulation_argv(scenario, inputs, output)`, `workloads.check_semantics(scenario, run)`, `amsforge.performance.model.Scenario`, Task 4 functions.
- Produces:
  - `SCENARIOS`: `Scenario("m82-rc-feedback","mixed",4000000,10000,1)` (the M7.1 `mixed-center` parameters) plus density variants `m82-rc-delay-1000` (delay 1000), `m82-rc-delay-100000` (delay 100000), `m82-rc-horizon-2000000` (horizon 2000000).
  - `run_trial(scenario, diagnostics: bool, workdir: Path) -> dict` running `python -m amsforge ... --cosim-backend rust-native` with `AMSFORGE_BOUNDARY_TIMING_FILE` set only when `diagnostics`; returns `wall_seconds`, `report` (parsed JSON or `None`), `status`. A trial with `diagnostics` and no report is `status="failed"`, never zero.
  - `main(argv)`: `--artifacts DIR --repeats N (default 5)`; writes raw samples, quartiles, gate verdict, overhead check, slope and toolchain identity to `DIR/m82-boundary.json` (`create_new`), and runs `check_semantics` on every trial.

- [ ] **Step 1: Write failing tests:** pure-logic `test_failed_diagnostic_trial_without_report_is_not_zero` (monkeypatched subprocess), `test_scenarios_include_gate_workload`, `test_main_refuses_existing_artifact_file`, and a physical `test_runner_produces_report_with_native_worker` that skips unless `AMSFORGE_NATIVE_COSIM_WORKER` is set; it runs one diagnostics trial of `m82-rc-feedback` with a short horizon and asserts `report["categories"]` sums to `loop_ns` and the result directory's `manifest.json` equals that of a diagnostics-off run.
- [ ] **Step 2:** Run `scripts/nix-run python -m pytest tests/performance/test_m82_boundary_runner.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Alternate on/off trials in one process sequence so thermal drift is shared; record `ngspice`, OpenVAF, shared-library SHA-256 and `AMSFORGE_TOOLS` identity the same way `scripts/performance/provenance.py` does.
- [ ] **Step 4:** Re-run, with the worker installed (`scripts/nix-run scripts/nix-setup-rust` if needed). Expected: PASS including the physical test.
- [ ] **Step 5: Commit.**

### Task 6: Run the gate and record the outcome

**Files:**
- Create: `docs/acceptance/m82-boundary-measurement.md`
- Modify: `docs/DECISIONS.md` (new ADR-040), `docs/ROADMAP.md` (v0.8 status)

- [ ] **Step 1:** Run once, sequentially, on a quiet host: `scripts/nix-run python scripts/performance/m82_boundary.py --artifacts artifacts/m82-boundary-20261219`. Expected: exit 0 and `m82-boundary.json` written; all semantic checks passed. If the overhead check is rejected or the verdict is `INCONCLUSIVE`, do not publish a verdict: report it and return to Task 2 to refine timer placement.
- [ ] **Step 2:** Write the acceptance record: environment identity, raw-data location, per-scenario tables (quartiles of each category share), both bounds, overhead check, slope and intercept, the verdict, and limitations (solver includes ngspice's fixed per-resume cost; event runtime includes output writing).
- [ ] **Step 3:** Add ADR-040. On `PROCEED`: record that a separate M8.2 code-model design addressing the M5.1 blockers is authorized. On `NO_GO`: record the measured ceiling and that native lowering is not pursued for speed. Update the v0.8 status in `ROADMAP.md` accordingly.
- [ ] **Step 4:** Run `scripts/nix-run python -m pytest tests/docs -q`. Expected: documentation consistency tests pass.
- [ ] **Step 5: Commit** docs only (raw artifacts stay ignored, as with M7.1).

## Self-review notes

- Spec coverage: instrumentation (Tasks 1-3), workloads and density sweep (Task 5), frozen gate (Task 4), overhead and coverage checks (Task 4 `overhead_check`, `verdict` bounds), outputs (Task 6).
- The `bg_halt` wording in the spec is corrected in Task 1 Step 5; no other spec requirement changed.
