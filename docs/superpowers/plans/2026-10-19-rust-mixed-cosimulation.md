# Rust Mixed Co-Simulation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Execute the existing supported A2D/D2A, sampled-real, and source-cross mixed workflows with an explicitly selected Rust event session and ngspice.

**Architecture:** Keep Python coordination, supervision, recording, and publication, and keep ngspice analog integration. Extend the shared native interpreter with exact physical scheduling and external operations, then expose it through a physical-session adapter. Python remains the semantic reference and mixed default.

**Tech Stack:** Python >=3.11, Rust 1.75.0 pinned toolchain, existing locked PyO3 0.23.5/num-bigint 0.4.6/serde dependencies, maturin 1.8.3, pytest, pinned ngspice/OpenVAF Docker and Podman images.

**Spec:** [Approved design](../specs/2026-10-19-rust-mixed-cosimulation-design.md).

## Global Constraints

- Event-only defaults to Rust; mixed defaults to Python/ngspice.
- Source-cross execution continues to require zero event-time grouping and arrival-first operation.
- No binary64 conversion, fixed tick grid, or nanosecond quantization may define DES order.
- Bump the matching live Python/native protocol from 3 to 4 for the expanded session contract.
- Saved protocol 2 and 3 evidence remains inspectable without loading a native extension.
- Never fall back to Python when Rust is missing, incompatible, or ineligible.
- No new language syntax, public IR schema, solver tolerance, crossing-refinement setting, or golden/reference data changes.
- All project documents, comments, configuration, and commits are English; conversation is Japanese.
- Preserve unrelated untracked files; create an isolated worktree at execution time. Keep wheels, builds, and run evidence outside committed source.
- Keep existing locked dependencies; implement rational reduction with BigUint Euclidean arithmetic rather than adding a dependency.

## Review Focus

- A late invalid external input must leave the entire batch unapplied, including pending edge work: Task 4.
- Output-frame splitting during one external operation must preserve delta context and callback order: Tasks 4 and 5.
- An observation-only stop must not dispatch a nominal future event or refresh a held sample twice: Task 6.
- An old worker descriptor must remain Python even though event-only defaults changed: Task 7.
- Rehashed engine or synchronization tampering must fail offline verification without importing Rust: Task 8.

## File and interface map

Create `native/event-runtime/src/physical_time.rs` for normalized rational values,
`physical_queue.rs` for physical scheduling, and `physical_output.rs` for physical
trace/frame data. Keep process interpretation in `session.rs`; introduce an
internal queue facade there rather than duplicating the interpreter. Extend
`program.rs` with physical external ownership and cross descriptors.

Create `src/amsforge/runtime/physical_session.py` for the internal session protocol
and factory. Create `runtime/rust_core/physical_wire.py`, `physical_lower.py`,
and `physical_adapter.py` for the physical boundary. Keep the existing integer
adapter separate and preserve its API. Share strict frame parsing only where
the two formats actually share invariants; do not add a second coordinator.

Modify project job capture/worker/publication together to carry engine policy.
Update existing manifest and recording provenance validators at their current
locations, found by `rg -n 'validate_engine_block|event_engine' src/amsforge`.
Extend source-cross replay in its existing verification modules.

Tasks 1-5 establish internal capability; Task 6 integrates the coordinator;
Tasks 7-8 expose complete supervised execution and verification; Tasks 9-10
qualify installation and native physics. No partial internal milestone counts
as user-facing adoption.

## Execution setup

- [x] Read the approved spec, repository instructions, README, PRD, architecture, COSIM_PROTOCOL, and schema-1.12 specification; inspect the tests named below.
- [x] Use `superpowers:using-git-worktrees` to create `.worktrees/rust-mixed-20261019` on a new branch from the approved-plan commit. Preserve the two unrelated primary-checkout files.
- [x] Set up a task-specific Python environment with `requirements.lock` and native build requirements. Use the pinned toolchain; escalation is required if sandbox permissions prevent installation or Git writes.
- [x] Record baseline `cargo test --manifest-path native/event-runtime/Cargo.toml --locked` and focused Python reference suite results before product changes. Keep logs under an external artifact directory.

### Task 1: Exact rational physical-time boundary

**Files:** Create `native/event-runtime/src/physical_time.rs`, `native/event-runtime/tests/physical_time.rs`, `src/amsforge/runtime/rust_core/physical_wire.py`, `tests/runtime/rust_core/test_physical_wire.py`; modify `native/event-runtime/src/lib.rs`.

**Interfaces:** Rust `PhysicalTime::new(numerator: BigUint, denominator: BigUint) -> Result<Self, RuntimeError>`, exact `Ord`, `add(&self, other: &Self) -> Self`, `mul_ticks(&self, ticks: &BigUint) -> Self`, `to_wire(&self) -> [String; 2]`, and `from_wire([String; 2]) -> Result<Self, RuntimeError>`. Python `encode_time(value: Fraction) -> list[str]` and `decode_time(raw: object) -> Fraction` accept canonical nonnegative rational times only.

- [x] Write native normalization/comparison/arithmetic tests and this Python boundary test; also test huge coprime numerators, sub-femtosecond values, leading zeros, uppercase hex, unreduced pairs, negative/float/bool inputs, and zero denominator.

```python
def test_physical_time_wire_is_exact():
    assert encode_time(Fraction(1, 3)) == ["1", "3"]
    assert encode_time(Fraction(0)) == ["0", "1"]
    assert decode_time(["1", "10000000000000000"]) == Fraction(1, 2**64)
```

- [x] Run `python -m pytest -q tests/runtime/rust_core/test_physical_wire.py` and `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test physical_time`; require missing-interface/assertion failures before implementation.
- [x] Implement the interfaces with normalized BigUint pairs and Euclidean reduction. Keep strict canonical parsing separate from normalization of arithmetic results.
- [x] Repeat both commands; require all cases passing without new dependencies or Cargo.lock changes.
- [x] Commit as `feat: add exact native physical time`.

### Task 2: Physical queue with persistent same-boundary context

**Files:** Create `native/event-runtime/src/physical_queue.rs`, `native/event-runtime/tests/physical_queue.rs`; modify `native/event-runtime/src/lib.rs`; reference `src/amsforge/runtime/physical_scheduler.py` and its tests.

**Interfaces:** `PhysicalEvent` carries `nominal_time`, optional `effective_time`, arbitrary-precision `delta`/`sequence`, phase, and ID. `PhysicalQueue::new(limit: BigUint) -> Result<Self, RuntimeError>` constructs the queue. `schedule(id: String, time: PhysicalTime, phase: Phase)`, `schedule_next_delta(id: String, phase: Phase)`, `schedule_current_bucket(id: String, phase: Phase)`, and `prepare_external_commit(time: PhysicalTime)` return `Result<PhysicalEvent, RuntimeError>`. `peek_next_time(&self) -> Option<&PhysicalTime>` and `pop_at(boundary: &PhysicalTime, tolerance: &PhysicalTime, horizon: &PhysicalTime) -> Result<Option<PhysicalEvent>, RuntimeError>` match the reference scheduler's results and validation.

- [x] Port construct-level reference cases into native tests. Add `grouped_nba_keeps_nominal_bucket`, `repeated_boundary_keeps_dispatch_limit`, and `inclusive_horizon_does_not_group_later_event`; assert nominal/effective times independently and compare complete `(nominal, delta, phase, sequence, id)` order. Assert a same-time external commit after dispatch advances its delta while a fresh time begins at zero.
- [x] Run `cargo test --manifest-path native/event-runtime/Cargo.toml --locked --test physical_queue`; require the new cases to fail before implementation.
- [x] Implement the physical queue using exact heap keys and persistent boundary counters. Match `PhysicalScheduler.prepare_external_commit`, including insertion-sequence consumption without an event trace line.
- [x] Run that command and `python -m pytest -q tests/runtime/test_physical_scheduler.py tests/runtime/test_physical_time.py`; require all passing.
- [x] Commit as `feat: add exact physical event scheduling`.

### Task 3: Shared interpreter physical mode and protocol 4

**Files:** Modify `native/event-runtime/src/{session,program,output,timing,lib}.rs`, `src/amsforge/runtime/rust_core/{lower,adapter,loader,provenance}.py`, native protocol tests, `tests/runtime/rust_core/{test_loader,test_provenance,reference}.py`; create `native/event-runtime/src/physical_output.rs`, `native/event-runtime/tests/physical_session.rs`, `src/amsforge/runtime/rust_core/physical_lower.py`, `tests/runtime/rust_core/test_physical_lower.py`.

**Interfaces:** `lower_physical(module: IRModule, config: CosimConfig, external_symbols: tuple[str, ...]) -> LoweredProgram` produces protocol-4 physical instructions and source-span indices. Native `PhysicalConfig` holds period/horizon/tolerance/limit. Use internal `SessionQueue` variants for integer and physical queues; interpreter helpers expose effective execution time and nominal scheduling bucket. Existing `Core` integer methods retain signatures; new PyO3 `PhysicalCore(program, *, templates=None, watched=None)` wraps the same interpreter and exposes `next_time()`, `snapshot()`, `close()`, and `drain_at(time, *, max_dispatches=4096, max_records=1024, max_payload_bytes=1048576)`.

- [x] Add a physical-mode fixture with period 1/3 and horizon 2/3; assert delayed assignments at 0, 1/3, and 2/3 and no later dispatch. Add a grouped positive-delay test proving delay starts at effective time. Assert live protocol 3 is rejected, live protocol 4 accepted, and saved engine blocks for 2/3/4 remain valid. Preserve legacy saved fixtures as historical fixtures rather than rewriting them to 4.
- [x] Run new native/physical-lowering and existing loader tests; require semantic or missing-interface failures, not environment failures.
- [x] Add the queue facade and physical output path without duplicating expression/statement execution. Physical frames retain protocol 4, counts, status, errors, sequence, and bounded payload validation; coordinates carry exact nominal/effective pairs. Bump every live program/frame/module constant to 4 together, including integer producer/consumer tests and templates that depend on that constant. Do not change saved-protocol fixtures.
- [x] Run the complete native suite and `python -m pytest -q tests/runtime/rust_core/test_physical_lower.py tests/runtime/rust_core/test_loader.py tests/runtime/rust_core/test_provenance.py`. Rebuild/install the extension using the locked build script before native Python tests; rerun the existing integer Rust differential suite to catch shared-interpreter regressions.
- [x] Commit as `feat: add protocol 4 physical native sessions`.

### Task 4: External commits, sampled real, and source-cross bodies

**Files:** Modify `native/event-runtime/src/{session,program,physical_output,lib}.rs` and `src/amsforge/runtime/rust_core/physical_lower.py`; create `native/event-runtime/tests/physical_external.rs`, `native/event-runtime/tests/physical_cross.rs`, `tests/runtime/rust_core/test_physical_program.py`.

**Interfaces:** PyO3 `PhysicalCore.initialize_external(update)`, `commit_external_batch(updates, time)`, `commit_sampled_real(updates, time)`, `activate_cross(body_id, *, time, monitor_id, observation_id)`, and `read_output(*, max_records=1024, max_payload_bytes=1048576)`. Updates carry symbol, typed value, bridge ID, and source-span index. Mutating operations validate a complete batch then enqueue bounded output; callers drain pending output before another operation. `drain_at` rejects undrained output. Errors map through `RuntimeError` source indices.

- [x] Add `invalid_last_external_value_is_atomic`: submit a valid first binary change and invalid second value, then assert unchanged state, queue, and commit sequence. Test baseline-before-dispatch only, source-writer rejection, sampled finite real type checks/no edge activation, cross-owned initialization, body mismatch, duplicate identities, time-zero activation rejection, and source-order activation ties. Add frame-splitting tests with more than 1024 resulting records and assert no loss or duplication.
- [x] Run native external/cross tests and physical-program lowering tests; verify intended failures.
- [x] Implement external state operations in the shared native interpreter. Lower validated schema-1.12 runtime metadata and reject incomplete electrical proof or invalid ownership rather than dropping fields. Preserve `cross:{len(monitor_id)}:{monitor_id}:{observation_id}` IDs, using Unicode character count consistent with Python. Keep analog strict-side history outside the native session.
- [x] Run these tests plus the complete native suite. Assert malformed batch rejection does not emit a partial frame, and source execution errors/panics make the session terminal. Validation errors preserve the Python reference's existing recoverability where applicable.
- [x] Commit as `feat: support native bridge and cross event inputs`.

### Task 5: Python physical-session adapter and bounded consumers

**Files:** Create `src/amsforge/runtime/physical_session.py`, `src/amsforge/runtime/rust_core/physical_adapter.py`, `tests/runtime/rust_core/physical_reference.py`, `tests/runtime/rust_core/test_physical_adapter.py`, `tests/runtime/rust_core/test_physical_frames.py`; modify `src/amsforge/runtime/event_session.py` only for the common lifecycle contract.

**Interfaces:** `PhysicalSession` protocol exposes read-only `state`, `current_time`, `terminal`, existing baseline/external/sample/cross method signatures, `next_time() -> Fraction | None`, `drain_at(time: Fraction) -> None`, `physical_trace_bytes() -> tuple[bytes, bytes]`, and `close() -> None`. Factory `create_physical_session(module, config, external_symbols, *, event_engine='python', event_sink=None, assignment_sink=None, on_commit=None) -> PhysicalSession`. `RustPhysicalSession` implements this contract using Tasks 3-4, and `EventSession.close()` sets terminal state. Test helper `capture_physical(module, config, operations, *, engine, limits=None)` captures state, traces, commits, and error/span; operations are ordered `(method_name, kwargs)` records.

- [x] Add both-engine differential tests with identical scripted operations; assert full state, trace bytes, commit dataclass fields, and error spans match. Force `max_records=2`/`max_dispatches=1` via a test adapter configuration and compare against default limits. Add malformed-frame tests for denominator zero, unknown symbols, regressing commit sequences, invalid status/counts, payload truncation, and mismatched nominal/effective coordinates.
- [x] Rebuild/install the optional wheel and run `AMSFORGE_REQUIRE_RUST_RUNTIME=1 python -m pytest -q tests/runtime/rust_core/test_physical_adapter.py tests/runtime/rust_core/test_physical_frames.py`; require intended failures first.
- [x] Implement strict decoding and passive sink/callback delivery. Drain every pending frame synchronously before returning to the coordinator. Provide immutable state inspection and update it from validated native output/snapshots. Native execution owns interpretation; never replay statements in Python. Callback or frame-validation failures close the native session. Preserve in-memory traces when no sinks are supplied and streamed behavior when sinks are supplied.
- [x] Run the command above and the complete `tests/runtime/rust_core` suite with the required-runtime guard; require no native skips and unchanged integer outputs.
- [x] Commit as `feat: adapt Rust physical sessions for co-simulation`.

### Task 6: Coordinator engine injection and synchronization parity

**Files:** Modify `src/amsforge/runtime/cosim.py`, `tests/runtime/test_cosim.py`, `tests/runtime/test_mixed_synchronization.py`, `tests/runtime/test_cross_cosim.py`, `tests/runtime/test_sampled_voltage.py`; create `tests/runtime/rust_core/test_cosim_parity.py`.

**Interfaces:** Add keyword-only `event_engine: str = 'python'` to `CosimCoordinator.__init__`; use Task 5's factory. Replace direct `session.terminal = True` writes on exception with `session.close()`. Keep every synchronization algorithm branch engine-independent.

- [x] Parameterize reference synchronization scenarios over Python and Rust where the native runtime is required; keep ordinary Python-only tests runnable without the optional wheel. Add `observation_only_stop_does_not_consume_future_work`, `same_time_samples_are_not_refreshed`, reversed cross-notification order, repeated cross-feedback bounds, grouped NBA/edge work, final-value D2A batching, and source-before-clock ties. Compare exact `CosimRun` state, events, assignments, synchronization, samples, and bridge transfers across engines.
- [x] Run `AMSFORGE_REQUIRE_RUST_RUNTIME=1 python -m pytest -q tests/runtime/rust_core/test_cosim_parity.py`; require new engine-injection tests to fail first.
- [x] Inject session creation and use only the common contract. Keep sample capture, A2D binding order, cross activation order, D2A final batching, observation-only handling, and iteration counters unchanged.
- [x] Run that suite plus `python -m pytest -q tests/runtime/test_cosim.py tests/runtime/test_cosim_contracts.py tests/runtime/test_cosim_errors.py tests/runtime/test_mixed_synchronization.py tests/runtime/test_cross_cosim.py tests/runtime/test_sampled_voltage.py`; all must pass.
- [x] Commit as `feat: coordinate Rust physical event execution`.

### Task 7: Explicit mixed selection through supervised workers

**Files:** Modify `src/amsforge/runtime/event_engine.py`, `src/amsforge/project_commands.py`, `src/amsforge/project_job_{protocol,worker,publish}.py`, `tests/backend/test_project_job_{protocol,worker,publish}.py`, `tests/integration/test_default_event_engine.py`; create `tests/integration/test_rust_mixed_selection.py`.

**Interfaces:** Keep `resolve_event_engine(requested, *, mixed)` signature; allow explicit mixed Rust but preserve domain defaults. Add `event_engine: str = 'python'` to `CapturedProjectJob` and keyword-only `capture_job`; emit descriptor schema `1.3` containing the selected engine and existing optional measurement/recording fields. Decode 1.0/1.1/1.2 as Python; validate 1.3 exact keys and engine. Pass selection to the coordinator and record `runtime_identity()` for Rust mixed runs.

- [x] Add descriptor round-trip tests for both engines with/without measurement and recording. Assert legacy versions decode as Python, legacy descriptors with an engine field fail, and unknown 1.3 engines fail. Test omitted mixed engine, explicit overrides, unavailable Rust, pure-analog explicit-Rust rejection, worker result engine mismatch, timeout cleanup, recorder failure, and no-publication behavior.
- [x] Run `python -m pytest -q tests/backend/test_project_job_protocol.py tests/backend/test_project_job_publish.py tests/integration/test_rust_mixed_selection.py`; require intended failures before implementation.
- [x] Carry selection through parent capture, worker invocation, in-process construction, and result validation. For schema 1.3 use the existing base descriptor keys plus mandatory `event_engine`; allow `measurement` only as the existing validated request/digest block, and infer recording from the paired input roles. Reject extra keys, incomplete recording pairs, and null measurement blocks. Preserve strict legacy layouts. Validate Rust identity before/after execution and bind worker evidence to the request. Do not change benchmark engine policies, default selection, supervision budgets, or analysis/compile paths.
- [x] Run the command above plus worker/supervisor tests and default-engine tests, using the rebuilt extension for positive Rust cases. Require Python-only missing-runtime cases to run in a separate environment with no native distribution.
- [x] Commit as `feat: enable explicit Rust mixed project execution`.

### Task 8: Recording and extension-free offline verification

**Files:** Modify `src/amsforge/verification/source_cross{,_replay}.py`, `src/amsforge/runtime/rust_core/provenance.py`, `src/amsforge/probes/recording/reader.py` and existing manifest validators as needed; extend `tests/verification/test_source_cross_evidence.py`, `tests/probes/test_inspection_mixed.py`; create `tests/verification/test_rust_mixed_evidence.py`.

**Interfaces:** Keep `validate_saved_source_cross(run_dir, *, expected_job=None)` and `replay_source_cross(...)` public signatures. Python replay explicitly selects Python independently of saved engine provenance. Accept validated protocol-4 identity in manifest/recording evidence; require recording and manifest identity agreement and expected-job engine agreement.

- [x] Capture Rust mixed and source-cross runs with recording; inspect/replay in a subprocess where importing `amsforge_rust_runtime` is blocked. Assert successful exact replay. Rehash altered synchronization order, removed D2A applications, changed cross identity, and mismatched recording engine identity; each must fail. Preserve protocol-2/3 saved-inspection cases and verify malformed protocol-4 evidence fails.
- [x] Run `python -m pytest -q tests/verification/test_rust_mixed_evidence.py tests/verification/test_source_cross_evidence.py tests/probes/test_inspection_mixed.py`; require intended failures first.
- [x] Update evidence shape/version acceptance and replay selection only. Keep independent strict-side reconstruction, captured-source rebuilding, complete sync comparison, recording bounds, and tamper checks intact; offline inspection must not call `load_runtime()`.
- [x] Repeat those suites with a rebuilt extension for capture and a separate pure-Python environment for replay/inspection; require both to pass.
- [x] Commit as `feat: verify saved Rust mixed execution evidence`.

### Task 9: Installed two-wheel workflow and CI regression coverage

**Files:** Extend `tests/release/test_default_rust_install.py`, `tests/release/test_rust_runtime.py`, `tests/release/test_ci_contract.py`, `.github/workflows/ci.yml`; create `tests/release/test_rust_mixed_install.py`; update `native/event-runtime/README.md` and `docs/INSTALLATION.md`.

**Interfaces:** Reuse `scripts/release/build_rust_runtime.py --output-dir DIR` and `AMSFORGE_RUST_RUNTIME_WHEEL` for installed optional-wheel tests. The new installed test runs public project CLI/API from outside the checkout and exercises protocol-4 mixed execution and pure-Python offline inspection.

- [x] Add a two-wheel test asserting explicit Rust mixed provenance, Python-equivalent trace/state output, correct defaults, and successful offline inspection after omitting the native distribution from the inspection environment. Add a CI contract test ensuring the native job runs the new required-runtime suites while pure-package jobs keep Python overrides and missing-runtime checks.
- [x] Run new release and CI contract tests; confirm the intended missing capability/configuration failures.
- [x] Include the new suites in the existing native CI job and rebuild pinned wheels with the existing locked builder. Document matching protocol-4 installation, explicit Rust mixed selection, unchanged defaults, and no fallback. Do not change historical benchmark-family engine expectations.
- [x] Run `python -m pytest -q tests/release/test_rust_runtime.py tests/release/test_ci_contract.py tests/release/test_rust_mixed_install.py tests/release/test_default_rust_install.py` with the wheel environment configured; run applicable package/environment tests in the established matching-prefix Python environment.
- [x] Commit as `test: qualify installed Rust mixed execution workflows`.

### Task 10: Frozen physical qualification, documentation, and branch review

**Files:** Create `tests/integration/rust_mixed_containers.py`, `tests/integration/test_container_rust_mixed.py`, `docs/acceptance/rust-mixed-cosimulation-20261019.md`; modify README, `docs/{ARCHITECTURE,COSIM_PROTOCOL,DECISIONS,ROADMAP,DEVELOPMENT_HANDOFF}.md`. Reuse existing RC feedback, sampled-voltage, discontinuity, and source-cross fixtures and container helpers.

**Interfaces:** New `run_acceptance(launcher: str, image: str, artifacts: Path) -> dict` runs installed physics and both-engine comparisons twice and records frozen revision/image/wheel identities, commands, semantic hashes, and counts. Env `AMSFORGE_REQUIRE_RUST_MIXED=1` turns missing prerequisites into failures; `AMSFORGE_RUST_MIXED_IMAGE` selects the pinned image and `AMSFORGE_RUST_MIXED_ARTIFACTS` retains evidence. Parameterize launcher as `docker` and `podman`.

- [x] Add the container test before its harness; assert a required missing image fails, each launcher records two matching repeats, every selected run actually reports the requested engine, and required physical cases cannot pass by skip. Physical cases cover RC A2D/D2A feedback, native external discontinuity, held-real samples, source-cross ties/inclusive stops, recording, and independent replay.
- [x] Run `python -m pytest -q tests/integration/test_container_rust_mixed.py` with required prerequisites deliberately absent; confirm the guard failure. Implement the harness by reusing installed-image helpers, not host imports or the old M7.4 image. Run focused harness tests before committing the candidate code.
- [x] Run the complete native suite and practical broader Python suite, recording counts and justified optional skips. Resolve failures with source fixes; never weaken existing acceptance tolerances. Obtain a clean frozen code revision, build Docker/Podman Rust images from it, and run each launcher's physical cases with required-ngspice/native-runtime guards. Invoke the new acceptance test separately per launcher with its image selected and `AMSFORGE_REQUIRE_RUST_MIXED=1`; archive logs outside source. Rebuild/rerun affected gates if product code changes after freezing.
- [x] Write the qualification record with actual pass/fail/skip counts and evidence hashes. Add a new architecture decision for the qualified explicit mixed scope, linked to this approval and the evidence; preserve ADR-033 defaults and historical records. Update support/limitations in the other listed docs. If a required gate cannot run or fails, document the remaining gap and leave adoption pending.
- [x] Use `superpowers:requesting-code-review` for a fresh whole-branch review and fix substantive findings, rerunning affected checks. Use `superpowers:verification-before-completion` and `superpowers:finishing-a-development-branch` for final integration. Report the frozen product revision separately from final documentation commits and any push status; do not publish a release.

## Self-review and execution handoff

Coverage: exact time and ordering (Tasks 1-3), external ownership and cross bodies
(4), bounded output and lifecycle (4-5), synchronization and observation stops
(6), supervised selection and provenance (7), offline replay and recording (8),
installed compatibility/CI (9), actual analog gates and acceptance evidence (10).
The five Review Focus conditions each have explicit owning tests above.

The native frame layout is private; physical tuples use canonical hex time pairs
from Task 1, and all Python/native consumers change together in Task 3. Public
artifact schemas and integer-session APIs remain unchanged. If implementing a
task reveals a required public semantic change, return to design review rather
than silently expanding scope.

Recommended execution method: Native. Tasks share the interpreter, protocol,
adapter, and worker interfaces in a strict dependency chain; one implementer can
preserve that context while focused tests guard each commit. A fresh whole-branch
review is still required. Subagent-driven execution is available if the owner
prefers independent implementation/review gates per task at additional cost.

The owner approved this plan and inline execution on 2026-10-20. Implementation
and physical qualification are recorded under ADR-034; whole-branch review and
final integration are tracked in the execution ledger and acceptance record.
