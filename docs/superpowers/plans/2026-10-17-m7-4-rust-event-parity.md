# M7.4 Rust Event Runtime Compatibility Expansion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the optional Rust event engine to the currently supported Python event-only project features without changing defaults or mixed execution.

**Architecture:** Python validates public IR and lowers deterministic protocol-3 instructions. Rust owns evaluation, queue, process state, computed timing, captured updates, and trigger activation; existing bounded frames feed passive Python consumers. Preserve the Python reference and ngspice analog execution.

**Tech Stack:** Python >=3.11; qualification Python 3.12.3 on Linux x86_64; Rust/cargo 1.75.0, locked PyO3/serde/num-bigint dependencies; pytest, cargo test, pinned Docker and Podman.

**Spec:** [Approved M7.4 design](../specs/2026-10-17-m7-4-rust-event-parity-design.md), approved by the owner on 2026-10-17.

Status: Native execution approved on 2026-10-17. Tasks 1-10 executed; final qualification is a no-go (recorded 2026-10-18). All 576 trials complete, and added-workload/correctness gates pass, but seven baseline wall gates miss. The extension is not adopted. See [actual evidence and outcome](../../acceptance/m74-rust-event-parity.md). Commands below describe the plan; the linked record reports actual results.

## Global Constraints

- Python remains the default engine and executable reference.
- Use private protocol 3 for the changed instruction shape.
- Keep the output frame structure unchanged.
- Preserve all previously eligible event-only input.
- Reject analog processes, bridges, source cross descriptors/state/electrical proof, IR 1.12, and all other unsupported executable constructs before native dispatch.
- Retain Rust/cargo 1.75.0 and locked dependencies unless separately reviewed.
- An explicitly requested Rust engine never falls back to Python.
- Compare event and assignment traces, final state, observation records, and compressed recordings byte-for-byte for the same route and environment.
- Validate engine/version/binary/protocol provenance separately where it intentionally differs.
- Existing primary wall medians <=0.80 of Python; all wall medians <=1.05 of Python; RSS <=Python + max(5%, 4 MiB). Added workloads require the latter wall/RSS budgets, without a minimum speedup.
- No frontend language expansion, public IR schema change, golden/reference edits, numeric tolerance weakening, Python removal, Rust mixed execution, new platforms, default changes, remote push, or release publication.
- Conversation is Japanese; documents, comments, and commits are English.

## Review Focus

1. A protocol-2 saved run must remain inspectable without the extension even when live execution requires protocol 3 (Task 1).
2. A delayed-update RHS conversion failure must precede a bad delay, with the correct partial output and source location (Task 5).
3. Dynamically numbered captured-event IDs crossing decimal digit boundaries must preserve canonical bytes and transfer bounds (Tasks 4 and 5).
4. A process watching both edges of one symbol must subscribe once and activate once per transition, including running-pending behavior (Task 6).
5. Same-value assignments and initialization evidence must survive combined new constructs and compressed probe recording (Task 7).

## File and Interface Map

- Existing `native/event-runtime/src/program.rs`: strict protocol/schema/type validation; `values.rs`: checked numeric evaluation; `session.rs`: execution and pending state; `edges.rs`: subscriptions and activation.
- Create `native/event-runtime/src/timing.rs`: `evaluate_ticks(expression: usize, state: &[Value], program: &Program) -> Result<BigUint, RuntimeError>`. It evaluates checked integer delays and maps negative results to reference diagnostics. Export it from `lib.rs`.
- Existing native `output.rs`: validated Python-derived templates, canonical native templates, byte bounds, and frames. `queue.rs` retains arbitrary-precision ordering.
- Existing Python `runtime/rust_core/lower.py`: `lower_eligible(module: IRModule) -> LoweredProgram`; loader requires live protocol 3; saved provenance reader accepts historical 2 and current 3 only.
- Protocol-3 `Statement` adds nullable `ticks_expr: Option<usize>` to every row. `computed_delay` uses it, while literal `delay` retains canonical hex `ticks`. `delayed_update` uses `target`, `value`, and `ticks_expr`. Unused fields must be null.
- Protocol-3 `Process.triggers: Vec<Trigger>` replaces private `trigger`. Legacy public IR is normalized into zero/one private terms. Ordered terms remain `(edge, symbol, span)`; scope remains schema-specific.
- Session methods remain `Core(program, templates=..., watched=..., max_events_per_tick=...)`, `advance(until_tick, **limits)`, `snapshot()`, `next_time()`, and `close()`; no physical-input API is added.
- Existing `tests/runtime/rust_core/reference.py` retains `capture_python(module, horizons)` and `capture_native(module, horizons, **limits) -> (dict, Core)`. Create `project_cases.py` with `project_module(tmp_path: Path, source: str) -> IRModule` using `tests.ir.test_project_ir.build`, and `assert_project_parity(tmp_path, source, horizons=(0, 1, 4), **limits) -> dict` comparing both captures and returning the native result. Explicit initialization-error tests use constructor assertions because capture helpers assume construction succeeds.
- Create repository-only `scripts/performance/compat_workloads.py` with explicit scenario-ID registry, `materialize_compat(scenario: Scenario, destination: Path) -> dict[str, str]`, and `check_compat_semantics(scenario: Scenario, run: Path) -> dict[str, object]`. Existing workload functions delegate only the registered IDs to it; the production compiler/runtime never recognizes benchmark source or IDs.
- Extend private `_read(root: Path, *, frozen_config: Path | None = None) -> dict` in `scripts/performance/compare.py`; `None` retains the existing frozen baseline. Create `compare_event_compat.py: compare_runs(control: Path, candidate: Path) -> dict` binding only the committed M7.4 configuration and using the same strict evidence checks. Existing M7.2/M7.3 callers and policies remain unchanged.
- Extend `qualify_rust` with keyword-only `config: Path | None = None` through `prepare`, `run_qualification`, and CLI `--config`. Omission preserves the M7.3 baseline; explicit configuration is recorded and mounted read-only from the repository.

## Execution Setup

At execution time read the approved spec, README, PRD, ARCHITECTURE, DECISIONS, relevant IR/subset sections, and this plan. Use using-git-worktrees to establish isolation before code changes. Record the AGENTS.md pre-coding fields: goal, requirement, affected files, intended tests, risks. Inspect existing tests before adding behavior; record a meaningful red result, implement, rerun green, and commit each task.

Native Python tests require a freshly rebuilt/installed wheel after Rust changes. Use `python -m scripts.release.build_rust_runtime --output-dir <new-absolute-directory>` in the pinned environment, then install its optional wheel into the task's isolated Python environment. Record wheel digest; do not run against a stale globally installed binary. `--allow-development-compiler` is local diagnostic work only and cannot supply qualification evidence. Set `AMSFORGE_REQUIRE_RUST_RUNTIME=1` for native Python test commands. Cargo tests omit `extension-module` and run with `--locked`.

### Task 1: Establish protocol 3 and preserve historical offline evidence

**Files:** Modify `src/amsforge/runtime/rust_core/{lower,loader,adapter,provenance}.py`, `native/event-runtime/src/{program,lib,output,session,edges}.rs`, native fixtures/tests referencing protocol or trigger shape, and Python fixture/frame tests. Modify `docs/ROADMAP.md` to list M7.4 as planned. Create `tests/runtime/rust_core/project_cases.py`.

**Interfaces:** Implement the instruction shape above while retaining the old executable subset. Live loader and frame headers require 3; `validate_engine_block(block: object) -> dict` accepts exact integer protocol values 2/3 for offline use. Preserve original evidence values rather than upgrading saved files.

- [x] **Step 1: Add `test_protocol3_shape_preserves_legacy_execution`, `test_live_protocol2_binary_is_rejected`, `test_saved_protocol2_evidence_needs_no_extension`, and native `protocol3_rejects_bad_indices_and_inactive_fields`.** Assert protocol 3, trigger arrays, null unused `ticks_expr`, exact unchanged legacy traces, no native import in offline validation, boolean/unknown protocol rejection, and controlled errors for malformed tables. Extend existing native fixtures to express protocol 3 without changing expected semantic records. Add helper functions from the Interface Map.
- [x] **Step 2: Run `python -m pytest tests/runtime/rust_core/test_lower.py tests/runtime/rust_core/test_loader.py tests/runtime/rust_core/test_provenance.py -q` and `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test protocol`.** Expect new protocol/compatibility assertions to fail against the current implementation; preserve the red output before changing production code.
- [x] **Step 3: Implement protocol-3 tables and version checks.** Change single-term native access to `triggers.first()`/empty checks, still rejecting multiple/change terms and unsupported operations until their tasks. Preserve frame keys/layout and historical saved-run reading. Update only live fixtures, not old saved evidence. Keep public schema support unchanged at this point. Add the planned M7.4 roadmap entry linked to the spec.
- [x] **Step 4: Rebuild/install and run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked` and `python -m pytest tests/runtime/rust_core -q`.** Expect all existing and new tests to pass; no required-extension skips. Confirm default Python tests still run without loading native code.
- [x] **Step 5: Commit** `refactor: version the Rust event instruction protocol for migration` after `git diff --check` and staged-file review.

### Task 2: Implement extended numeric evaluation and event-only schema 1.11

**Files:** Modify `native/event-runtime/src/{values,program}.rs`, `src/amsforge/runtime/rust_core/lower.py`; extend native `tests/{values,protocol}.rs`, Python `test_lower.py`, `test_values.py`, `test_error_parity.py`; create `tests/runtime/rust_core/test_extended_values.py`.

**Interfaces:** Preserve `evaluate(index: usize, state: &[Value], program: &Program) -> Result<Value, RuntimeError>` and `condition(...) -> Result<bool, RuntimeError>`. Admit division/ceil for project schemas 1.10/1.11, bitwise/shift for 1.11 only, recursively. Initialize 1.11 project variables using the same parameter-only rules as 1.10. Keep other unsupported forms rejected.

- [x] **Step 1: Add `test_extended_numeric_results_and_real_bits`, `test_numeric_error_precedence_and_spans`, and `test_legacy_extended_expressions_remain_invalid`.** Use project fixtures; assert `-7/2 == -3`, `7/-2 == -3`, `$ceil(3.1) == 4`, and `$ceil(0.5/1e10/1e-15) == 50000`. Check minimum integer divided by -1, division by both real zero signs, finite overflow, uninitialized operands, short-circuit protection, negative bitwise values, shifts 0/31 versus -1/32, and overflowing left shifts. Compare `struct.pack('>d', value)` for real results, especially signed zero. Test extended parameter/variable initialization and source/origin preservation.
- [x] **Step 2: Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test values --test protocol` and `python -m pytest tests/runtime/rust_core/test_extended_values.py tests/runtime/rust_core/test_lower.py -q`.** Expect new features rejected or result assertions failing.
- [x] **Step 3: Implement checked operations and schema-aware native validation.** Use widened integer arithmetic for divide/shift checks, arithmetic signed right shift, finite binary64 results, and checked ceil conversion before any narrowing cast. Update initializer handling to include 1.11. Keep evaluation and error order identical to `event_values.py`; no fast-math, frontend edits, or schema downgrade.
- [x] **Step 4: Rebuild/install and run the Step 2 commands plus `python -m pytest tests/runtime/rust_core/test_values.py tests/runtime/rust_core/test_error_parity.py tests/runtime/test_computed_delays.py -q`.** Expect exact values, real bits, diagnostic messages/spans, and legacy tests to pass.
- [x] **Step 5: Commit** `feat: execute extended project event arithmetic in Rust` after diff review.

### Task 3: Execute computed delays with project progress checks

**Files:** Create `native/event-runtime/src/timing.rs`, native `tests/timing.rs`, and `tests/runtime/rust_core/test_computed_timing.py`; modify native `src/{lib,program,session}.rs` and Python `lower.py`.

**Interfaces:** Implement `evaluate_ticks(...)` from the Interface Map and private operation `computed_delay`. Preserve `BigUint` literal scheduling, inclusive horizons, and existing run-through interfaces. Treat both 1.10 and 1.11 as project schemas for positive-progress checking.

- [x] **Step 1: Add `test_computed_delay_captures_on_arrival`, `test_computed_zero_resumes_next_delta`, `test_dynamic_loop_requires_positive_progress`, and `test_literal_delay_above_u64_remains_exact`.** Schedule a continuation from `n+2`, change `n` from a separate valid writer process afterward, and assert the original wakeup; compare `(0, 1, 3)` versus `(3,)` captures. Assert zero delay gives delta 1, negative/uninitialized delays fail at the expression, and a zero-time completed plain-always iteration fails. Exercise new operations in unreachable branches for recursive validation.
- [x] **Step 2: Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test timing` and `python -m pytest tests/runtime/rust_core/test_computed_timing.py -q`.** Expect missing helper/unsupported-operation failures.
- [x] **Step 3: Implement integer delay evaluation and continuation scheduling.** Reuse queue next-delta/future-tick operations; evaluate the expression once when reached. Extend native statement/type validation and lowering for `IRComputedDelay` from `amsforge.ir.extended`. Preserve literal delay behavior and project-specific progress diagnostics across resume/batch boundaries.
- [x] **Step 4: Rebuild/install and rerun Step 2, `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test session --test queue`, and `python -m pytest tests/runtime/rust_core/test_execution.py tests/runtime/rust_core/test_batches.py -q`.** Expect parity and unchanged legacy scheduling.
- [x] **Step 5: Commit** `feat: execute computed event delays in the Rust core` after diff review.

### Task 4: Render dynamic captured-event IDs within existing output frames

**Files:** Modify Python `templates.py`, native `src/output.rs`, native `tests/output.rs`, Python `test_templates.py`, `test_render.py`, and `test_frames.py`.

**Interfaces:** Extend the private template-set JSON with required `captured_event` (null when unused). For delayed updates it holds `segments` and `fields` containing existing coordinate fields plus `captured_sequence`. Add native `Field::CapturedSequence`; Python derives the dynamic decimal substring inside `event_id: "captured:<sequence>"` from the actual sink encoder. Keep frame keys, segment-count checks, and numeric sentinels strict. Add `Templates::write_captured_event(&self, out: &mut Vec<u8>, event: &Event, captured_sequence: &BigUint) -> Result<(), RuntimeError>` and call it from the existing `Batch::event(&mut self, templates: &Templates, e: &Event) -> Result<(), RuntimeError>` after validating a canonical captured ID. Append directly to the batch buffer, matching existing output allocation behavior.

- [x] **Step 1: Add `test_captured_event_templates_match_both_sink_encoders`, `captured_template_bound_includes_id_digits`, and `test_captured_template_rejects_missing_or_repeated_fields`.** Render sequences 0, 9, 10, 99, 100, and `10**30`, with escaped/non-ASCII identifiers and source mappers containing sentinel-like digits. Assert bytes equal actual Python sink encoding, and the conservative byte bound covers the entire frame for small limits. Use direct template fixtures for the forthcoming `delayed_update` shape; production eligibility remains unchanged until Task 5.
- [x] **Step 2: Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test output` and `python -m pytest tests/runtime/rust_core/test_templates.py tests/runtime/rust_core/test_render.py tests/runtime/rust_core/test_frames.py -q`.** Expect the absent dynamic-template behavior to fail.
- [x] **Step 3: Implement dynamic template derivation, native validation/canonical rendering, and length bounds.** Recognize `delayed_update` as assignment-like in template ownership walks. Replace only the decimal sequence substring within the quoted captured ID; do not splice arbitrary JSON strings or re-encode complete records in Python. Native canonical templates must agree with derived templates, and static process/NBA rendering remains unchanged.
- [x] **Step 4: Rebuild/install and rerun Step 2 plus `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test render --test transfer`.** Expect canonical bytes, strict rejection, and bounds assertions to pass.
- [x] **Step 5: Commit** `feat: render captured update event IDs in bounded native traces` after diff review.

### Task 5: Execute uniquely captured transport updates

**Files:** Modify native `src/{program,session,output}.rs`, Python `lower.py`, `adapter.py` only where dynamic IDs require validation; add native `tests/captured_updates.rs` and Python `test_captured_updates.py`; extend `test_error_parity.py`.

**Interfaces:** Lower `IRDelayedUpdate` from `amsforge.ir.extended` to `delayed_update`. Add arbitrary-precision per-session `update_sequence` and unique `captured:<decimal>` event IDs, separate from ordinary statement-keyed NBA state. Use Task 3 delay evaluation and Task 4 dynamic rendering; preserve source statement/process identity on assignment and commit records. Retain existing frame/commit validation; if event-ID checks are added, derive permitted captured IDs from lowered delayed-update operations and canonical numbering. Do not weaken process/statement identity checks or add a second retained event history.

- [x] **Step 1: Add `test_transport_updates_capture_without_waiting`, `test_repeated_statement_updates_keep_every_value`, `test_rhs_conversion_error_precedes_invalid_delay`, and `test_captured_identity_survives_batch_splits`.** Assert pending values at ticks 3/4 remain 1/0 after RHS mutation; zero delay is NBA; repeated statement issuances all survive in insertion order. Give one update both an invalid RHS conversion and negative delay and assert Python's RHS error/span and output prefix. Exercise horizon equality, later pending updates, sequences crossing 9/10 and 99/100, ordinary NBA collisions, and `max_records=1` splits.
- [x] **Step 2: Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test captured_updates` and `python -m pytest tests/runtime/rust_core/test_captured_updates.py -q`.** Expect unsupported delayed-update failures.
- [x] **Step 3: Implement capture/convert/delay evaluation in reference order and nonblocking scheduling without suspension.** Use arbitrary-precision update identity, preserve existing ordinary NBA overwrite semantics, and keep terminal-error prefix ordering. Validate target, integer delay type, inactive fields, and schema before execution; preserve adapter frame/commit validation without rejecting legitimate resumed captured events.
- [x] **Step 4: Rebuild/install and rerun Step 2 plus `python -m pytest tests/runtime/rust_core/test_error_parity.py tests/runtime/rust_core/test_adapter.py tests/runtime/rust_core/test_batches.py tests/runtime/test_delayed_updates.py -q`.** Expect exact captured event IDs, values, assignment provenance, error prefixes, and terminal-resume rejection.
- [x] **Step 5: Commit** `feat: execute captured transport updates in the Rust event core` after diff review.

### Task 6: Support trigger lists, change sensitivity, and ADR-019 ownership

**Files:** Modify native `src/{program,edges,session}.rs`, Python `lower.py`; extend native `tests/edges.rs`, `tests/protocol.rs`; create Python `test_extended_triggers.py` and `test_project_ownership.py` under `tests/runtime/rust_core`.

**Interfaces:** Execute ordered protocol-3 trigger lists with `posedge`, `negedge`, and `change`. `Edges::{new,commit,start,finish}` keep their existing signatures. Deduplicate process subscription per symbol, while retaining term matching and first-subscription error ordering. Public IR validation continues proving ADR-019 ownership.

- [x] **Step 1: Add `test_both_edges_of_one_symbol_activate_once`, `test_multiple_inputs_coalesce_and_running_changes_reactivate`, `test_111_initialization_and_complementary_owners`, and `test_invalid_ownership_rejected_before_native_dispatch`.** Port event-only cases from reference `test_extended_triggers.py`; assert NBA triggers at next delta, active triggers at current delta, running-pending restart after completion, same-value nonactivation, and bounded self-trigger errors. Use one process with both polarities plus change on the same binary symbol to detect duplicate subscription. Test nonbinary initialized/written watched values and schema-1.11 initial baselines. Verify valid opposite-edge shared writes, and reject third/same-edge/different-clock/NBA/delayed/clock-self writers using existing IR validation.
- [x] **Step 2: Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test edges --test protocol` and `python -m pytest tests/runtime/rust_core/test_extended_triggers.py tests/runtime/rust_core/test_project_ownership.py -q`.** Expect new trigger eligibility failures.
- [x] **Step 3: Implement term matching and schema-specific running-pending behavior.** Replace remaining `schema == "1.10"` project-only checks with explicit 1.10/1.11 checks where semantics require it; do not broaden unrelated schema/analog rules. Validate duplicate `(edge, symbol)` terms and watched integer types natively. Preserve source spans and the public ownership proof rather than creating a competing relaxed frontend rule.
- [x] **Step 4: Rebuild/install and rerun Step 2 plus `python -m pytest tests/runtime/rust_core/test_edges.py tests/runtime/test_extended_triggers.py tests/runtime/rust_core/test_lower.py -q`.** Expect all old and new cases to pass, retaining explicit IR-1.12/cross/mixed rejection.
- [x] **Step 5: Commit** `feat: support project trigger lists and complementary event owners in Rust` after diff review.

### Task 7: Prove combined execution, artifact parity, and atomic failures

**Files:** Create Python `tests/runtime/rust_core/test_project_composition.py`; extend `test_adapter.py`, `test_frames.py`, `test_batches.py`, `test_provenance.py`, `tests/integration/test_project_rust_event.py`, and affected probe/offline tests. Modify production adapters/probe integration only for defects exposed by these tests.

**Interfaces:** Existing CLI `--event-engine python|rust`, `RustEventSession`, source/origin mapping, and recording/export readers remain unchanged. Compare semantic artifact bytes; compare manifest/recording metadata structurally with an explicit allowlist for true engine provenance differences.

- [x] **Step 1: Add `test_new_constructs_preserve_recording_and_same_value_commits`, `test_combined_batch_partition_is_invisible`, and `test_combined_failure_preserves_existing_destination`.** Build one hierarchical event-only project combining division/ceil timing, delayed updates, multiple/change triggers, bitwise state, and qualified complementary ownership. Compare traces/state/observations/gzip bytes, initialization and every same-value commit. Parameterize record/byte/dispatch limits and resumed horizons; assert contiguous commit sequence, no later output after error, and terminal close after sink failure. Also test hidden unsupported nodes and optional-extension absence with explicit Rust selection.
- [x] **Step 2: Run `python -m pytest tests/runtime/rust_core/test_project_composition.py tests/integration/test_project_rust_event.py -q`.** Expect any unhandled integration paths to fail; if all pass immediately, retain the tests without inventing a production change or artificial red failure.
- [x] **Step 3: Fix only observed integration defects using systematic debugging.** Add deterministic fixed-seed compositions to the helper corpus, not a benchmark-only runtime shortcut. Ensure event-only 1.11 public routing actually reaches Rust and offline artifacts remain readable without source files or the extension.
- [x] **Step 4: Rebuild/install if necessary and run `python -m pytest tests/runtime/rust_core tests/probes tests/integration/test_project_rust_event.py -q`.** Expect all applicable tests pass; run installed libfst cases separately where host tools are unavailable.
- [x] **Step 5: Commit** `test: qualify combined Rust project event behavior and artifacts` with scoped fixes, after diff review.

### Task 8: Freeze added workload inputs and strict qualification policy

**Files:** Create `scripts/performance/compat_workloads.py`, `event-compat.json`, `compare_event_compat.py`, `benchmarks/performance/event-compat-{computed,captured,triggers,ownership}.vams.in`, `tests/performance/test_event_compat.py`; modify `workloads.py`, `compare.py`, `qualify_rust.py`, and relevant performance tests. Do not edit `baseline.json` or change existing comparison policies.

**Interfaces:** Use the Interface Map functions and existing configuration schema 1.0. Registry IDs are `event-compat-computed`, `event-compat-captured`, `event-compat-triggers`, `event-compat-ownership`, each with family `event`, horizon 20000, delay 10, probes 1. Each template exposes 32 `x0..x31` scalar candidates; reserve ID/geometry combinations explicitly in tooling. Compatibility `check_semantics` delegates to a separate independent formula oracle, not execution of either engine. CLI comparator takes `--control`, `--candidate`, `--output`; invalid evidence exits 2, valid budget miss 1, success 0, with atomic no-replace output.

- [x] **Step 1: Add `test_compat_workloads_are_frozen_and_semantically_checked`, `test_compat_policy_checks_complete_matrices`, and `test_compat_qualification_records_config_and_cleanup`.** Assert deterministic captured inputs and hashes; mutated values, initialization, ordering, and hidden records fail semantic checks. Assert 32 trials per arm (four scenarios times eight), five ordinary samples per scenario, and exact wall/RSS boundaries. Reject missing/duplicate/failed trials, tampered hashes, changed geometry, mixed launchers/revisions/images, wrong actual engines/protocol, and consistently wrong compiler pins. Existing baseline comparators must still reject compatibility configuration.
- [x] **Step 2: Run `python -m pytest tests/performance/test_event_compat.py tests/performance/test_compare.py tests/performance/test_compare_rust.py tests/performance/test_qualify_rust.py -q`.** Expect missing registry/configuration/comparator behavior to fail.
- [x] **Step 3: Implement fixed workloads and policy.** Use the four exact process bodies and oracle coordinates below. Keep `x0` observed; initialize all 32 `x` candidates to zero. Other candidates stay unchanged. Check complete event/assignment inventories, initialization, horizon tails, and repeated writes against formulas, not merely final state. Reuse common trial evidence checks through the explicit frozen-config parameter; do not let callers bypass evidence verification. Record `--config` content/hash and use unique owner labels, sequential launches, bounded cleanup, and no retries.
The frozen source bodies and oracle anchors are:

| ID suffix | Extra declarations and process bodies | Independent anchors at horizon H |
| --- | --- | --- |
| computed | `always begin x0=x0+1; #($ceil(20.0/2.0)); end` | Writes at `10*k`, value `k+1`; final `H//10+1` (2001 at H=20000). |
| captured | `integer n=0; always begin n=1-n; x0 <= #(13) n; #10; end` | Issuances at `10*k`; commits at `13+10*k`, value 1 for even k and 0 for odd k; 1999 commits at H=20000, final x0=1. Include pending tail updates. |
| triggers | `integer a=0,b=0; always begin a=1-a; b=1-b; #10; end always @(a or b) begin x0=x0+1; #15; end` | Source activations at `10*k`; x0 writes at `15*k`, value `k+1`, delta 0 initially and delta 1 afterward; final `H//15+1` (1334 at H=20000). |
| ownership | `integer clk=0,shared=0; always begin #10 clk=1-clk; end always @(posedge clk) begin shared=1; x0=(x0+1)&255; end always @(negedge clk) shared=0;` | Rising edges `10+20*k`, falling edges `20+20*k`; x0 final `((H+10)//20)%256` (232 at H=20000); shared follows the last committed clock polarity. |

Do not substitute a workload-specific algorithm in production runtime code. IDs
select repository measurement templates only. Tests mutate each anchor plus an
intermediate record to ensure the independent checker rejects plausible wrong runs.

- [x] **Step 4: Run `python -m pytest tests/performance -q`.** Expect all compatibility checks and unchanged M7.1/M7.2/M7.3 tests pass. Materialize each frozen template and check its Python/Rust semantic equality in a short diagnostic run; no ordinary timing evaluation yet.
- [x] **Step 5: Commit** `perf: freeze M7.4 event compatibility workloads and qualification gates`. This commit must precede all candidate timing trials. Later input changes require a recorded new experiment; previous failed attempts remain intact.

### Task 9: Verify reproducible packages and installed feature execution

**Files:** Modify `tests/release/test_rust_runtime.py`, `tests/integration/test_container_rust_performance.py`, `tests/integration/rust_runtime_containers.py`, `native/event-runtime/README.md`, and `docker/Dockerfile.rust-runtime` or build tooling only if required by tests. Update dependency/source inventory for the new native timing module without changing dependency pins.

**Interfaces:** Preserve optional distribution/base pure-Python wheel policy and build CLI. Installed tests use the existing image helper per launcher; add a compatibility smoke case per registered workload using `materialize_compat`, reduced horizons, and both explicit engine policies. Live protocol mismatch remains an error; offline protocol-2 reading remains supported.

- [x] **Step 1: Add `test_installed_compatibility_constructs_and_modes` and `test_protocol3_optional_sdist_rebuild`.** Assert installed import paths under `/opt/amsforge/venv`, actual selected engine, protocol 3, all added constructs, and byte equality across ordinary/instrumented/profiled outputs. Inspect built wheel/sdist for new source, locked inputs, licenses, and absence of build artifacts. Rebuild twice from the same extracted sdist and compare like-for-like rebuilt outputs; do not claim first-build versus extracted-tree identity without evidence. Test base-only installation, mismatched protocol, and offline historical evidence separately.
- [x] **Step 2: Run `python -m pytest tests/release/test_rust_runtime.py -q` with required package evidence.** Expect any omission in source/build/protocol packaging to fail; passing integration additions need no artificial failing change.
- [x] **Step 3: Fix scoped packaging gaps and refresh native README to state qualified M7.3 versus planned/unqualified M7.4 accurately.** Keep exact Rust/cargo and dependency pins, no implicit source build or fallback in the base install, and no claim of new-platform support.
- [x] **Step 4: Build fresh clean-revision images and run `AMSFORGE_REQUIRE_CONTAINER=1 python -m pytest tests/integration/test_container_rust_performance.py -q` for both launchers.** Run required installed FST, offline inspection, package smoke, and profile gates. Set `AMSFORGE_REQUIRE_RUST_PACKAGES=1` and `AMSFORGE_RUST_PACKAGE_DIR=<actual-package-directory>` for package tests. Require all newly added installed cases execute without prerequisite skips.
- [x] **Step 5: Commit** `build: validate protocol 3 runtime packages and installed event features` after staged-source review. Final acceptance images are rebuilt from the clean committed code, including any fixes.

### Task 10: Run final qualification, review, and record the actual outcome

**Files:** Create `docs/acceptance/m74-rust-event-parity.md`; update README, `docs/{ROADMAP,ARCHITECTURE,PERFORMANCE,PROBES,INSTALLATION,DECISIONS}.md`, native-runtime documentation, and this plan/spec status to match actual evidence. Store generated evidence only under ignored `artifacts/m74-evidence/<attempt>/`.

**Interfaces:** Final clean candidate revision and image identity per launcher bind all evidence. Existing baseline uses `scripts.performance.compare_rust`; added workloads use `scripts.performance.compare_event_compat`. `qualify_rust` runs Python control then Rust candidate sequentially for its selected configuration. No task result alone authorizes release publication or remote push.

- [x] **Step 1: Run final native, focused, and broad regressions and retain logs/XML.** Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked`; `AMSFORGE_REQUIRE_RUST_RUNTIME=1 python -m pytest tests/runtime/rust_core tests/performance tests/probes tests/integration/test_project_rust_event.py tests/release/test_rust_runtime.py -q`; and the existing ADR-028 broad selection `AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1 python -m pytest tests -q --ignore=tests/verification -k 'not cdr'`. Set required container/package flags where applicable. Run excluded relevant schema-1.11 event tests explicitly; ADR-028 is not permission to skip newly supported event semantics. Execute separate existing profile/FST/installed checks with pinned native tools, recording any unrelated optional skips by reason.
- [x] **Step 2: Execute eight matrices sequentially from the frozen clean candidate.** For each of Docker and Podman run `python -m scripts.performance.qualify_rust --launcher <launcher> --image <inspected-image> --evidence-root <new-baseline-root>` (112 trials per arm), then the same command with `--config scripts/performance/event-compat.json` and a new compatibility root (32 per arm). Use one shared candidate image per launcher, thread counts 1, 300-second outer deadline, existing 90-second native budget, .01-second sampling, one excluded warmup, five ordinary repetitions, one instrumented and one profiled trial per scenario/engine. Expect 576 successful trials total; retain failures/cancellations without replacing them.
- [x] **Step 3: Compare and independently validate results.** Run both comparator modules with `--control <root>/control/baseline --candidate <root>/candidate/baseline --output <new-comparison.json>` for their respective roots. Expect success in both policies and launchers; compare corresponding semantic artifact bytes and separately validate allowed provenance differences. Repeat independent Python RC/synchronization physical gates in both images under unchanged numerical policy. Recheck complete evidence hash inventories and save exact commands, image/build/input hashes, resource limitations, sample distributions, and failure attempts.
- [x] **Step 4: Obtain one fresh whole-branch review using requesting-code-review after code and focused verification.** Review the five Review Focus cases, constructor validation, dynamic-ID byte bounds, ownership, saved-run compatibility, and performance evidence. Supply final measurements to the same reviewer; do not duplicate full reviews. Fix findings and rerun affected checks; runtime changes require fresh final-revision qualification. If independent review is unavailable, disclose it instead of claiming one occurred.
- [x] **Step 5: Write the acceptance record and current user documentation from evidence.** Distinguish pass, valid performance no-go, and incomplete prerequisites; preserve failed attempts, M7.2 status, M7.3 historical evidence, and Python default. Record an explicit acceptance decision extending the qualified optional subset only after all gates pass and owner acceptance is established. No later migration stage becomes implemented by implication.
- [x] **Step 6: Verify `git diff --check`, staged diff, and clean source-only status; commit** `docs: record M7.4 Rust event compatibility qualification` or the truthful no-go/incomplete equivalent. Report AGENTS.md post-coding fields: implemented, tests executed, results, known limitations, documentation changed, suggested next task. Integrate only within the user's preserved authorization and use finishing-a-development-branch after verified completion.

## Self-Review and Handoff

Coverage: protocol/live-versus-saved compatibility and origins (Task 1); expression/initializer/schema rules (Task 2); computed timing/progress/large ticks (Task 3); dynamic canonical rendering/bounds (Task 4); transport identity/error ordering (Task 5); trigger lists/ownership/project activation (Task 6); composition/artifacts/failure publication (Task 7); frozen complete measurement policy (Task 8); installed distribution and rebuilds (Task 9); full regressions, physical controls, review, and actual acceptance (Task 10).

Each Review Focus item has a named owning test. Public IR and CLI contracts remain stable. Output frame structure is unchanged while the private template payload gains captured-ID rendering support. Historical provenance compatibility is distinct from live binary compatibility. All performance comparisons are fresh same-candidate Python-versus-Rust evidence, not historical Rust-regression claims.

Tasks execute in order because they share protocol and execution interfaces. Task 4's direct templates are independently testable before Task 5 admits the new operation. Task 8 freezes inputs before ordinary timing; Task 9 installs the feature tests and package evidence; Task 10 rebuilds final clean images and runs official matrices. Commands and expected results are instructions, not reported test results.

Recommended execution method: native execution in this session, followed by one independent whole-branch reviewer, because these tasks change shared instruction, template, and session interfaces sequentially. Subagent-driven execution remains available if the owner prefers per-task independent review. Wait for owner plan review and method selection before implementation.
