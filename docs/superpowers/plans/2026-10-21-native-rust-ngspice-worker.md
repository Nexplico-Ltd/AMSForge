# Native Rust/ngspice Worker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute the supported project mixed workload in a Python-independent Rust worker and compare it fairly with Python/ngspice.

**Architecture:** Keep a shared Python frontend, supervisor, publisher, and independent verifier. Prepare immutable execution inputs once, then select a Python, hybrid, or native Rust worker. The native executable reuses the event core through typed delivery and owns the coordinator, direct ngspice adapter, recording, checks, and private results.

**Tech Stack:** Python >=3.11; pinned Rust/cargo 1.75.0; existing num-bigint 0.4.6, num-traits 0.2.19, serde 1.0.217, serde_json 1.0.138, PyO3 0.23.5 for the optional binding only; pytest; pinned OpenVAF/patched ngspice; Docker and Podman. Proposed native-worker dependencies: sha2 =0.10.9, libc =0.2.190, flate2 =1.1.10 with default features disabled and `zlib` enabled. Resolve, license-inventory, and verify their transitive lock under Rust 1.75.0 in Task 4; cached package presence is not build qualification.

**Spec:** [Approved migration design](../specs/2026-10-21-native-rust-ngspice-worker-design.md).

**Status:** Implementation plan and native/in-session execution approved by the owner on 2026-10-21. Task checkboxes track implementation; the plan remains separate from qualification evidence.

## Global Constraints

- The Rust worker must not embed Python, load libpython, import Python modules, spawn Python helper processes, or call back into Python.
- The shared CLI, deterministic frontend, elaboration, lowering, independent offline verification, and parent supervision/publication may remain Python.
- OpenVAF and ngspice remain external native dependencies.
- Exact rational physical time, nominal/effective coordinates, active/NBA ordering, zero-delay deltas, inclusive horizon, and separate dispatch/same-time limits remain unchanged.
- Source cross requires arrival-first operation and zero event-time grouping; preserve the 0.1 fs native refinement contract and verified `num_threads=1` policy.
- Mixed execution defaults to Python and event-only defaults to Rust throughout migration. No automatic fallback, relaxed tolerance, changed golden data, or unrecorded capability omission.
- One circuit/library owner per worker process; no Rust panic may unwind across C.
- Preserve worker deadline, cleanup reserve `min(5 seconds, 10% of the budget)`, process-group cleanup, independent validation, and atomic no-replace publication.
- Preserve recording signal identity, bounded buffers, canonical content, integrity scans, compression and fsync behavior; saved protocol-2/3/4 inspection remains extension-free.
- Linux x86_64 is the initial worker target; use the pinned Rust toolchain and locked build inputs. Keep generated wheels, binaries and run evidence out of commits.
- Documents, comments, configuration and commits are English; conversation is Japanese. Preserve `M73_HANDOFF.md` and `docs/ngspice-47-manual.pdf`.

## Review Focus

- Captured inputs can disappear or contain aliases, Unicode and logical `./` paths; execution/replay must use captured bytes and preserve source identity: Tasks 1 and 3.
- A valid hash does not make a bundle semantically valid; rehashed wrong types, duplicate keys, unsupported capabilities and inconsistent references must fail before native loading: Task 4.
- ngspice can call back during registration, teardown, or after a native error; copied data and callback ownership must remain valid and errors must prevent publication: Tasks 6 and 7.
- Cancellation or disk-full failure can occur after output sealing but before the terminal record or final rename; no successful result may escape: Tasks 10, 12 and 13.
- A native codec or backend identity may change bytes/provenance while decoded values look correct; saved-run validators must detect tampering and compressed equivalence must be tested explicitly: Tasks 11 and 13.

## Structure, dependencies and execution setup

This is one dependent migration, not parallel independent rewrites. Tasks 1-4
establish the boundary; 5-9 implement native execution; 10-12 complete its output;
13-14 integrate and qualify it; 15-16 measure and record the decision. Each task
ends with a focused test cycle and its own commit. Use an isolated worktree at
execution time. Do not combine all stages into one commit or claim an early
internal stage as completed migration.

| Location | Responsibility |
| --- | --- |
| `src/amsforge/prepared_mixed/{model,codec,prepare,python_worker}.py` | Shared prepared bundle and reference-worker execution |
| `src/amsforge/runtime/cosim_backend.py` | Explicit backend/engine resolution |
| `src/amsforge/runtime/rust_core/native_worker.py` | Native executable discovery and identity, without importing PyO3 |
| `native/event-runtime/src/{python_bindings,physical_program,physical_delivery}.rs` | Optional binding, shared program constructor, typed native delivery |
| `native/cosim-worker/` | Separate executable crate with its own lockfile and dependency/license inventory |
| `native/cosim-worker/src/{bundle,error,identity,supervision}.rs` | Validated inputs, diagnostics, identity and inherited pipe |
| `native/cosim-worker/src/ngspice/{abi,library,callbacks,capability,adapter,monitors}.rs` | All solver-specific operations |
| `native/cosim-worker/src/{contracts,coordinator,cross}.rs` | Backend-neutral synchronization |
| `native/cosim-worker/src/output/{canonical,traces,recording,evidence,finalize}.rs` | Canonical bounded output and integrity checks |
| `scripts/performance/native_cosim_{config,runner,freeze,audit}.py` | New comparison protocol; historical runners remain unchanged |

Every directory above also gets a normal `__init__.py` or `mod.rs` as needed in
the task introducing it. Preserve existing module APIs; do not move unrelated
frontend or event-only code.

During execution, record the following baseline commands in the pinned builder
and native-enabled runtime, not an optional-extension-free host:

```bash
cargo +1.75.0 test --manifest-path native/event-runtime/Cargo.toml --locked --offline
python3 -m pytest -q tests/runtime/rust_core tests/runtime/test_cosim.py tests/runtime/test_cross_cosim.py tests/backend/test_project_job_protocol.py tests/backend/test_project_job_worker.py tests/backend/test_project_job_publish.py tests/backend/test_project_job_supervisor.py
```

An unavailable image/tool or known native CDR failure is a reported prerequisite
failure, not a skip that satisfies qualification. Dependency acquisition/builds
must finish before any ordinary timing starts.

## Decisions fixed by this plan

### Selection and evidence

Add project-mixed-only `--cosim-backend python|rust-hybrid|rust-native`.
Omitting it preserves today's `--event-engine` behavior: omitted/python selects
Python mixed execution; rust selects the existing hybrid. Explicit python requires
an omitted/python event engine; either Rust backend requires an omitted/rust
event engine. Conflicts and use on event-only/single-source commands fail clearly.
Selecting rust-native must not require the optional Python extension.

Use `CosimBackend(kind: str, event_engine: str)` and
`resolve_cosim_backend(backend: str | None, event_engine: str | None, *, mixed: bool)
-> CosimBackend`. The new selector is initially explicit and experimental.

Keep old event-engine evidence schema 1.0 unchanged. Native event evidence uses
schema 2.0 with exactly `schema_version`, `engine`, `implementation`,
`distribution_version`, `worker_sha256`, `core_source_sha256`; values include
`engine=rust`, `implementation=native-worker`. It has no invented extension hash
or live transport protocol number. Add manifest `cosim_backend` schema 1.0 with
exactly `schema_version`, `kind`, `prepared_bundle_sha256`, `build_identity_sha256`.
All three prepared workers record this block, using their actual kind; validators
retain legacy manifests without it. Native identity checking never imports Rust
bindings. Parent validation compares native worker/core identity with the selected
executable and bundle; offline readers validate recorded evidence without loading
the executable. Native build identity carries compiler, target, locks, source,
dependency inventory, and actual linked zlib/ngspice identities.

### Prepared execution protocol

Keep captured-source job schema 1.3 readers unchanged. Introduce a separately
named prepared bundle schema 1.0 rooted at a private directory. Its descriptor
`prepared.json` has exactly `schema_version`, `kind`, `nonce`, `assets`, `prepared`;
`kind=amsforge-prepared-mixed`. The descriptor is limited to 16 MiB; exceeding
this new native/prepared-protocol limit is an explicit diagnostic, never silent
truncation or an unsupported claim about the legacy path.

`assets` is a lexically sorted object keyed by safe relative POSIX filenames;
each entry has exactly `sha256`, `size`, `role`, `logical_path`, `resolved_path`.
The last two are strings for captured source/input identities and null for
generated assets. Roles are `source`, `project`, `bridges`, `deck`, `policy`,
`solver`, `probe-plan`, `recording-policy`, or `prepared`. Reject absolute paths,
empty/dot/parent components, backslashes, NUL, symlinks, duplicate keys, unknown
fields, unexpected files and hash/size mismatches. Inventory the source tree
without rereading original logical paths. Hash open file descriptors and copy
validated assets into worker-private ownership before compilation/loading to
avoid a validate-then-reread substitution gap. Do not impose a new aggregate
source-size cap; stream large files under the existing job deadline.

`prepared` has exactly these file-reference keys: `module_ir`, `event_ir`,
`physical_program`, `source_spans`, `resolved_bridges`, `backend`, `runtime`,
`recording`, `manifest_seed`, `artifacts`, `observations`. `recording` alone may
be null. The other references point to canonical prepared JSON or canonical
artifact bytes in `assets`. `artifacts` is a file containing the ordered output
name -> asset-path map, including captured provenance assets. Do not inject an
engine/backend choice into prepared semantics: every arm consumes identical
bundle bytes, including nonce, within a paired trial. The required
`physical_program` asset is an envelope with exactly `schema_version`, `status`,
`program`, `diagnostics`: schema 1.0, status `supported` with a lowered program
and empty diagnostics, or `unsupported` with null program and source-located
diagnostics. Native workers reject unsupported status before native loading;
Python workers may still execute the validated event IR. Preparing a Python job
must not narrow its supported subset merely because Rust lowering rejects it.
Paired performance cells require supported status for every arm.

Python `PreparedMixedExecution` holds the decoded module, event module, resolved
config, optional native physical-program bytes and eligibility diagnostics,
source-span table, backend/runtime records,
prepared recording, manifest seed, artifact map and observation specification.
`prepare_mixed(job: CapturedProjectJob) -> PreparedMixedExecution`,
`write_prepared_bundle(directory: Path, prepared: PreparedMixedExecution,
*, nonce: str) -> Path`, and `read_prepared_bundle(descriptor: Path)
-> PreparedMixedExecution` are the shared entry points. Deserialize canonical
AMS-IR with the existing strict reader; never pickle Python objects.

Prepared backend/runtime/recording/observation records mirror the existing
dataclass fields and named runtime options, including `settle_d2a_before_a2d`,
capacitor/model-output/input node inventories, cross configuration, CDR observation
symbols/grids, source stop bounds, probe policy and bindings. Copy the current
field/type inventory into `docs/PREPARED_MIXED_PROTOCOL.md` in Task 1 before the
producer/consumer implementations. Rational fields use canonical hexadecimal
pairs and tagged numbers reuse existing integer/binary64 wire encodings; ordered
bindings/signals remain arrays. Source spans use the existing IR source-position
shape. Raw canonical module/artifact JSON stays opaque to Rust when only copied;
Rust need not parse arbitrary-size decimal IR coordinates to execute the lowered
physical program. Unknown/unimplemented requirements fail before OpenVAF/ngspice.

The Rust bundle exposes `PreparedBundle::read(descriptor: &Path)
-> Result<PreparedBundle, WorkerError>` and the matching structs `RuntimePolicy`,
`BackendConfig`, `RecordingSpec`, `ObservationSpec`, `SourceSpan`. It validates
references and supported capabilities even when all hashes have been recomputed.

### Native crate and launch contract

Keep `native/event-runtime` as a reusable core with a new optional `python`
feature, enabled by default to preserve existing builds. `extension-module`
enables `python` and `pyo3/extension-module`; gate all PyO3 imports/macros in
`lib.rs`, `python_bindings.rs`, and `transfer.rs`. Create the separate
`native/cosim-worker` crate, binary `amsforge-cosim-worker`, depending on the
event-runtime path with `default-features=false`. Do not change the event wheel's
version/protocol just to add an executable. License and pin both dependency trees.

`amsforge-cosim-worker --identity` emits build identity only. Actual execution is:

```text
amsforge-cosim-worker run --bundle PREPARED_JSON --result PRIVATE_RESULT --record TERMINAL_JSON --supervisor-fd FD
```

Require an inherited FIFO descriptor, new private paths, and the expected bundle
nonce. Exit 0 only after validated, sealed outputs and atomic success record;
exit 1 for execution/output failures and 2 for invocation/bundle refusal. Use the
existing terminal-record schema 1.0 and original-input digests so the parent
retains its current independent publication checks. The parent supplies backend
expectations separately; a bundle is not permission to launch another engine.

### Measurement policy to accept with this plan

Use one excluded warmup and five ordinary trials per arm/workload/launcher.
For Python/hybrid/native arm names P/H/N, repeat orders are PHN, HNP, NPH, NHP,
PNH, with scenario-index rotation; record the complete schedule before timing.
Worker and CLI are separate invocations/distributions, not nested elapsed timers
added together. Their boundaries are exactly those in the approved spec.

RC matrix uses existing feedback templates and horizon/delay/probe triples:
`(4000000,10000,1)`, `(4000000,1000,1)`, `(4000000,100000,1)`,
`(4000000,10000,0)`, `(4000000,10000,16)`, `(4000000,1000,16)`,
`(8000000,10000,1)`. The two delay-1000 scenarios are dense primaries. Use the
same analytic absolute/relative limits `1e-6`/`1e-4`, 32 scalar candidates,
1 ns tick, RC maximum step 1 us and 90-second production budget. These values
are copied from the existing performance workload, not simulator accuracy claims.

Add existing supported source-cross fixture cases with and without requested
recording; an analog-dominated control uses the same feedback model with
`(4000000,4000000,0)`. Record its actual DES count; do not call it analog-only.
Use full existing CDR 4096 UI and CP-PLL 40 us profiles for correctness and final
performance cells, retaining their 1800-second budgets and existing numerical
policies. Bind exact fixture names/hashes and requested grids in Task 15's frozen
manifest before official timing; use qualified fixture definitions, not new
hand-selected solver settings. Resolve baseline CDR capability failures before
claiming the full matrix. A partial matrix is labeled partial.

Per launcher, native/Python median wall ratios must be <=1.05 for both worker
and CLI cells, and <=0.80 for worker dense primaries. CLI dense cells retain the
1.05 nonregression gate; report any dilution by common preparation explicitly.
For each boundary, concurrent process-tree RSS must be <=Python + max(5%, 4 MiB),
and retain all existing workload-specific engineering caps. Report CPU without a
new CPU threshold. No failed/timeout/cancelled cell can qualify by computing a
median over its successful subset. Architecture completion and speed adoption
are separate verdicts. Approval of this plan accepts these proposed policy
values; the later freeze binds code, fixtures, binaries and images without
changing the policy after results are observed.

### Task 1: Freeze protocol, ownership and selection contracts

**Files:** Create `docs/PREPARED_MIXED_PROTOCOL.md`, `src/amsforge/prepared_mixed/model.py`, `src/amsforge/prepared_mixed/codec.py`, `src/amsforge/runtime/cosim_backend.py`, `tests/backend/test_prepared_mixed_protocol.py`, `tests/integration/test_cosim_backend_selection.py`; modify `docs/DECISIONS.md`, `docs/COSIM_PROTOCOL.md`.

**Interfaces:** Define the prepared protocol/types and `CosimBackend` resolver above; Python model fields mirror the existing runtime/recording dataclasses with no missing worker responsibility. Record a new accepted ADR for native-worker ownership under this approved design; preserve existing defaults.

- [x] Write failing tests `test_backend_engine_matrix`, `test_prepared_roundtrip_preserves_logical_paths`, `test_duplicate_or_unknown_descriptor_keys_rejected`, and `test_unsupported_capability_rejected`. Assert omitted backend+rust selects hybrid, native+python fails, `./`/Unicode source paths survive, bool is not an integer, and canonical rational/tagged values round-trip exactly.
- [x] Run `python3 -m pytest -q tests/backend/test_prepared_mixed_protocol.py tests/integration/test_cosim_backend_selection.py`; require failure from the absent new interfaces.
- [x] Implement the model, strict codec, resolver and exhaustive field/ownership tables. Export all backend/runtime/observation fields by inspecting `project_commands.py`, `cosim_adapter.py`, recording models and the accepted contracts. Protocol tests must assert the complete required field inventory, not just selected fields.
- [x] Run the same tests plus `tests/backend/test_project_job_protocol.py` and `tests/runtime/rust_core/test_provenance.py`; require pass with existing schemas unchanged.
- [x] Commit as `Define native mixed worker execution contracts`.

### Task 2: Make the event core independently linkable

**Files:** Create `native/event-runtime/src/python_bindings.rs`, `native/event-runtime/src/physical_program.rs`, `native/event-runtime/tests/no_python.rs`; modify `native/event-runtime/{Cargo.toml,Cargo.lock,pyproject.toml}`, `native/event-runtime/src/{lib,transfer}.rs`, `scripts/release/build_rust_runtime.py`, `tests/release/test_rust_runtime.py`.

**Interfaces:** `physical_program::create_session(program: &[u8], watched: Option<&[String]>) -> Result<Session, RuntimeError>` factors current PhysicalCore construction for both binding and native consumers. `NativeBatch` remains plain Rust data; apply PyO3 macros/methods only under `python`.

- [x] Add `physical_core_links_without_python` calling the shared constructor with a physical fixture and asserting exact next time/state. Add wheel compatibility assertions for unchanged `Core`, `PhysicalCore`, `NativeBatch`, protocol 4 and render hooks.
- [x] Run `cargo +1.75.0 test --manifest-path native/event-runtime/Cargo.toml --locked --offline --no-default-features --test no_python`; require RED before the new feature-independent constructor exists.
- [x] Implement the feature separation and shared constructor; update the optional distribution inspection to include the new source files, retaining default binding behavior.
- [x] Run core tests both with and without default features and the existing rebuilt-wheel native-backed runtime suite. Check `cargo tree --no-default-features` has no PyO3 branch. Require no event-only or hybrid behavior changes.
- [x] Commit as `Separate Python bindings from the reusable event core`.

### Task 3: Prepare once and execute the Python reference from the bundle

**Files:** Create `src/amsforge/prepared_mixed/prepare.py`, `src/amsforge/prepared_mixed/python_worker.py`, `tests/backend/test_prepared_mixed_execution.py`; modify `src/amsforge/{project_commands,project_job_worker}.py`, `src/amsforge/probes/recording/project.py`.

**Interfaces:** Implement `prepare_mixed`, bundle writer/reader, and `run_prepared_python(descriptor: Path, result: Path, record: Path, supervisor_fd: int, *, event_engine: str) -> int`. Both python and rust-hybrid use this entry point; legacy captured-source execution remains readable. Factor preparation/execution within the existing orchestration rather than copying it wholesale.

- [x] Add `test_prepared_reference_matches_shipping_outputs` for no probes, 16 probes, held-real and source-cross fixtures. Assert scientific trace/state/recording bytes match, required manifests validate, compilation happens once per worker, and frontend preparation runs only in the parent. Add `test_prepared_run_survives_source_removal`, `test_python_eligibility_is_not_narrowed_by_native_lowering`, and invalid-input no-output tests.
- [x] Run `python3 -m pytest -q tests/backend/test_prepared_mixed_execution.py`; require RED from the absent prepared execution path.
- [x] Implement preparation of native-neutral IR, physical program, resolved bindings, original input/provenance captures, deck/lowering assets, source maps, recording and CDR grids. Serialize manifest seed as preparation evidence, never as a fabricated native readback. Run normal Python coordinator/adapter execution from reconstructed prepared data without reparsing original sources.
- [x] Run those tests plus `tests/backend/test_project_job_worker.py`, `tests/integration/test_project_probe_recording.py`, and `tests/verification/test_source_cross_evidence.py`; require pass. Retain before/after shipping-Python regression evidence for Task 15.
- [x] Commit as `Execute reference mixed workers from captured prepared inputs`.

### Task 4: Build a strict native bundle reader and executable boundary

**Files:** Create `native/cosim-worker/{Cargo.toml,Cargo.lock,rust-toolchain.toml,LICENSE,NOTICE,dependencies.json,README.md}`, `native/cosim-worker/src/{lib,main,bundle,error,identity,supervision}.rs`, `native/cosim-worker/tests/{bundle,invocation}.rs`, `scripts/release/build_cosim_worker.py`, `tests/release/test_cosim_worker_build.py`.

**Interfaces:** Implement `PreparedBundle::read`, `WorkerError { category: String, message: String, span: Option<SourceSpan>, time: Option<PhysicalTime>, iteration: Option<usize> }`, and `supervision::check(fd: RawFd) -> Result<(), WorkerError>`. `identity::read() -> BuildIdentity` returns metadata; execution dispatch remains explicit unsupported until Task 12. No incomplete worker may emit success.

- [x] Add tests `rejects_rehashed_semantic_corruption`, `rejects_path_escape_and_symlink_swap`, `requires_supervisor_pipe`, `rejects_unknown_requirements_before_loading_solver`, and `identity_needs_no_python`. Assert duplicate/nonfinite JSON, leading-zero rationals, invalid spans/targets and count mismatches fail with no private result/record; identity mode alone needs no pipe.
- [x] Run `cargo +1.75.0 test --manifest-path native/cosim-worker/Cargo.toml --locked --offline`; initially require RED because no worker manifest exists. Resolve the newly pinned lock as an explicit build preparation step, then use locked/offline verification thereafter.
- [x] Implement the reader and executable, `sha2` hashing, safe descriptor-owned assets, syscall pipe checks using `libc`, and release build script. Build with `--release`; archive source/locks/licenses/tool identities. Verify Rust 1.75.0 compatibility for all resolved dependencies. A dependency failure requires an explicit compatible pin and recorded rationale, not a toolchain bump.
- [x] Run native tests and `python3 -m pytest -q tests/release/test_cosim_worker_build.py`; require executable invocation/identity parity, deterministic build metadata and no Python/PyO3 dependency. Native execution still refuses unsupported capability stages clearly.
- [x] Commit as `Add a Python-independent mixed worker boundary`.

### Task 5: Deliver typed physical events without protocol frames

**Files:** Create `native/event-runtime/src/physical_delivery.rs`, `native/event-runtime/tests/physical_delivery.rs`; modify `native/event-runtime/src/{lib,session,physical_inputs,physical_output}.rs`.

**Interfaces:** Define `PhysicalCommit` with target/value/effective/nominal time, sequence, delta, phase, process/statement/bridge IDs, insertion sequence and span; `PhysicalObserver::event(&mut self, event: &PhysicalEvent) -> Result<(), RuntimeError>` and `commit(&mut self, commit: &PhysicalCommit) -> Result<(), RuntimeError>`; `DrainState { completed_dispatches: usize, at_horizon: bool, empty: bool }`. Add `Session::drain_native_at(time: PhysicalTime, max_dispatches: usize, observer: &mut dyn PhysicalObserver) -> Result<DrainState, RuntimeError>`. Define `NativeUpdate { target: String, value: Value, bridge_id: String, span_index: usize }`; add `initialize_native(update: NativeUpdate, observer: &mut dyn PhysicalObserver) -> Result<(), RuntimeError>`, `commit_native_batch(updates: Vec<NativeUpdate>, time: PhysicalTime, observer: &mut dyn PhysicalObserver) -> Result<(), RuntimeError>`, and the same signature for `sample_native_batch`. Retain BigUint for sequences/deltas/insertion IDs; do not narrow arbitrary-precision coordinates to machine integers. Native updates store `Value`, not JSON.

- [x] Add `typed_delivery_matches_framed_delivery`, `late_invalid_typed_update_is_atomic`, `observer_failure_terminates_session`, and `native_delivery_does_not_build_physical_frames`. Compare callback sequence/coordinates/real bits across both routes; test active/NBA, split dispatch continuation, baseline/sample and 4096-bit rational times.
- [x] Run `cargo +1.75.0 test --manifest-path native/event-runtime/Cargo.toml --locked --offline --no-default-features --test physical_delivery`; require RED before implementation.
- [x] Factor interpreter/commit delivery to share semantics while selecting framed versus typed output. Emit each immutable commit once for native state/recording/trace consumers; retain all old protocol-4 encoding/validation paths. Use observer backpressure and existing dispatch bounds rather than unbounded typed queues or full-state copies after every arrival.
- [x] Run full core tests in both feature modes and existing native-backed frame corruption/parity tests; require unchanged framed bytes and equivalent native delivery. Record a test-only renderer call counter proving the native route never calls `PhysicalBatch::frame`.
- [x] Commit as `Expose bounded typed physical event delivery`.

### Task 6: Own the direct ngspice ABI and callbacks in Rust

**Files:** Create `native/cosim-worker/src/ngspice/{mod,abi,library,callbacks,capability}.rs`, `native/cosim-worker/src/contracts.rs`, `native/cosim-worker/tests/ffi.rs`, `tests/backend/fixtures/native_cosim_abi.c`, `tests/backend/test_native_cosim_abi.py`.

**Interfaces:** `NgspiceLibrary::open(path: &Path, callbacks: CallbackOwner) -> Result<Self, WorkerError>`, `command(&mut self, command: &str) -> Result<(), WorkerError>`, `circuit(&mut self, lines: &[String]) -> Result<(), WorkerError>`. `CallbackOwner` pins owned callback state and holds `Box<dyn AnalogObserver>`; `AnalogObserver::accepted(&mut self, observation: &AcceptedObservation) -> Result<(), WorkerError>`. Define `AnalogObserver` and `AcceptedObservation` in `contracts.rs`; the latter carries copied native time/hex, normalized selected voltages, accepted sequence and evidence. Use `libc` dlopen/dlsym in this adapter only.

- [x] Add C-shim-backed `callback_payload_is_owned`, `panic_is_latched_without_unwinding`, `callback_after_error_prevents_success`, `missing_or_wrong_symbol_refused`, and `c_layout_matches_pinned_headers`. Include callbacks during initialization/teardown, nonfinite values, command errors, wrong-thread/reentrant delivery, and controlled native exit.
- [x] Run `python3 -m pytest -q tests/backend/test_native_cosim_abi.py`; require RED with the absent native interface. Compile the shim against pinned native headers/patch declarations and use C sizeof/offsetof probes, not ctypes alone as ABI authority.
- [x] Implement pinned ABI declarations for init/sync/command/circuit/running/breakpoints, external-source callbacks and patched monitor/discontinuity APIs. Copy borrowed payloads, reject reentrancy, latch panic/errors until control returns, and retain callback state/library lifetime until execution and native teardown finish. No callback calls Python or recursively resumes the solver.
- [x] Run the C-shim tests and `cargo +1.75.0 test --manifest-path native/cosim-worker/Cargo.toml --locked --offline --test ffi`; require pass with no success record on callback failure and a clean close path.
- [x] Commit as `Bind ngspice directly with owned Rust callbacks`.

### Task 7: Port adapter control and native monitor evidence

**Files:** Create `native/cosim-worker/src/ngspice/{adapter,monitors}.rs`, `native/cosim-worker/tests/ngspice_adapter.rs`, `tests/backend/test_native_cosim_adapter.py`; modify native `capability.rs` and `contracts.rs`.

**Interfaces:** Extend backend-neutral `contracts.rs` with `AnalogAdapter`: `initialize(&mut self) -> Result<AnalogArrival, WorkerError>`, `advance(&mut self, limit: &PhysicalTime) -> Result<AnalogArrival, WorkerError>`, `apply_updates(&mut self, time: &PhysicalTime, updates: &[D2AUpdate]) -> Result<(), WorkerError>`, `reevaluate(&mut self, time: &PhysicalTime) -> Result<AnalogArrival, WorkerError>`, `sample_at(&mut self, time: &PhysicalTime) -> Result<Vec<SampledReal>, WorkerError>`. Define arrival/A2D/cross/D2A/sample records by the existing Python contract. `NativeNgspice::open(config: &BackendConfig, observer: Box<dyn AnalogObserver>) -> Result<Self, WorkerError>` implements it.

- [x] Add `native_rc_matches_reference_adapter`, `native_thread_readback_requires_exactly_one`, `rejected_trial_does_not_change_monitor_history`, `same_time_external_discontinuity_matches_reference`, `native_horizon_and_requested_stop_are_resumable`, and `missing_capability_is_not_silently_ignored`.
- [x] Run `python3 -m pytest -q tests/backend/test_native_cosim_adapter.py` in the qualified runtime; require RED before the native adapter exists, not an optional skip.
- [x] Port existing accepted adapter behavior: native time normalization, retained-vector selection, Schmitt state, foreground resume, bounded callback batches at 1024 observations, pending-notification cap, requested sampling, storage/save-none, model-output and source monitors, stop extension and solver options/readback. Runtime setup reads native capability sidecars and verifies actual library hashes; prepared data never substitutes for capability checks.
- [x] Run native adapter/C-shim tests plus existing physical crossing, source-cross, discontinuity, storage and probe capability tests. Require analytic RC agreement and unchanged actual accepted timestamps and limits on both launchers.
- [x] Commit as `Port supervised ngspice adapter and monitor control to Rust`.

### Task 8: Implement exact native coordination against deterministic adapters

**Files:** Create `native/cosim-worker/src/coordinator.rs`, `native/cosim-worker/tests/coordinator.rs`, `tests/runtime/test_native_cosim_parity.py`; modify native `contracts.rs`.

**Interfaces:** `Coordinator<A: AnalogAdapter>::new(policy: RuntimePolicy, bindings: BindingSet, session: Session, adapter: A) -> Result<Self, WorkerError>`; `run(&mut self, output: &mut dyn RuntimeObserver) -> Result<RunSummary, WorkerError>`. Define `BindingSet` in `contracts.rs` with ordered A2D, D2A, sampled-real and cross binding arrays and the source-before-clock policy flag. Define `RuntimeObserver` extending `PhysicalObserver` with `sync(&mut self, record: &SyncRecord) -> Result<(), RuntimeError>` and `transfer(&mut self, transfer: &BridgeTransfer) -> Result<(), RuntimeError>`. `RunSummary` contains exact final time, ordered final state and dispatch/iteration counters. Keep arbitrary-precision observation/transfer IDs and only use usize for explicitly bounded buffers/iteration limits.

- [x] Add `arrival_first_matches_python`, `nba_edges_use_next_delta`, `grouped_nominal_order_is_preserved`, `zero_time_feedback_is_bounded`, `invalid_late_a2d_batch_is_atomic`, `observation_stop_does_not_dispatch_future_work`, and `inclusive_horizon_drains_all_deltas`. Differential fixtures include changed/unchanged D2A maps and multiple binding orders.
- [x] Run `cargo +1.75.0 test --manifest-path native/cosim-worker/Cargo.toml --locked --offline --test coordinator` and `python3 -m pytest -q tests/runtime/test_native_cosim_parity.py`; require RED before implementation.
- [x] Port the existing coordinator algorithm exactly using typed core delivery. Preserve distinct dispatch/same-time limits and source-before-clock tie policy where currently supported; source-cross grouping restrictions remain enforced. Read only needed native state values for D2A and changed-input tests.
- [x] Run new differential tests and `tests/runtime/test_cosim.py`, `test_cosim_errors.py`, `test_cross_cosim.py` against deterministic adapters. Require exact scientific trace/state equality and source-located error parity.
- [x] Commit as `Coordinate native analog and event execution at exact boundaries`.

### Task 9: Complete source-cross and arrival-sampling coordination

**Files:** Create `native/cosim-worker/src/cross.rs`, `native/cosim-worker/tests/cross.rs`, `tests/runtime/test_native_cosim_cross.py`; modify `contracts.rs`, `coordinator.rs`.

**Interfaces:** `CrossHistory::initialize(value: Value) -> Result<Self, WorkerError>`, `accept(&mut self, value: Value, direction: i32) -> Result<Option<i32>, WorkerError>` and `validate_notifications(arrival: &AnalogArrival, bindings: &[CrossBinding]) -> Result<Vec<CrossNotification>, WorkerError>`. Bindings and observations use the exact identities in the prepared bundle.

- [x] Add `zero_plateau_preserves_strict_side`, `initial_zero_departure_does_not_fire`, `duplicate_identity_is_idempotent_but_changed_or_stale_is_rejected`, `held_real_refreshes_once_per_strict_arrival`, and `cross_order_matches_source_and_queued_work`. Include time-zero baseline, repeated same-time feedback and inclusive-stop source arrivals.
- [x] Run native cross and Python differential tests; require RED before the missing native cross behavior is implemented.
- [x] Implement accepted-only cross histories, owned-state initialization, held-real sampling before A2D/cross/DES, source-order activations and complete same-time reevaluation. Refuse nonzero grouping/unsupported tie policy before loading the solver for source-cross jobs.
- [x] Run source-cross differential/physical tests plus `tests/verification/test_source_cross_evidence.py`; require exact replayable synchronization logs and no activation on rejected trials.
- [x] Commit as `Preserve source cross and held-sample semantics in native coordination`.

### Task 10: Stream canonical traces and ordered state with bounded durability

**Files:** Create `native/cosim-worker/src/output/{mod,canonical,traces}.rs`, `native/cosim-worker/tests/output.rs`, `tests/runtime/test_native_cosim_output.py`.

**Interfaces:** `TraceWriter::create(path: &Path) -> Result<Self, WorkerError>`, `write_record(&mut self, record: &TraceRecord) -> Result<(), WorkerError>`, `finish(&mut self) -> Result<(), WorkerError>`; `WorkerOutputs` implements `RuntimeObserver` and `AnalogObserver`, using a single-threaded shared handle with checked nonreentrant borrows for callback and coordinator consumers. Render scientific numeric values through existing Rust canonical number rendering, not serde float formatting alone.

- [x] Add `canonical_rows_match_python_bytes`, `unicode_and_negative_zero_are_preserved`, `trace_buffers_are_bounded`, `disk_full_or_fsync_failure_has_no_success_record`, and `commit_and_trace_share_one_coordinate`. Assert 1024-record trace flush policy and at most 1 MiB encoded staging bytes except an individually checked oversized record; preserve existing trace output shapes and declaration order.
- [x] Run native output and Python byte-oracle tests; require RED before the new output layer exists.
- [x] Implement deterministic sorted-key JSON lines, exact decimal rational rendering, native-time hex, bounded streams and checked seal/sync/close. Keep all fallible rendering/validation before irreversible success recording; abort private files on failure and propagate original source context.
- [x] Run new tests plus `tests/runtime/test_trace_sink.py` and `tests/runtime/test_trace_batch.py`; require exact canonical content and failure propagation. Do not add a new callback-to-JSON-to-parser loop.
- [x] Commit as `Stream canonical native mixed traces with bounded buffers`.

### Task 11: Port passive recording with exact gzip compatibility

**Files:** Create `native/cosim-worker/src/output/recording.rs`, `native/cosim-worker/tests/recording.rs`, `tests/probes/test_native_cosim_recording.py`; modify native output observer integration.

**Interfaces:** `RecordingWriter::create(directory: &Path, spec: &RecordingSpec) -> Result<Self, WorkerError>`, `append(&mut self, observation: &RecordingObservation) -> Result<(), WorkerError>`, `finish(&mut self) -> Result<RecordingSummary, WorkerError>`. Define observation fields exactly as `probes/recording/model.py`; summary returns counts, stream digest, metadata bytes and evidence for final manifest assembly.

- [ ] Add `native_gzip_matches_python_bytes`, `all_acquisition_kinds_keep_passive_order`, `requested_grid_is_lazy_and_inclusive`, `uninitialized_signed_zero_and_huge_time_roundtrip`, and `tampered_stream_or_metadata_is_rejected`. Assert gzip mtime 0, no filename, level 6, default zlib strategy, header compatibility, 1 MiB buffering/record limit and 16 MiB metadata limit. Test unknown signals, duplicate/gapped sequences and oversized records.
- [ ] Run `python3 -m pytest -q tests/probes/test_native_cosim_recording.py` and native recording tests; require RED before implementation. Generate oracle bytes dynamically using the current reference writer, not edited golden data.
- [ ] Implement event/bridge/accepted/requested acquisition, signal IDs, source references and deterministic counts/metadata. Use flate2's zlib backend linked to the same qualified zlib build as Python; verify actual identity. Finish gzip, fsync and fully read/validate the staged recording before success, matching the reference obligations.
- [ ] Run new tests and existing recording codec/reader/compatibility/memory/engine-crosscheck tests. If compressed bytes differ, investigate header/backend/stream strategy first; do not relax equality or invent a codec revision inside this task. A required compatibility-contract change returns to design review before measurement freeze.
- [ ] Commit as `Record native mixed observations with reference-compatible compression`.

### Task 12: Assemble a complete native worker result and evidence

**Files:** Create `native/cosim-worker/src/{worker,compiler}.rs`, `native/cosim-worker/src/output/{evidence,finalize}.rs`, `native/cosim-worker/tests/finalize.rs`, `tests/backend/test_native_cosim_worker.py`; modify worker executable dispatch.

**Interfaces:** `worker::run(bundle: PreparedBundle, paths: WorkerPaths, supervisor_fd: RawFd) -> Result<(), WorkerError>`; `compiler::compile_model(directory: &Path, deadline: Instant) -> Result<CompilerEvidence, WorkerError>`; `finalize::finish(result: &Path, record: &Path, summary: RunSummary, evidence: RuntimeEvidence) -> Result<(), WorkerError>`. Define paths/compiler/runtime evidence in their owning modules; terminal bytes match existing schema 1.0.

- [ ] Add `native_result_has_required_artifact_inventory`, `openvaf_failure_keeps_logs_without_publishing`, `cdr_and_solver_evidence_comes_from_actual_runtime`, `cancel_after_seal_prevents_success`, and `final_integrity_scan_rejects_truncation`. Include original source captures, origin maps, bridges, model assets, native messages, solver readback, source-cross baseline/observations and CDR grids. Full native parent-validation/replay acceptance belongs to Task 13, after its new evidence reader exists.
- [ ] Run `python3 -m pytest -q tests/backend/test_native_cosim_worker.py`; require RED because native execution currently refuses incomplete capability stages.
- [ ] Wire validated bundle, OpenVAF child, typed core, adapter, coordinator and outputs. Generate actual capability/thread/solver evidence; copy only static provenance from the seed. Preserve current CDR event/control observation timing and all required artifact inventories. Seal/check/hash private files before an atomic terminal record; never perform final public rename from Rust.
- [ ] Run native finalization and artifact-schema tests plus existing parent worker/publication regression tests. Require no success record on IO, callback, compiler, supervisor or integrity failure. Do not claim native source-cross offline replay passes before Task 13.
- [ ] Commit as `Complete native mixed worker results and runtime evidence`.

### Task 13: Integrate explicit backend selection and independent parent checks

**Files:** Create `src/amsforge/runtime/rust_core/native_worker.py`, `tests/integration/test_native_cosim_selection.py`, `tests/verification/test_native_cosim_evidence.py`; modify `src/amsforge/{cli,project_commands,project_job_protocol,project_job_publish}.py`, `src/amsforge/runtime/rust_core/provenance.py`, `src/amsforge/verification/source_cross.py`, `src/amsforge/probes/recording/{project,reader}.py`, `src/amsforge/probes/inspection/inputs.py`.

**Interfaces:** `native_worker.resolve_executable() -> Path`, `identity(executable: Path) -> dict`, `command(executable: Path, descriptor: Path, result: Path, record: Path) -> tuple[str, ...]` with exactly one `{supervisor_fd}` argument. Implement the selection/evidence contract above without changing old descriptor defaults or importing the optional extension for native jobs.

- [x] Add tests for the complete backend/engine matrix, complete native parent validation, missing/mismatched executable, forged/rehashed native identity and bundle digest, old descriptor semantics, source replay with original inputs removed, and cancellation/deadline/descendant failures immediately before publication. Assert native execution, offline recording reading, inspection and source replay succeed when importing `amsforge_rust_runtime` is forbidden.
- [x] Run new integration/evidence tests; require RED from missing public native selection, preserving existing behavior for omitted selection.
- [x] Route prepared jobs to selected workers; retain shared monotonic supervision and final validation/rename. Extend event evidence schema reader explicitly for native schema 2.0 and reject cross-schema field substitution. Source-cross replay requires protocol 4 only for legacy schema 1.0; schema 2.0 requires native-worker identity instead. Extend every reader/inspection consumer found by `rg -n 'validate_engine_block|extension_sha256|protocol_version' src/amsforge`. Preserve old saved readers and reuse independent replay/recording validation without reducing their checks.
- [x] Run selector, old/new protocol, publication, supervisor, recording provenance and source-cross evidence suites. Require same no-replace/deadline behavior and no partial public output. Validate parent resource totals include native worker and compiler descendants.
- [ ] Commit as `Integrate explicit native mixed execution with independent validation`.

### Task 14: Qualify installed execution and absence of Python helpers

**Files:** Create `tests/integration/native_cosim_containers.py`, `tests/integration/test_container_native_cosim.py`, `tests/release/test_native_cosim_install.py`, `docker/Dockerfile.native-cosim-worker`; modify `docker/Dockerfile.rust-runtime`, `.github/workflows/ci.yml`, `docs/INSTALLATION.md`, `docs/ARCHITECTURE.md`, `docs/COSIM_PROTOCOL.md`.

**Interfaces:** `run_acceptance(launcher: str, image: str, artifacts: Path) -> dict` requires image identity and mandatory execution. Add `AMSFORGE_REQUIRE_NATIVE_COSIM=1`, `AMSFORGE_NATIVE_COSIM_IMAGE`, `AMSFORGE_NATIVE_COSIM_REVISION`, `AMSFORGE_NATIVE_COSIM_ARTIFACTS`; missing prerequisites fail when required. Build a native-only worker image with OpenVAF/ngspice/zlib and the executable, without Python/libpython/Python packages.

- [ ] Add `native_worker_needs_no_python_runtime`, `required_launchers_cannot_pass_by_skip`, `installed_identity_matches_bundle_and_executable`, and native-backed physical parity/recording/source-cross/cleanup gates. Verify the entire binary/transitive dynamic dependency closure, loaded mappings and child exec history, not just PATH or an ELF grep.
- [ ] Run the required container tests before adding packaging/integration; require RED due to missing native package/image, not a skip.
- [ ] Install the executable and build identity reproducibly. Execute prepared jobs under a pipe-owning supervisor outside the Python-free worker environment, record loaded libraries and subprocesses, and reject libpython/Python helper execution. Run Linux ABI/physical gates in fresh Docker and Podman images with immutable inputs and writable private outputs.
- [ ] Require all existing mixed claimed-subset gates, full source-cross replay, probe recording and engineering caps; run CDR/CP-PLL reference gates with unchanged limits. Reproduce/resolve any baseline VCO capability failure before claiming full support. Record focused plus broader regression failures explicitly; optional skips cannot satisfy required native coverage.
- [ ] Commit as `Qualify installed Python-independent Rust ngspice workers`.

### Task 15: Freeze and execute the fair comparison

**Files:** Create `scripts/performance/native_cosim_config.py`, `native_cosim_runner.py`, `native_cosim_freeze.py`, `native_cosim_audit.py`, `scripts/performance/native-cosim.json`, `tests/performance/test_native_cosim_comparison.py`; modify `docs/PERFORMANCE.md`. Keep historical `trial.py` Python-only mixed semantics unchanged.

**Interfaces:** `freeze(config: Path, output: Path) -> Path` creates a hashed immutable protocol manifest; `run(frozen: Path, artifacts: Path) -> int` executes its exact schedule; `audit(frozen: Path, artifacts: Path) -> dict` independently validates identities, completeness, semantics, ratios and caps. CLI modules expose `--config/--output`, `--frozen/--artifacts`, and audit `--frozen/--artifacts` respectively.

- [ ] Add synthetic-clock/resource tests proving independent worker/CLI boundaries, exact arm schedule, all failures retained, no incomplete-cell median qualification, no telemetry/ordinary pooling, codec/source/engine mismatch detection, fixed caps and old-harness nonregression. Assert standard RC rows exactly match the matrix above.
- [ ] Run `python3 -m pytest -q tests/performance/test_native_cosim_comparison.py`; require RED from missing freeze/runner/audit implementations.
- [ ] Implement prepared-reference/hybrid/native worker comparisons and full-CLI comparisons. Record matching package/executable/library/source hashes, native release build flags, original/prepared Python controls, source-cross fixture IDs/grids, CDR/CP-PLL fixture identities, exact commands, cache policy, metric units, raw observations and process-tree sampling limits. Freeze before official timing. Keep input preparation/external analytic checks outside worker timing and existing production validation inside CLI timing.
- [ ] Run harness tests, then `python3 -m scripts.performance.native_cosim_freeze --config scripts/performance/native-cosim.json --output artifacts/performance/native-cosim/frozen.json`. Run the frozen matrix separately/sequentially on Docker and Podman through `native_cosim_runner --frozen ... --artifacts ...`, then `native_cosim_audit` with the same arguments. Require every scheduled trial accounted for and independent semantic checks/byte comparisons on every success. No retries, warmup filtering changes, workload removal or policy tuning after seeing results. Preserve partial results if a required environment gate fails.
- [ ] Commit harness/protocol sources as `Compare complete native and Python mixed execution fairly`; retain raw builds/profiles/runs in ignored artifacts and seal evidence hashes separately.

### Task 16: Record outcomes and migration/adoption status

**Files:** Create `docs/acceptance/native-rust-ngspice-worker.md`; modify `docs/{DEVELOPMENT_HANDOFF,PERFORMANCE,ROADMAP,DECISIONS}.md`, `README.md`, and native worker README.

**Interfaces:** The acceptance record references exact measured revisions, frozen manifests, image/native identities, test logs, semantic checks, raw trial status, ratios, RSS/CPU and evidence-index hashes. Separate `architecture_complete`, `correctness_qualified`, and `performance_accepted` verdicts; a no-go or blocked full matrix is a valid reported result, not completed qualification.

- [ ] Audit the frozen comparison, required installed gates and source/evidence hashes; enumerate every unfulfilled stage/capability and preserve environment failures. Require zero unsupported assumptions in a full-migration verdict.
- [ ] Write per-launcher/per-workload results for both boundaries and the original-Python regression control. Explain shared preparation/parent costs, any codec/environment limitations and sampled-resource uncertainty. Make no universal Rust speed claim.
- [ ] Run `python3 -m pytest -q tests/docs tests/release/test_release_docs.py` and `git diff --check`; require pass. Cross-check acceptance claims against machine-readable audit output and actual command exit codes.
- [ ] Record the adoption recommendation under a separately accepted decision before changing defaults or retiring the hybrid execution path. Retain saved evidence readers regardless. If performance targets fail, keep explicit native execution available only at its qualified scope and keep Python mixed default.
- [ ] Commit as `Record native Rust ngspice migration qualification and comparison` and hand off the evidence-backed default/retirement decision.

## Self-review and execution handoff

Coverage: native independence/ownership -> Tasks 2, 4, 12, 14; shared frontend and
input equivalence -> 1, 3; typed delivery and semantic checks -> 5, 8, 9; native
ABI/capabilities -> 6, 7; complete recording/evidence/durability -> 10-12;
supervision/publication/backward compatibility -> 13; physical/install gates ->
14; fair worker/CLI measurements and controls -> 15; explicit outcome -> 16.
All five Review Focus items have named tests. Inspect protocol tables in Task 1
before implementing producers/consumers; unsupported missing fields are failures,
not defaults. Do not treat Task 16's future acceptance record as evidence today.

Recommended execution: native/in-session implementation in dependency order,
with independent whole-branch review and explicit stage checkpoints. Most tasks
share protocol/core/adapter interfaces, making simultaneous implementation prone
to conflicting assumptions. Subagent task-by-task implementation/review is also
available if the owner prefers that method; never parallelize ordinary timing
with reviews, tests, builds or other trials. Obtain owner review of this plan and
execution-method selection before product implementation, as required by the
approved design's handoff.
