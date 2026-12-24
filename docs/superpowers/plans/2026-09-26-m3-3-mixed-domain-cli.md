# M3.3 Mixed-Domain CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete M3 through validated mixed-domain source compilation and deterministic CLI co-simulation of a small RC feedback circuit.

**Architecture:** A strict bridge configuration reader feeds a backend-neutral schema 1.8 builder. Shared projection helpers separate validated analog and event views; a production runner connects OpenVAF, the existing ngspice adapter, and the existing coordinator. Existing atomic publication and diagnostics are reused.

**Tech Stack:** Python 3.11+, Lark, pytest, OpenVAF 23.5.0, pinned ngspice-44.2 shared library, Docker and Podman.

**Spec:** `docs/superpowers/specs/2026-09-26-m3-3-mixed-domain-cli-design.md` (approved by user).

## Global Constraints

- Introduce mixed-domain schema 1.8; preserve schemas 1.0 through 1.7 and existing CLI contracts.
- Configuration is UTF-8 JSON with `schema_version: "1.0"`; reject unknown fields, duplicate keys, unsupported versions, and non-finite numbers.
- Exact times use integer numerator/positive denominator objects; tick period is positive and event tolerance nonnegative.
- A2D is binary voltage sensing; D2A supports voltage/current numeric maps and `update: "ideal"` only.
- Keep ngspice node/source names and ABI details out of backend-neutral IR.
- Preserve source spans; configuration errors include path and JSON pointer.
- Retain capacitor-state and sampled-crossing limitations; reject UIC and unsupported direct feedthrough.
- Publish only successful runs atomically without replacing existing or concurrent destinations.
- Full CDR and correlation remain M4; reconcile the accepted architecture decision before claiming M3 complete.
- Project code, comments, documentation, and commit messages are English; user communication is Japanese.

## Review Focus

- JSON booleans masquerading as integers and duplicate nested keys must fail at a configuration pointer (Task 1).
- Shared parameters and unused declarations must project consistently without dangling references or duplicated IDs (Tasks 2/3).
- Bridge module/name mismatches and analog expressions reading event state must fail before any tool invocation (Task 2).
- Relative deck includes and model paths must resolve reproducibly from the staged run or fail explicitly (Task 4).
- A symlink or an empty destination created concurrently must be preserved on publication failure (Tasks 4/5).

## File Responsibilities

Create `src/amsforge/bridges/model.py` and `config.py` for immutable generic configuration and parsing; `__init__.py` exports the reader. Create `ir/build_mixed.py` and `ir/partition.py` for mixed construction and validated projections. Extend `ir/model.py`, `codec.py`, and `validate.py` for schema 1.8. Create `backends/ngspice/mixed_compile.py` and `mixed_simulate.py` for backend artifact generation and execution. Create `runtime/mixed_publish.py` for serialization/publication of mixed artifacts. Extend CLI routing with focused mixed command helpers in `src/amsforge/mixed_commands.py`. Modify existing frontend/build/runtime modules only where domain-aware eligibility and view validation require it; do not add another interpreter or scheduler.

## Execution Preparation

- [ ] Read AGENTS.md, README, PRD, ARCHITECTURE, DECISIONS, this plan, and its spec; inspect existing tests before behavior changes.
- [ ] Use using-git-worktrees to create an isolated branch for implementation and record the starting revision.
- [ ] Before each coding task, report Goal, Relevant requirement, Files likely affected, Tests to add/update, and Risks/ambiguities.
- [ ] Establish the baseline with `python3 -m pytest tests/ir tests/frontend tests/runtime tests/backend -q`; distinguish missing external dependencies from product failures.

### Task 1: Typed Bridge Configuration

**Files:** Create `src/amsforge/bridges/{__init__,model,config}.py`; create `tests/bridges/test_config.py` and JSON fixtures under `tests/bridges/fixtures/`.

**Interfaces:** `read_bridge_config(path: Path) -> BridgeConfiguration`; `parse_bridge_config(text: str, source_path: str) -> BridgeConfiguration`; `render_bridge_config(config: BridgeConfiguration) -> str`. Immutable `BridgeConfiguration` carries module name, ordered A2D/D2A specs, runtime settings, backend endpoint settings, and pointer provenance. `BridgeConfigError` carries path, pointer, and message. No dependency on frontend analysis.

- [ ] Write tests named `test_round_trip_configuration`, `test_duplicate_nested_key`, `test_bool_time_and_limits`, and `test_unknown_fields_and_versions`. Assert schema `1.0`, 1/1000000000 tick period, default tolerance 0, default limits 100/10000, preserved bridge order, newline canonical output, and path/pointer on failures.
- [ ] Add parameterized tests for non-finite values, invalid UTF-8, zero denominator, zero tick period, negative hysteresis, unsupported encoding/update, empty/duplicate IDs, unused backend endpoints, mismatched source kind/quantity, duplicate D2A source, and duplicate value-map keys including `0` versus `0.0`.
- [ ] Run `python3 -m pytest tests/bridges -q`; confirm failures reflect missing functionality.
- [ ] Implement frozen typed records and strict JSON parsing using duplicate-key detection and exact rational normalization. Match runtime defaults in `runtime/physical_time.py`; keep backend names in backend settings. Require all semantic bridge fields and explicit backend maximum step/wall timeout.
- [ ] Run `python3 -m pytest tests/bridges tests/runtime/test_physical_time.py tests/backend/test_ngspice_cosim_config.py -q`; require all passes.
- [ ] Commit as `feat: validate explicit mixed-domain bridge configuration`.

### Task 2: Mixed IR Construction and Serialization

**Files:** Create `src/amsforge/ir/build_mixed.py`, `tests/ir/test_mixed_ir.py`, and `tests/frontend/test_mixed_semantics.py`. Modify `ir/model.py`, `codec.py`, `validate.py`, `__init__.py`, and domain-aware eligibility in `frontend/semantic.py`, `frontend/support.py`, `ir/build.py`, `ir/build_event.py` as required.

**Interfaces:** `build_mixed_ir(result: AnalysisResult, config: BridgeConfiguration) -> IRModule`. Add ordered typed bridge records and configuration provenance to schema 1.8; existing IRModule construction retains defaults for old schemas. Use existing IRBuildError/IRValidationError conventions. Reader/render functions retain existing names.

- [ ] Write `test_mixed_schema_18_round_trip`: compile a module with electrical port `out`, a supported analog contribution, integer `sense`, integer `reacted`, and `always @(posedge sense) reacted = 1;`. Assert schema `1.8`, both process kinds, globally unique deterministic IDs, original spans, bridge pointer provenance, canonical round trip, and absence of ngspice endpoint names from IR.
- [ ] Add `test_bridge_module_mismatch`, `test_a2d_writer_rejected`, `test_cross_domain_read_rejected`, and tests for missing/type-mismatched symbols, duplicate owners, unsupported source syntax, malformed serialized bridges, and unknown schema fields. Assert diagnostics refer to offending source or config locations.
- [ ] Add `test_shared_parameter_domains` and `test_old_schema_bytes_unchanged` covering schemas 1.0–1.7; shared numeric parameters are allowed but event mutable state cannot be read by analog expressions.
- [ ] Run `python3 -m pytest tests/ir/test_mixed_ir.py tests/frontend/test_mixed_semantics.py -q`; confirm intended failures.
- [ ] Implement domain-aware eligibility using existing expression/statement lowering helpers and a shared ID allocator; never remove event-only/pure-analog restrictions from their public paths. Independently validate serialized schema 1.8 ownership/references.
- [ ] Run `python3 -m pytest tests/ir tests/frontend -q`; require all passes.
- [ ] Commit as `feat: represent validated mixed-domain semantics in AMS-IR 1.8`.

### Task 3: Validated Domain Projections and Backend Compilation

**Files:** Create `src/amsforge/ir/partition.py`, `backends/ngspice/mixed_compile.py`, `tests/ir/test_mixed_partition.py`, and `tests/backend/test_mixed_compile.py`. Modify backend lowering entry points only as required.

**Interfaces:** `partition_mixed_ir(module: IRModule) -> MixedPartitions`; fields `analog: IRModule`, `event: IRModule`, `a2d: tuple[A2DBinding, ...]`, `d2a: tuple[D2ABinding, ...]`. Analog view uses the existing analog schema contract; event view uses schema 1.7. `render_mixed_backend(module: IRModule, config: BridgeConfiguration) -> MixedBackendArtifacts` produces named canonical UTF-8 artifact content without executing tools or publishing.

- [ ] Write `test_partition_preserves_ids_and_spans`, `test_unused_declarations_and_shared_parameters`, and `test_projection_rejects_invalid_ir`. Assert every reference is declared, bridges resolve in the event view, electrical ports remain analog-only, and original schema 1.8 is not mutated.
- [ ] Add `test_mixed_analog_lowering` and `test_event_view_runs_existing_coordinator`: assert expected analog model/port template, and use the existing deterministic adapter to show edge-triggered DES reaction. No source reparsing or generated semantic approximations.
- [ ] Run `python3 -m pytest tests/ir/test_mixed_partition.py tests/backend/test_mixed_compile.py -q`; confirm intended failures.
- [ ] Implement validated projections selecting required declarations and immutable process nodes, retaining IDs/spans. Reuse binding validation, analog lowerer/renderer, and existing event session/coordinator unchanged where possible. Render `model.ir.json`, `model.va`, `model.cir`, and normalized `bridges.json` for backend compilation.
- [ ] Run `python3 -m pytest tests/ir tests/backend tests/runtime -q`; require unit passes and record any external integration skips separately.
- [ ] Commit as `feat: partition mixed IR for existing analog and event execution`.

### Task 4: Production Mixed Simulation and Atomic Artifacts

**Files:** Create `src/amsforge/backends/ngspice/mixed_simulate.py`, `src/amsforge/runtime/mixed_publish.py`, `tests/backend/test_mixed_simulate.py`, and `tests/runtime/test_mixed_publish.py`. Modify `backends/ngspice/simulate.py`, `provenance.py`, and `shared.py` only to expose reusable tool/deck/log helpers.

**Interfaces:** `run_mixed_simulation(source: Path, bridges: Path, testbench: Path, output_dir: Path, *, until_tick: int) -> None`; error is existing `SimulationError(stage, detail)` with enriched source/bridge/time context. `serialize_mixed_artifacts(module: IRModule, run: CosimRun, config: BridgeConfiguration) -> dict[str, bytes]` produces canonical IR/config/state/traces for the staged runner. Publication uses existing `_publish_new_directory`.

- [ ] Write `test_runner_compiles_before_adapter_start`, `test_runtime_limits_and_horizon`, and `test_manifest_provenance`: fake only tool/library boundaries; assert exact horizon `until_tick * tick_period`, actual coordinator behavior, source/config/deck hashes, tool/library identity, and all spec artifact names. State records values plus initialization status from EventSession rather than inventing it from nullable output.
- [ ] Add parameterized stage failures for config/IR, OpenVAF, deck binding, missing library/vector/source, unmapped D2A value, adapter convergence/timeout, write failure, and publication failure. Assert no destination, only private staging cleanup, and adapter closure exactly once where created.
- [ ] Write `test_relative_deck_dependency_policy`: reject deck includes or relative file dependencies not supported by existing validation/staging before backend initialization; diagnostic names the dependency. Preserve mandatory staged `model.osdi` loading. Do not silently resolve paths using the caller's arbitrary working directory.
- [ ] Write `test_existing_symlink_and_concurrent_destination_preserved`: preexisting symlink and injected empty directory at final publication both survive unchanged; staged output is removed.
- [ ] Run `python3 -m pytest tests/backend/test_mixed_simulate.py tests/runtime/test_mixed_publish.py -q`; confirm intended failures.
- [ ] Implement private staging, existing model/deck validation and OpenVAF compilation, endpoint conversion, retained ngspice adapter, coordinator invocation, canonical serialization, log capture, manifest, no-replace publication, and unconditional adapter shutdown. Do not execute batch ngspice alongside the shared-library transient.
- [ ] Run `python3 -m pytest tests/backend tests/runtime -q`; require focused unit passes.
- [ ] Commit as `feat: execute and publish mixed-signal runs atomically`.

### Task 5: Mixed CLI Routing and Diagnostics

**Files:** Create `src/amsforge/mixed_commands.py` and `tests/integration/test_mixed_cli.py`; modify `src/amsforge/cli.py`, `tests/ir/test_ir_cli.py`, and `tests/backend/test_cli.py`.

**Interfaces:** `run_mixed_compile(source: str, bridges: str, *, emit_ir: str | None, output_dir: str | None) -> int`; `run_mixed_simulate(source: str, bridges: str, testbench: str, output_dir: str, until_tick: int) -> int`. CLI parses `--bridges` for compile/simulate and delegates to these helpers.

- [ ] Write `test_mixed_ir_cli`, `test_mixed_backend_cli`, and `test_mixed_simulate_cli` using fixture source/config and fake external tools for host tests. Assert exit 0, schema/artifact contracts, and deterministic trace bytes.
- [ ] Add `test_mixed_requires_explicit_inputs`, `test_mixed_failure_diagnostics`, and `test_mixed_atomic_compile_failure`. Cover missing bridges/deck/horizon, unsupported option combinations, existing destinations, malformed decimal horizon, missing input files, and bad configuration pointers; assert nonzero exit and no published output.
- [ ] Run `python3 -m pytest tests/integration/test_mixed_cli.py -q`; confirm intended failures.
- [ ] Implement routing, reuse existing inclusive decimal `--until-tick` validation, retain mutually exclusive compile modes, and preserve old analog/event routes. IR-only output uses existing atomic file publication behavior.
- [ ] Run `python3 -m pytest tests/integration/test_mixed_cli.py tests/ir/test_ir_cli.py tests/backend/test_cli.py tests/runtime -q`; require all host tests pass.
- [ ] Commit as `feat: expose mixed-domain compilation and simulation in CLI`.

### Task 6: Physical Fixture and Synchronization Acceptance

**Files:** Create `tests/integration/fixtures/mixed_rc_feedback.vams`, `mixed_rc_feedback.bridges.json`, `mixed_rc_feedback.cir`, `tests/integration/test_container_mixed_cli.py`, and `tests/runtime/test_mixed_synchronization.py`. Reuse `tests/runtime/cosim_helpers.py` and container conventions in `test_container_ngspice_cosim.py`.

**Interfaces:** Production CLI from Task 5 is the sole physical acceptance entry point. Container tests parameterize Docker and Podman and require availability when `AMSFORGE_REQUIRE_COSIM_CONTAINERS=1`.

- [ ] Write deterministic adapter tests named `test_event_before_crossing`, `test_crossing_before_event`, `test_simultaneous_boundary`, `test_nba_edge_order`, `test_same_time_feedback`, and `test_zero_time_oscillation_is_bounded`. Use Task 2 mixed IR plus Task 3 projections; assert ordering, exact times, and bridge/time/iteration diagnostics.
- [ ] Write container acceptance assertions: at least one A2D crossing and D2A update, DES reaction, capacitor trajectory changing after feedback, inclusive final horizon, generated analog model actually loaded, complete provenance, and byte-identical IR/synchronization/event/assignment/state within each launcher over two runs.
- [ ] Commit fixture source-defined analog behavior using supported resistive contribution and a deck capacitor/external drive. Both source domains must affect execution; do not use an unused analog model as evidence. Use 1 ns tick period, 4 ms horizon, 10 us maximum step, threshold 0.9 V, hysteresis 0.04 V, and feedback map 0 -> 0 V, 1 -> -1.8 V as the initial M3.2-derived settings; ensure the finalized deck demonstrates reversal rather than relying on assumed topology.
- [ ] Run `python3 -m pytest tests/runtime/test_mixed_synchronization.py -q`; require all cases pass, including bounded failure.
- [ ] Commit as `test: exercise source-driven mixed-signal synchronization` before pinned acceptance so the container runs a clean revision.

### Task 7: Documentation Alignment and Final Evidence

**Files:** Modify `README.md`, `docs/{PRD,ARCHITECTURE,DECISIONS,ROADMAP,VERILOG_AMS_SUBSET,AMS_IR_SPEC,COSIM_PROTOCOL,CONTAINER_RUNTIME}.md`, `tests/docs/test_milestone_alignment.py`, and this plan. Create `docs/MIXED_SIGNAL_CONFIGURATION.md` for full JSON fields/examples and `docs/acceptance/m3-3.md` for evidence.

- [ ] Write documentation consistency tests asserting M3.3 public commands/schema and the accepted CDR/correlation M4 boundary; run `python3 -m pytest tests/docs -q` and confirm intended failures.
- [ ] Record ADR-012 as the user-approved M3/M4 scope alignment; correct ADR-011 and PRD checkpoint references together. Document schemas, configuration examples/defaults, artifact names, ideal D2A, sampled crossing limits, unsupported feedthrough, and dependency policy. Mark M3.3 awaiting physical acceptance rather than complete.
- [ ] Run `python3 -m pytest tests/docs tests/bridges tests/frontend tests/ir tests/runtime tests/backend tests/integration/test_mixed_cli.py -q`; require passes and explain external skips. Commit documentation and final fixture adjustments to establish a clean acceptance revision.
- [ ] Run `AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 python3 -m pytest tests/integration/test_container_mixed_cli.py -q --basetemp=/tmp/amsforge-m3-3-acceptance`; require both launcher cases pass with two CLI runs each. Retain artifacts outside git; record source revision, image IDs/digest, tool/library identities, commands, result counts, and deterministic comparisons. If environment prevents required runs, report missing acceptance and do not claim M3 complete.
- [ ] Compare Docker/Podman canonical outputs when recorded tool/image identities match; explain any discrepancy before acceptance. Run practical full regression with `python3 -m pytest -q`; record integration skips distinctly from passes and avoid rerunning expensive unchanged acceptance without reason.
- [ ] Inspect `git diff --check` and `git status --short`; ensure no generated model binaries, traces, or build directories are staged. Record evidence and mark M3 complete only after every requirement passes; final documentation commit cites the tested implementation revision, not a fabricated tested final revision.
- [ ] Commit as `docs: record M3.3 mixed-signal acceptance evidence` and report Implemented, Tests executed, Results, Known limitations, Documentation changed, and Suggested next task. M4 is next; MVP remains incomplete.

## Plan Self-Review

The seven tasks cover input/configuration, ownership and IR, projection/lowering,
execution/publication, CLI, synchronization/physical acceptance, and documentation.
Review Focus cases have tests assigned above. Interfaces use the same typed
configuration and projection records throughout; exact times and existing
runtime ordering are preserved. Acceptance requires real source-defined analog
behavior, both launchers, clean revisions, and no substitutions for missing
physical evidence. Implementation begins only after this written plan is
reviewed and an execution method is selected.

## Execution Record

All seven deliverables completed on `feature/m3-3-mixed-cli` in an isolated
worktree. Tested implementation revision: `02938bc27100805cdecc49f69d75ee3158d736a5`.
Task verification used `PYTHONPATH=src:.` and real production helpers. The final
suite passed: 876 passed, 1 host-library skip. Required Docker/Podman physical
acceptance passed twice per launcher; canonical artifacts also match across
launchers. An independent review's three Important findings were reproduced
and fixed. Two diagnostic-formatting minors remain documented.

Rulings and implementation choices are preserved in `docs/acceptance/m3-3.md`.
The planned extra OSDI build was unnecessary: the original pinned shared
library supports the `osdi` API command. A2D logical channel aliasing is rejected
explicitly; distinct channels may observe one node. Event projections retain
only parameters required by their expressions, including transitive dependencies.
Some proposed test names were implemented as parameterized cases or covered by
existing runtime/backend regressions rather than duplicate tests. Human prose
uses existing documentation checks rather than adding prose-only change detectors.

- [x] Task 1: Typed configuration.
- [x] Task 2: Mixed construction, serialization, and validation.
- [x] Task 3: Validated projections and backend rendering.
- [x] Task 4: Production mixed execution and atomic artifacts.
- [x] Task 5: Mixed CLI routes and failure handling.
- [x] Task 6: Source-driven RC and synchronization acceptance.
- [x] Task 7: Documentation alignment and final regression/physical evidence.

Branch integration remains the user's final choice; no push or merge has been
performed as part of implementation.
