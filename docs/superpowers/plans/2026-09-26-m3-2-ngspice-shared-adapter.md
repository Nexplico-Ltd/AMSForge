# M3.2 ngspice Shared-Library Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run a bounded event-only AMS-IR session against real ngspice through a shared-library `AnalogAdapter`, proven by a closed-loop RC feedback fixture.

**Architecture:** Keep `CosimCoordinator` and its generic bindings backend-neutral. Add immutable ngspice bridge configuration, a focused `ctypes` shared-library wrapper, and an adapter under the ngspice backend. Verify the real feedback path and deterministic traces in the pinned CI image through Docker and Podman.

**Tech Stack:** Python >=3.11, `ctypes`, `fractions.Fraction`, ngspice shared-library API from the pinned IIC-OSIC-TOOLS image, pytest, Docker, and Podman. No new product dependency.

**Spec:** `docs/superpowers/specs/2026-09-26-m3-2-ngspice-shared-adapter-design.md`

## Global Constraints

- Preserve the existing backend-neutral `AnalogAdapter`, `CosimCoordinator`, `A2DBinding`, and `D2ABinding` contracts.
- Keep all M3.2 bridge setup programmatic; add no source syntax, mixed-domain AMS-IR, or mixed-domain CLI.
- Run coordinator, DES, and ngspice in one container using ADR-009's pinned image digest.
- Use only ngspice shared-library stepping with solver state retained; do not restart transient analyses between boundaries.
- A2D output remains binary `0`/`1`; trip points are `threshold ± hysteresis / 2`.
- Crossing time is the first accepted transient sample satisfying the inequality; maximum step is distinct from event grouping, solver, and waveform tolerances.
- D2A changes are ideal instantaneous updates to configured external voltage/current sources; no slew or delay is implied.
- Same-time reevaluation is supported for capacitor-state circuits whose D2A update changes derivatives but not observed voltage instantaneously; direct algebraic feedthrough is unsupported in M3.2.
- Fail clearly when the shared library/API is missing or incompatible; never substitute the test adapter.
- All project text and code comments are English. Preserve source spans where applicable, do not alter goldens to hide failures, and do not commit generated run artifacts.

## Review Focus

- A missing, wrong-ABI, or wrong-version shared library must yield an explicit runtime/environment failure, never fallback; pin with `test_shared_library_missing_or_incompatible` and the container identity test.
- A callback arriving after halt/timeout must not mutate closed adapter state or race the coordinator; pin with `test_halt_waits_for_callback_shutdown` and `test_wall_clock_timeout_is_terminal`.
- A D2A channel must begin at the explicit deck-defined external-source value and receive the first DES value even when unchanged from a previous source callback; pin with `test_external_source_initial_value_and_first_update`.
- A2D initialization inside the hysteresis band, disabled edge direction, and zero hysteresis must have deterministic behavior; pin with `test_schmitt_baseline_inside_band` and direction parametrization.
- A crossing pulse shorter than the configured maximum step may be missed; document the limitation and pin the acceptance fixture to a monotonic segment with at most one crossing per step.

## File Map and Dependency Order

- `src/amsforge/backends/ngspice/cosim_config.py`: frozen ngspice-specific A2D observation and D2A external-source configuration plus threshold state logic.
- `src/amsforge/backends/ngspice/shared.py`: ngspice C ABI declarations, dynamic library loading, callback lifetime, command execution, and controlled shutdown.
- `src/amsforge/backends/ngspice/cosim_adapter.py`: `AnalogAdapter` implementation, stop/resume boundaries, callback-to-arrival conversion, and ngspice errors.
- `src/amsforge/backends/ngspice/__init__.py`: public backend exports for the adapter and configuration types.
- `tests/backend/test_ngspice_cosim_config.py`, `test_ngspice_shared.py`, and `test_ngspice_cosim_adapter.py`: pure configuration, fake-library ABI, and adapter contract coverage.
- `tests/runtime/fixtures/ngspice_rc_feedback.vams` and `tests/integration/fixtures/ngspice_rc_feedback.cir`: schema 1.7 event process and matching external-source RC deck.
- `tests/backend/test_ngspice_cosim_integration.py` and `tests/backend/run_ngspice_cosim.py`: real solver feedback assertions and stable artifact writer.
- `docker/amsforge-env.sh`, `docker/tool-manifest.yml`, and `tests/container/test_container_contract.py`: shared-library identity/hash and validation-status provenance.
- `tests/integration/test_container_ngspice_cosim.py`: clean-revision repeated-run acceptance through both container launchers.
- `README.md`, `docs/PRD.md`, `docs/ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/COSIM_PROTOCOL.md`, `docs/CONTAINER_RUNTIME.md`, and `tests/docs/test_milestone_alignment.py`: public milestone and architecture contract.

Tasks are sequential: define bridge configuration and its deterministic A2D state machine, implement and test the C ABI wrapper, connect it to the generic protocol, prove the closed-loop circuit, then add container provenance/acceptance and document the implemented checkpoint.

---

### Task 1: ngspice bridge configuration and A2D state machine

**Files:** Create `src/amsforge/backends/ngspice/cosim_config.py` and `tests/backend/test_ngspice_cosim_config.py`.

**Interfaces:** Produce frozen `NgspiceA2DConfig(bridge_id: str, node: str, threshold_volts: float, hysteresis_volts: float = 0.0, edge_direction: Literal["rising", "falling", "both"] = "both")`, frozen `NgspiceD2AChannel(channel: str, source_name: str, source_kind: Literal["voltage", "current"])`, and frozen `NgspiceCosimConfig(a2d: tuple[NgspiceA2DConfig, ...], d2a: tuple[NgspiceD2AChannel, ...], max_step_seconds: Fraction, wall_timeout_seconds: float, library_path: Path | None = None)`. Normalize nested sequences to tuples. Reject bool/nonfinite threshold values, negative hysteresis, nonpositive max step/timeout, duplicate bridge IDs/channels/source names, and invalid edge/source-kind labels. Multiple A2D comparators may observe the same analog node. The deck owns each external source's initial value. Add `A2DSchmittState(config)` with `initialize(value: float) -> int` and `observe(value: float) -> int | None`; `None` means no notification. An initial value inside the hysteresis band is classified against the center threshold.

- [ ] **Step 1: Write failing tests.** Add `test_config_rejects_nonfinite_and_boolean_numbers`, `test_config_rejects_duplicate_bridge_channel_and_source_ids`, `test_same_node_can_have_multiple_comparators`, `test_schmitt_baseline_inside_band`, `test_schmitt_uses_centered_trip_points`, `test_schmitt_filters_disabled_direction`, `test_zero_hysteresis_uses_center_threshold`, and `test_nonfinite_sample_fails`. Assert exact upper/lower trip comparisons and baseline `value >= threshold -> 1`, otherwise `0`.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m pytest tests/backend/test_ngspice_cosim_config.py -q`; expect missing module/API failures.
- [ ] **Step 3: Implement** the immutable configuration and pure state machine. Keep it independent of ngspice imports and runtime coordinator objects.
- [ ] **Step 4: Run** the Task 1 test command; expect PASS.
- [ ] **Step 5: Commit** with `feat: define ngspice co-simulation bridge settings`.

### Task 2: shared-library ABI wrapper

**Files:** Create `src/amsforge/backends/ngspice/shared.py` and `tests/backend/test_ngspice_shared.py`.

**Interfaces:** Produce `NgspiceSharedLibrary.load(path: Path, *, callbacks: SharedCallbacks) -> NgspiceSharedLibrary`, `load_deck(deck: Path) -> None`, `register_external_sources(sources: tuple[ExternalSourceBinding, ...]) -> None`, `command(text: str) -> None`, `wait_until_stopped(timeout_seconds: float) -> StopReason`, `close() -> None`, and frozen callback/source/result records in `shared.py`. Declare the exact exported C functions from the pinned ngspice shared API with `ctypes` argument and return types. Capture char/stat/error/controlled-exit/data/sync callbacks. Retain callback objects until the library has halted and detached. The wrapper must not import runtime coordinator types.

- [ ] **Step 1: Write failing fake-ABI tests.** Add `test_load_declares_required_symbols_and_signatures`, `test_callback_records_copy_values_before_return`, `test_external_source_sync_callback_returns_current_value`, `test_command_and_controlled_exit_errors_are_captured`, `test_halt_waits_for_callback_shutdown`, and `test_shared_library_missing_or_incompatible`. Assert callback values are copied, callbacks do no coordinator work, and close is idempotent after a completed halt.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m pytest tests/backend/test_ngspice_shared.py -q`; expect missing API failures.
- [ ] **Step 3: Implement** the C ABI wrapper using `ctypes.CDLL`, explicit signatures, a condition-protected callback queue/status state, `ngSpice_Init`/`ngSpice_Init_Sync`, deck loading, commands, and bounded background-thread halt/wait. Translate loader/symbol/API errors to a backend-specific `NgspiceLibraryError` with captured diagnostics.
- [ ] **Step 4: Run** the Task 2 test command; expect PASS.
- [ ] **Step 5: Commit** with `feat: wrap the ngspice shared library API`.

### Task 3: `AnalogAdapter` implementation

**Files:** Create `src/amsforge/backends/ngspice/cosim_adapter.py` and `tests/backend/test_ngspice_cosim_adapter.py`; modify `src/amsforge/backends/ngspice/__init__.py`.

**Interfaces:** Produce `NgspiceAnalogAdapter(deck: Path, config: NgspiceCosimConfig, *, library_factory: Callable[..., NgspiceSharedLibrary] = NgspiceSharedLibrary.load)` implementing the existing `AnalogAdapter` methods without modifying `src/amsforge/runtime/`. Validate a one-to-one match between `NgspiceA2DConfig.bridge_id` and `A2DBinding.id`, and between configured D2A channels and `D2ABinding.channel`. Validate deck vectors and external sources before transient dispatch. `initialize` returns all binary time-zero baselines; `advance(limit: Fraction)` returns the earliest configured DES/horizon stop or armed A2D crossing; `apply_updates(time, updates)` updates source callback values while stopped; `reevaluate(time)` returns the cached same-time RC observation without advancing time. Convert finite callback doubles with `Fraction.from_float`. Translate all backend failures to `CosimError` with time and bridge context where available.

- [ ] **Step 1: Write failing fake-library tests.** Add `test_initializes_all_a2d_baselines_at_zero`, `test_advance_stops_at_earliest_event_or_crossing`, `test_advance_never_passes_limit`, `test_crossing_rearms_after_hysteresis`, `test_apply_updates_batches_channels_in_binding_order`, `test_reevaluate_preserves_physical_time`, `test_callback_time_uses_exact_binary_fraction`, `test_wall_clock_timeout_is_terminal`, and `test_unmatched_bridge_or_channel_fails_before_run`.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m pytest tests/backend/test_ngspice_cosim_adapter.py -q`; expect missing adapter failures.
- [ ] **Step 3: Implement** stop-condition installation with separate inequalities for each armed A2D threshold and an exact time breakpoint, background execution/resume, stop-reason resolution from copied callback samples, and ideal external-source callbacks. Keep same-time `reevaluate` limited to the approved capacitor-state circuit class; reject unsupported deck/source configuration rather than silently approximating it.
- [ ] **Step 4: Run** the adapter test command and `PYTHONPATH=src python -m pytest tests/runtime/test_cosim.py tests/runtime/test_cosim_errors.py -q`; expect PASS without changes to generic runtime behavior.
- [ ] **Step 5: Commit** with `feat: implement ngspice analog adapter`.

### Task 4: closed-loop RC integration fixture

**Files:** Create `tests/runtime/fixtures/ngspice_rc_feedback.vams`, `tests/integration/fixtures/ngspice_rc_feedback.cir`, `tests/backend/test_ngspice_cosim_integration.py`, and `tests/backend/run_ngspice_cosim.py`.

**Interfaces:** The source fixture compiles through the existing schema 1.7 event-only path and provides A2D-owned integer state plus DES-written D2A state. The deck defines a capacitor-state RC node, configured `EXTERNAL` source channel(s), and transient analysis with the configured maximum step. The artifact runner accepts output directory and runtime configuration, constructs `CosimCoordinator` plus `NgspiceAnalogAdapter`, and writes canonical `synchronization.ndjson`, `events.ndjson`, `assignments.ndjson`, and `state.json` only after a successful run.

- [ ] **Step 1: Write failing integration assertions.** Add `test_real_ngspice_crossing_drives_des_and_d2a_feedback` to assert the run reaches its finite horizon, includes at least one A2D crossing and D2A update, moves the RC trajectory in the expected opposite direction after feedback, and emits source-ordered bridge/event records. Add `test_real_ngspice_failure_publishes_no_success_artifacts` for a malformed deck and pre-existing destination.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m pytest tests/backend/test_ngspice_cosim_integration.py -q`; expect shared library or integration assertions to fail before the implementation is complete.
- [ ] **Step 3: Implement** the RC deck and event fixture with exactly one threshold crossing per maximum step and capacitor-only same-time feedback. Use the explicit deck-defined external source initial value, finite inclusive horizon, and a sufficiently small maximum step; assert observable feedback through measured node samples.
- [ ] **Step 4: Run** `PYTHONPATH=src python -m pytest tests/backend/test_ngspice_cosim_config.py tests/backend/test_ngspice_shared.py tests/backend/test_ngspice_cosim_adapter.py tests/backend/test_ngspice_cosim_integration.py -q`; expect PASS in an environment with the required shared library.
- [ ] **Step 5: Commit** with `test: cover ngspice closed-loop co-simulation`.

### Task 5: shared-library provenance and container acceptance

**Files:** Create `tests/integration/test_container_ngspice_cosim.py`; modify `docker/amsforge-env.sh`, `docker/tool-manifest.yml`, `tests/container/test_container_contract.py`, and add or modify `tests/backend/run_ngspice_cosim.py` as needed.

**Interfaces:** Add `ngspice_shared_library` and `ngspice_shared_library_sha256` fields to `amsforge env`. Resolve the library from the pinned profile's ngspice library directory, inspect its required exported symbols, and hash the file. Any missing library/symbol/hash probe sets `validation_status: incomplete`; it must not prevent unrelated env fields from being emitted. Preserve current manifest fields and quoting behavior. The integration test follows `test_container_cosim.py`'s clean-revision context, rootless Podman, `/workspace:ro`, writable `/artifacts`, and bounded `/tmp` conventions.

- [ ] **Step 1: Add failing provenance and acceptance tests.** Add `test_ngspice_shared_library_identity_is_reported`, `test_missing_shared_library_marks_manifest_incomplete`, and `test_container_ngspice_cosim_reruns` parameterized over Docker and Podman. Require each launcher to build the pinned CI image from a clean committed revision and run the backend integration once per run, twice per launcher. Compare byte-identical bridge/DES traces and state; record `amsforge env`, library identity/hash, derived image ID, launcher, revision, commands, and outputs. Honor `AMSFORGE_REQUIRE_COSIM_CONTAINERS=1`; a skipped launcher does not count as acceptance.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m pytest tests/container/test_container_contract.py tests/integration/test_container_ngspice_cosim.py -q`; expect failures for missing provenance and test harness behavior.
- [ ] **Step 3: Implement** robust library discovery under `/foss/tools/ngspice/lib`, symbol probing, manifest emission/validation, and bounded per-subprocess timeouts. Build the clean pinned image and run both launchers twice; retain artifacts outside Git.
- [ ] **Step 4: Run** the Task 5 command and inspect the generated environment manifests and repeated-run artifacts; expect both launchers to pass with byte-identical required outputs.
- [ ] **Step 5: Commit** with `test: verify ngspice shared adapter in pinned containers`.

### Task 6: protocol, architecture, milestone, and regression documentation

**Files:** Modify `README.md`, `docs/PRD.md`, `docs/ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/COSIM_PROTOCOL.md`, `docs/CONTAINER_RUNTIME.md`, `docs/DECISIONS.md`, and `tests/docs/test_milestone_alignment.py`.

**Interfaces:** Document M3.2 as an implemented checkpoint only after Task 5 acceptance succeeds. Preserve the statement that v0.3 remains incomplete until all roadmap criteria pass. Update `COSIM_PROTOCOL.md` with M3.2 bridge threshold/hysteresis semantics, sample-based crossing resolution, maximum-step separation, source updates, and analog algebraic-feedthrough limit. Update `ARCHITECTURE.md` with the backend adapter boundary while keeping ngspice details out of front-end semantics. Record the accepted shared-library choice and pinned library identity in `DECISIONS.md`/container docs.

- [ ] **Step 1: Add failing documentation checks.** Add `test_m32_docs_align_on_shared_adapter_scope` to assert M3.2 appears in README, PRD, and roadmap; shared-library runtime scope appears in the protocol/architecture docs; and mixed-domain source compilation/full CDR remain explicitly deferred.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m pytest tests/docs/test_milestone_alignment.py -q`; expect the new alignment assertion to fail.
- [ ] **Step 3: Update** the listed English documentation, record actual acceptance results and environment identity, and add only the M3.2 checkpoint status supported by completed test evidence.
- [ ] **Step 4: Run** `PYTHONPATH=src python -m pytest tests/runtime tests/backend tests/container tests/docs -q`, then `PYTHONPATH=src python -m pytest -q`, followed by `git diff --check`. Inspect tracked changes for generated run artifacts.
- [ ] **Step 5: Commit** with `docs: record M3.2 ngspice adapter acceptance` after required Docker/Podman acceptance and regression checks pass.

## Plan Self-Review

- **Spec coverage:** Components and C boundary are covered by Tasks 1–3; threshold, hysteresis, time conversion, D2A updates, same-time RC restriction, timeout, and failures by Tasks 1–4; actual feedback by Task 4; shared-library identity and repeated Docker/Podman execution by Task 5; public contract and architecture updates by Task 6.
- **Step scan:** Each task names focused tests before implementation, explicit commands, interface artifacts, and a reviewable commit. The only physical analog accuracy claim is the configured maximum-step resolution; narrow pulses and direct algebraic feedthrough are called out as unsupported.
- **Type consistency:** Adapter configuration and library factory feed the methods required by the existing `AnalogAdapter`; generic bindings map IDs/channels to ngspice-specific settings; callback times enter the runtime as `Fraction`.
- **Review Focus coverage:** Missing library/API is covered by Tasks 2 and 5; callback shutdown/timeouts by Tasks 2–3; external source initial/default behavior by Tasks 3–4; hysteresis/direction cases by Task 1; sample-missed crossings by Task 4 and documented fixture constraints.
- **Proportion:** Six tasks follow the subsystem's dependency order and avoid changing the generic runtime or adding a CLI. Each task has a standalone test cycle.
