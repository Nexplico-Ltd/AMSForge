# Adapted Noise-Free CP-PLL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Compile and execute an explicitly adapted noise-free hierarchical CP-PLL, proving restoring feedback and lock with independent references and pinned repeat runs.

**Architecture:** Deterministic project loading and elaboration produce source-mapped flat schema 1.10 IR. A checked event interpreter drives PFD/divider/VCO, while OpenVAF/ngspice implement CP/LPF equations. A typed sampled-real boundary supplies one held control-voltage snapshot per physical arrival.

**Tech Stack:** Python 3.11+, Lark, pytest, standard-library Fraction/Decimal/math, existing OpenVAF 23.5.0/ngspice-44.2 shared-library images, Docker and Podman. No new product dependencies.

**Spec:** `docs/superpowers/specs/2026-09-27-cp-pll-adapted-closed-loop-design.md` (approved).

## Global Constraints

- Upstream revision: `a6a1ea1c7dc2c300beb2b3e82d984122123a9c65`.
- Reference=50 MHz, nominal VCO=10 GHz, N=200, Icp=100 uA, Kvco=50 MHz/V, nominal control=0.9 V.
- R1=25 kohm, C1=250 pF, C2=5 pF; VCO control clamp=[0,1.8] V.
- Benchmark tick=1 fs; event grouping tolerance=0; nominal horizon=40 us; no UIC.
- VCO half-period=ceil((0.5/freq)/1e-15) ticks; pending edges are never rescheduled by later samples.
- PFD reset delay=300 ps, output delay=80 ps; divider toggle delay=50 ps.
- New features require source and independently loaded IR validation; schemas 1.0-1.9 retain their behavior and serialization.
- Originals, the accepted LPF adaptation, and reference/golden datasets are never modified merely to obtain a pass.
- Noise removal, ideal boundary drives, sampled VCO, selected source branches, and any sign changes are explicit benchmark adaptations.
- Both Docker and Podman must execute twice for acceptance; skipped launchers do not count.
- New documents, comments, configurations, and commits are English; generated builds/traces remain outside Git.

## Review Focus

1. One child module instantiated twice must keep separate state and override provenance; qualified names cannot collide with legal underscores in source identifiers (Task 3).
2. A delayed assignment must retain the captured value while its process keeps accepting inputs; simultaneous reset/input events must have the documented ordering (Tasks 6, 10).
3. An early analog crossing must sample control at that crossing, not at a later solver endpoint; same-time reevaluation must not refresh the held snapshot (Tasks 7, 8).
4. Loaded IR/configurations must reject forged aliases, bridge ownership, types, and schema versions without publishing results (Tasks 4, 7, 9).
5. High-rate VCO runs must retain provenance and complete measurements within bounded memory; short smoke runs cannot substitute for the 40 us acceptance (Tasks 9, 12).

## Preconditions and File Boundaries

Use using-git-worktrees at execution time; preserve any user changes and record the base revision. Read README, PRD, ARCHITECTURE, DECISIONS, the spec, and the tests named by each task. Before each coding task give the repository Goal/Requirement/Files/Tests/Risks summary. Each task follows red/green tests, documentation, diff checking, and a small commit. Do not rerun a full baseline solely for setup.

New modules have narrow responsibilities:

- `src/amsforge/project.py`: strict project manifest and captured input bytes.
- `src/amsforge/frontend/project_parser.py`: compilation-unit and instance AST parsing using the existing grammar/transformer.
- `src/amsforge/elaboration.py`: connectivity, specialization, source origins, and immutable flattened syntax.
- `src/amsforge/ir/extended.py`, `extended_validate.py`, `extended_codec.py`: schema 1.10 entities, validation, and payload codecs; old codecs delegate only for this version.
- `src/amsforge/runtime/event_timing.py`: checked computed delay and captured update scheduling.
- `src/amsforge/runtime/sampled_voltage.py`: typed binding, snapshot validation, and commit helpers.
- `src/amsforge/project_commands.py`: orchestration of existing compiler/runtime services, no language semantics.
- `src/amsforge/runtime/trace_sink.py`: ordered streaming trace ownership and cleanup.
- `benchmarks/cp_pll/reference/`: independent equations/events, convergence and golden generation; no production imports.
- `benchmarks/cp_pll/adapted/`: visibly adapted source/project/configuration/deck.
- `benchmarks/cp_pll/closed_loop_measure.py`: independent measurement/report routines, not compiler semantics.

## Locked Input and Serialization Contracts

Project JSON version 1.0 has exactly `schema_version`, `top`, and `sources`. Sources are a nonempty ordered list of unique relative UTF-8 file paths resolved relative to the manifest directory; reject absolute paths, traversal, nonregular files, and duplicate resolved paths. Top is one identifier. Capture all original bytes once for analysis, compilation, and hashing.

CLI adds `--project PROJECT` to analyze/compile/simulate. The existing positional source becomes optional only with --project; supplying both or neither is a usage error. Project analyze accepts --format; compile retains mutually exclusive --emit-ir or --backend ngspice/--output-dir. Mixed project compile/simulate requires --bridges; simulation additionally requires --testbench, --until-tick, and --output-dir. No verify command is promised by this checkpoint.

Named scalar instance syntax is `child #(.parameter(expression)) instance(.port(parent_symbol));`; override/connection lists may be empty. No positional connections, generate blocks, hierarchical expressions, arrays, electrical/event inout conversion, or implicit nets. Scalar event ports are declared input/output integer. Event inputs alias a driver; do not create copied state or additional writers.

Schema 1.10 retains existing module fields and adds `origins`. Each origin has `id`, `instance_path` (identifier array), `module_name`, `original_symbol` (nullable), `declaration_span`, and `override_span` (nullable). Canonical internal symbol IDs use declaration traversal indices; human instance paths are metadata, never encoded by lossy underscore concatenation. Every specialized declaration/process/statement records an origin ID through the schema 1.10 codec; original span payloads remain unchanged.

Add `IRComputedDelay(id, ticks_expr, span)`, `IRDelayedUpdate(id, target, value, ticks_expr, span)`, and `IRTriggerList(terms)` in extended.py. Computed-delay JSON kind is `computed_delay` with id/span/ticks_expr; delayed-update kind is `delayed_update` with id/span/target/value/ticks_expr. Process JSON in 1.10 uses `triggers` (array), not legacy trigger; each term has edge/symbol/span, edge in posedge/negedge/change. Expression kind `ceil` has one numeric operand, integer result, and null literal_value/symbol/operator; division remains binary `/`. Required fields are exact; unused payloads are null. Existing literal delays remain IRDelay and keep their representation.

Schema 1.10 permits constant variable declaration initializers before process dispatch. They are initialization metadata, not an extra process writer. This lets adapted state machines have one process owner for each state variable. Initializers may reference immutable parameters only; bridge-owned targets remain uninitialized until external initialization. Existing schemas continue rejecting variable initializers where currently required.

Bridge configuration version 1.1 retains 1.0 fields and adds `bridges.sampled_real` and `backends.ngspice.sampled_real`, both arrays. A semantic record has exactly id/target/channel/quantity/encoding/sample: quantity=voltage, encoding=real, sample=arrival_snapshot. Endpoint records have channel/node. Sample targets are mutable real variables with no initializer/writer. Binary and sampled-real IDs, targets, and channel ownership are checked together. Existing empty arrays and configuration 1.0 retain their contract.

## Task 1: Independent Numerical Policy and Upstream Inventory

**Files:** Create `benchmarks/cp_pll/closed_loop_policy.json`, `reference/README.md`, `reference/block_checks.py`, `tests/benchmarks/test_cp_pll_policy.py`; add upstream originals pfd/cp/vco/divider/pll_top and `closed_loop_provenance.json`. Do not overwrite existing provenance.json or LPF files.

**Interfaces:** `block_checks.vco_half_ticks(control: Decimal) -> int`; `block_checks.cp_lpf_derivative(control: float, auxiliary: float, pump: float, *, polarity: int) -> tuple[float,float]`. These helpers have no production imports.

- [ ] Write `test_nominal_half_period_and_extreme_controls`: assert half ticks=50000 at 0.9 V and positive periods at both clamps; check ceiling immediately either side of an integer boundary with Decimal precision 80.
- [ ] Write `test_policy_has_separate_error_categories`: assert tick=1/10**15, event tolerance=0, horizon=40/10**6, solver and measurement settings stored separately, and references cannot import amsforge.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/benchmarks/test_cp_pll_policy.py -q`; require new cases to fail before helpers exist.
- [ ] Author initial frozen block policy: reltol=1e-6, abstol=1e-12 A, vntol=1e-9 V, trapezoidal integration; CP/LPF block maximum step=1 ns. Block voltage budget=1e-6 V+1e-4 relative, current=1e-10 A+1e-3 relative, excluding two maximum steps only around driven corners. This reuses independently accepted LPF integration budgets; changing them requires written rationale and review.
- [ ] Independently derive nodal equations including upstream signs and rout=100e6 ohm. Verify positive UP produces increasing control and DN decreasing control with the paired upstream CP/LPF signs. If this fails, stop for a reviewed explicit sign adaptation; do not modify golden LPF equations.
- [ ] Fetch originals at the fixed revision, record SHA-256/license evidence and adaptation inventory. Freeze policy before product physical-block results; run the focused tests and commit `test: freeze CP-PLL block policy and upstream provenance`.

## Task 2: Project Inputs and Source-Mapped Instance Parsing

**Files:** Create project.py, frontend/project_parser.py, `tests/frontend/test_project_parser.py`, `tests/frontend/test_project_inputs.py`; modify frontend/syntax.py, grammar.lark, parser.py and docs/VERILOG_AMS_SUBSET.md.

**Interfaces:** Frozen `ProjectInput(top: str, sources: tuple[CapturedSource,...], manifest_path: Path, manifest_sha256: str)`; `CapturedSource(path: Path, content: bytes, sha256: str)`. `load_project(path: Path) -> ProjectInput`. `parse_compilation_unit(text: str, path: str) -> CompilationUnitResult` with modules/diagnostics. Add frozen SyntaxInstance and named span-carrying override/connection records to syntax.py; SyntaxModule gains instances defaulting to (). Existing parse_text still requires exactly one module.

- [ ] Add `test_multiple_modules_and_named_instance_spans`: two modules parse with instance/override/connection spans referring to original bytes, including headers, CRLF, and non-ASCII comments.
- [ ] Add `test_strict_project_manifest` for duplicate JSON keys, unknown fields, path escape/symlink escape, unreadable files, duplicate resolved inputs, missing top, and captured-source immutability after the file changes.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/frontend/test_project_parser.py tests/frontend/test_project_inputs.py -q`; expect new tests to fail.
- [ ] Implement project loading and compilation-unit start rule. Reuse preparation/transformer; retain strict single-module entrypoints. Diagnose unsupported positional/array/generate constructs explicitly.
- [ ] Run the focused tests plus `tests/frontend/test_parser.py tests/frontend/test_prepare.py`; document the source/project contract and commit `feat: parse explicit source projects and scalar instances`.

## Task 3: Deterministic Hierarchy and Parameter Elaboration

**Files:** Create elaboration.py and `tests/frontend/test_elaboration.py`; modify frontend/semantic.py, symbols.py and docs/ARCHITECTURE.md.

**Interfaces:** `elaborate_project(project: ProjectInput) -> ElaboratedDesign` with flattened SyntaxModule, immutable origins, captured sources, and diagnostics. Parameter specialization precedes derivative and event eligibility. Expose `InstanceOrigin` with fields from the locked contract. Build connectivity via typed equivalence classes and canonical declaration indices.

- [ ] Add `test_two_instances_have_distinct_state_and_overrides`: specialize one child twice with gains 2 and 3; assert distinct state IDs, evaluated gains, correct original/override spans, and byte-stable ordering. Include legal underscore names that would collide under concatenation.
- [ ] Add `test_event_input_alias_has_one_owner`: child input observes its driver without a second state slot; two output drivers on one signal fail. Reject unresolved/missing/duplicate connections, type mismatch, recursion, duplicate modules/overrides, cycles, undefined parameters, and electrical input contributions even after aliasing.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/frontend/test_elaboration.py -q`; require failures before elaboration exists.
- [ ] Implement graph-based elaboration with canonical traversal in source/instance order and immutable typed AST rewriting. Qualify all references and specialize constants without source-string substitution. Reject unreachable unknown module declarations only when invalid source syntax/semantics, not by silently skipping selected instances.
- [ ] Run focused tests and existing symbol/semantic tests; document hierarchy boundaries and commit `feat: elaborate source-mapped scalar module hierarchies`.

## Task 4: Schema 1.10 and Validated Mixed Derivative Projections

**Files:** Create ir/extended.py, extended_validate.py, extended_codec.py, `tests/ir/test_extended_ir.py`, `test_project_ir.py`; modify ir/model.py, build_event.py, build_mixed.py, codec.py, validate.py, mixed_validate.py, partition.py and docs/AMS_IR_SPEC.md.

**Interfaces:** `build_project_ir(design: ElaboratedDesign, config: BridgeConfiguration | None) -> IRModule` in a new `src/amsforge/ir/build_project.py`. Shared validators handle qualified symbols and origins. Existing partition_mixed_ir returns schema 1.10 event projection when extended features occur and schema 1.9 analog projection when restricted ddt occurs; origin metadata stays in the parent IR and manifest projection map.

- [ ] Add `test_extended_ir_round_trip_and_projections`: canonical read/write is identical, origin IDs resolve, input directions survive, pure event projection contains no analog nodes, and analog projection preserves LPF derivative signs.
- [ ] Add `test_old_schema_rejects_extended_payloads`: mutate to each old version, forge origins/alias owners/unknown fields and derivative contexts, and require source-located validation failure. Retain all old canonical codec fixtures unchanged.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/ir/test_extended_ir.py tests/ir/test_project_ir.py -q`; confirm new-feature failures.
- [ ] Implement exact locked payloads with immutable dataclasses and delegation from legacy readers/writers. Validate references and ownership after elaboration and again on deserialization. Reuse analog_derivatives without extending its allowed operand/scaling/context grammar.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/ir -q`; document schema evolution and commit `feat: validate extended project IR and mixed derivatives`.

## Task 5: Typed Division, Ceiling, and Computed Delays

**Files:** Create runtime/event_timing.py, `tests/runtime/test_computed_delays.py`; modify frontend semantic/event builder, event_values.py, event_session.py, extended validators and docs/VERILOG_AMS_SUBSET.md.

**Interfaces:** `evaluate_delay(expr: IRExpr, state: dict[str,int|float|None], declarations: dict[str,IRDeclaration]) -> int` in event_timing.py; add source `$ceil(expr)` mapped to IR ceil. Integer division truncates toward zero with exact integer arithmetic; ceil returns checked signed-32-bit integer. Computed delays require nonnegative integer values; literal-delay arbitrary nonnegative integer compatibility is preserved.

- [ ] Add `test_division_types_and_checked_ceil`: integer -7/2=-3, mixed 7/2.0=3.5, ceil(3.1)=4; zero division, infinity, uninitialized reads, overflow and real-valued delay fail at expression spans.
- [ ] Add `test_computed_delay_is_captured_at_control`: wait N=3 ticks, mutate N elsewhere legally, and assert the continuation remains at 3; zero goes to next delta. VCO nominal half-period must evaluate to 50000 ticks.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/runtime/test_computed_delays.py -q`; confirm missing semantics failures.
- [ ] Implement checked arithmetic and capture delay once. For dynamic plain always loops, require every actually completed iteration to advance physical time positively and retain dispatch limits; do not weaken old static-delay-path checks in legacy schemas.
- [ ] Run focused tests plus existing event_values/integer_delay/physical_scheduler tests; document schema-specific progress checks and commit `feat: execute checked computed event delays`.

## Task 6: Captured Delayed Updates and Explicit Trigger Lists

**Files:** Create `tests/runtime/test_extended_triggers.py`, `test_delayed_updates.py`; modify grammar/parser, build_event.py, runtime/event_session.py, event_timing.py, validators and COSIM_PROTOCOL.md.

**Interfaces:** Parse `target <= #(ticks_expr) value;` into existing SyntaxAssignment.delay and lower IRDelayedUpdate. Source `always @(a or b or reset)` maps change terms; mixed posedge/negedge lists require scalar binary integer operands. Use one process owner per mutable state; constant declaration initialization is not an additional writer.

- [ ] Add `test_delayed_update_captures_without_suspending_process`: schedule values 1 at t+3 and 0 at t+4; mutate RHS and process new input meanwhile; assert original captured values and times, transport behavior, and insertion order for multiple commits to one target.
- [ ] Add `test_trigger_lists_and_same_time_order`: distinct terms activate once while queued, changes while executing cause a following active delta activation, and NBA-triggered work runs after NBA in the next delta. Self change triggers are allowed only in 1.10 and remain bounded by existing limits.
- [ ] Add `test_constant_variable_initialization_and_single_writer`: initialize before first input; reject mutable initializer references, two process writers, and initialization of any bridge-owned target. Add no-progress and zero-delay-loop failure tests.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/runtime/test_extended_triggers.py tests/runtime/test_delayed_updates.py -q`; require new tests to fail.
- [ ] Implement dispatch queues and captured updates in event_timing.py with deterministic keys: physical time, phase/delta, insertion sequence. Preserve input-active processing before timed NBA reset and delayed-output commits. Retain legacy coalescing/ignored-while-running rules outside 1.10.
- [ ] Run focused tests plus existing nonblocking/edge/session suites; document new trigger semantics and commit `feat: schedule captured updates and extended event triggers`.

## Task 7: Sampled-Real Bridge and Coordinator Contract

**Files:** Create runtime/sampled_voltage.py, `tests/bridges/test_sampled_real.py`, `tests/runtime/test_sampled_voltage.py`; modify bridges/model.py/config.py, cosim_contracts.py, cosim.py, event_session.py, mixed validators and MIXED_SIGNAL_CONFIGURATION.md.

**Interfaces:** Frozen `SampledRealBinding(id: str,target: str,channel: str,span: SourceSpan | None=None)`; `SampledRealValue(bridge_id: str,value: float)`. Capability protocol `configure_samples(bindings: tuple[SampledRealBinding,...]) -> None` and `sample_at(time: Fraction) -> tuple[SampledRealValue,...]`. CosimCoordinator adds keyword `sampled_real=()`; empty bindings require no new adapter methods. External event initialization accepts typed real samples only through explicit bridge ownership.

- [ ] Add `test_sample_before_des_and_hold_across_reevaluation`: scripted adapter arrives at t=2 with 0.8 V and reevaluates at t=2 with 1.1 V; VCO reads 0.8 throughout all deltas, then reads 1.1 only on the next physical arrival. Sampling commits must not schedule change/edge subscribers.
- [ ] Add `test_real_sample_capability_and_ownership_errors`: missing capability, omitted/duplicate/unknown samples, integer/bool/nonfinite payload, source writers/initializer, and duplicate cross-kind targets all fail. Empty sampled bindings retain old adapter compatibility.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/bridges/test_sampled_real.py tests/runtime/test_sampled_voltage.py -q`; confirm missing-contract failures.
- [ ] Implement strict config 1.1, combined ID/owner validation, coherent initialization sample and sample refresh once per strictly advanced physical time before any DES work. Log sampled commits distinctly; do not treat them as A2D crossings or settlement notifications.
- [ ] Run focused tests plus existing bridge/coordinator/synchronization suites; document the protocol and commit `feat: add held real-voltage observations to co-simulation`.

## Task 8: ngspice Sampling and Mixed Physical Block Execution

**Files:** Modify backends/ngspice/cosim_config.py, cosim_adapter.py, mixed_compile.py, mixed_simulate.py; create `tests/backend/test_sampled_voltage_adapter.py`, `tests/integration/test_container_sampled_voltage.py`.

**Interfaces:** NgspiceAnalogAdapter implements Task 7 capability signatures. Configure channels before initialize; validate deck nodes and retained vectors. sample_at returns values from the accepted sample at the normalized arrival, never from callbacks beyond that arrival. Expose separately retained selected vectors for benchmark measurements.

- [ ] Add `test_early_arrival_samples_earliest_voltage`: feed vectors at t=1/2/3, return a crossing at t=2 and assert sample_at(2) uses t=2 even if later callbacks exist; wrong-time/missing vectors/nonfinite data fail.
- [ ] Add pinned physical ramp-sampling case with a capacitor-state node; assert sample time/voltage and unchanged snapshot after ideal drive update. Reject UIC/direct-feedthrough as before. Fake-library tests are necessary but do not count as physical acceptance.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_sampled_voltage_adapter.py -q`; expect new capability failures.
- [ ] Implement vector snapshot selection inside the adapter and mixed derivative lowering via Task 4 projections. Keep ABI/tool endpoint normalization backend-specific.
- [ ] Run focused adapter/shared-library regression and the physical sampled-voltage test with `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1`; require both launchers. Commit `feat: sample retained ngspice voltage at event arrivals`.

## Task 9: Project CLI, Publication, and Bounded Trace Storage

**Files:** Create project_commands.py, runtime/trace_sink.py, `tests/integration/test_project_cli.py`, `tests/runtime/test_trace_sink.py`; modify cli.py, mixed_commands.py, runtime/mixed_publish.py, backends/ngspice/mixed_simulate.py, cosim_adapter.py and README.md.

**Interfaces:** `analyze_project(input: ProjectInput) -> ElaboratedDesign`; `compile_project(input: ProjectInput, config: BridgeConfiguration | None) -> IRModule`. CLI services call these signatures and existing lowering. `TraceSink.append(record: dict) -> None`, `finish() -> Path`, `abort() -> None` owns a private staged NDJSON file; existing in-memory sinks remain default for Python API compatibility. Production project runs stream event/assignment/sync/sample traces and selected analog observations.

- [ ] Add `test_project_cli_exclusivity_and_atomic_failures`: both/neither input, unknown field/schema, malformed source, tool/sample failure, existing destination and concurrent destination creation produce no partial publication; captured-source hashes remain original after file mutation.
- [ ] Add `test_project_compile_has_inspectable_artifacts`: qualified origins, normalized config, model.va/model.cir and derivative/name mapping are deterministic; compile never claims simulation success.
- [ ] Add `test_trace_sink_order_cleanup_and_bounded_buffer`: append 100000 synthetic events with a buffer bound of 1024 records; exact order/bytes survive, failure removes staged files. Adapter drains consumed callback samples and streams history rather than retaining duplicate unbounded lists in project runs.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/integration/test_project_cli.py tests/runtime/test_trace_sink.py -q`; confirm new behavior failures.
- [ ] Implement thin CLI routing and atomic publication. Manifest records per-file paths/hashes, project/configuration/deck hashes, origin map, numerical policy hash, tool/library/image identity. Copy only needed observation vectors at accepted solver samples.
- [ ] Run focused tests and existing frontend/backend/mixed CLI suites; document project commands/artifacts and commit `feat: execute source projects with streamed atomic artifacts`.

## Task 10: Adapted Blocks and Independent Component Acceptance

**Files:** Create adapted/pfd.vams, cp.vams, lpf.vams, vco.vams, divider.vams, block project/configuration/deck fixtures, `reference/pfd.py`, `reference/divider.py`, `reference/vco.py`, `tests/benchmarks/test_cp_pll_blocks.py`, `tests/integration/test_container_cp_pll_blocks.py`; update closed_loop_provenance.json and benchmark README.

**Interfaces:** Independent `pfd_reference(edges: tuple[tuple[int,str],...]) -> tuple[tuple[int,str,int],...]`, `divider_reference(rising_ticks: tuple[int,...], n: int) -> tuple[tuple[int,int],...]`, and `vco_reference(samples: tuple[tuple[int,float],...], until_tick: int) -> tuple[int,...]`. No production imports.

- [ ] Add table tests for isolated ref/fb edges, coincident edges, input during reset delay and input exactly at reset. Assertions include output changes at input+80000 ticks and reset-clear+80000 ticks, a reset at both-flags+300000 ticks, and input-active-before-reset ordering.
- [ ] Add divider tests: N=200 toggles after input rise 100 plus 50000 ticks; next toggle after rise 200 plus 50000 ticks. Reject odd/zero N. Add fixed VCO control at 0/0.9/1.8 V and a changing sample while an edge is pending; assert held-period behavior.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/benchmarks/test_cp_pll_blocks.py -q`; confirm missing fixtures/reference failures before model creation.
- [ ] Author PFD as one change-sensitive controller of ref/fb/reset flag. It tracks previous input levels, captures rising edges before processing reset flag, schedules reset flag through a delayed update only when no reset is pending, and schedules output updates from raw-state changes. Constant declaration initializers establish baselines; the controller never blocks awaiting reset. Author divider with one edge process and captured delayed output; VCO with one plain computed-delay loop and control clamp.
- [ ] Author analog CP conditional current contributions with upstream threshold/current/rout and explicit ideal drives; no analog procedural assignment is needed. Preserve LPF equations unless Task 1 sign evidence requires approved additional adaptation. Update all hashes/change inventories.
- [ ] Execute both pinned launchers against independent block expectations under the frozen policy; compare CP four UP/DN combinations, LPF prescribed-voltage and injected-current responses, and sample-controlled VCO. Run old accepted LPF tests unchanged and commit `test: validate explicitly adapted noise-free CP-PLL blocks`.

## Task 11: Independent Loop Reference and Frozen Lock Policy

**Files:** Create reference/loop.py, reference/generate.py, reference/golden/nominal.json, reference/provenance.json, closed_loop_measure.py, `tests/benchmarks/test_cp_pll_reference.py`, `test_cp_pll_measurements.py`; finalize closed_loop_policy.json.

**Interfaces:** `simulate_reference(*, horizon_seconds: Fraction, step_seconds: Fraction, continuous_vco: bool) -> ReferenceRun` where ReferenceRun contains edge records and sampled control/auxiliary voltages. `measure_closed_loop(edges_path: Path, voltages_path: Path, policy: dict) -> dict` returns lock/acquisition/frequency/phase/control/UP-DN measurements with units and reference provenance.

- [ ] Add `test_reference_uses_independent_equations_and_converges`: independently integrate signed nodal equations and documented event rules; compare successive step refinements, fixed-control analytic frequency and current-driven capacitor behavior. Assert no production imports or DUT traces influence expected data.
- [ ] Add `test_measurements_reject_unlocked_and_corrupt_runs`: missing edges, constant clock, wrong divider, reversed pump, NaN/truncated data and a run shorter than 40 us fail; a synthetic exact 50 MHz divided clock with phase offset 100 ps passes the lock calculation.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/benchmarks/test_cp_pll_reference.py tests/benchmarks/test_cp_pll_measurements.py -q`; require failures before implementation.
- [ ] Implement independent Decimal event timing and a classical RK4 integrator for the independently derived two-state nodal equations. Stop integration exactly at scheduled events and control sample times. For continuous VCO comparison add a phase state and locate half-cycle crossings by bisection to <=0.5 fs; restart integration at every pump-current discontinuity. Generate sampled and continuous-phase references at 20/10/5 ps maximum integration step, stopping at every exact event boundary. Require reference convergence: control change <=10 uV, divided-edge change <=2 ps, acquisition change <=20 ns. If not converged, refine the reference; do not observe product loop results to choose budgets.
- [ ] Freeze engineering lock targets: every complete final 1 us window has absolute mean frequency error <=100 ppm and peak wrapped phase error <=1 ns. Candidate correlation budgets are control=1 mV+1e-3 relative, mean frequency=20 ppm, corresponding divided edges=50 ps, UP/DN accumulated activity=1 ns per 1 us window, acquisition=500 ns. Require each budget to exceed converged reference uncertainty by at least 10 times and document measured uncertainty. If reference is unlocked or these targets/budgets lack evidence, stop for reviewed design/policy revision before building the product loop; no automatic widening.
- [ ] Version the nominal reference data, generator/source hashes, settings and independent reference provenance. Characterize sampled-versus-continuous VCO discrepancy separately; pass of sampled reference alone is not equivalence to upstream VCO. Run focused tests, commit `test: freeze independent CP-PLL loop reference and lock policy`, and only then start Task 12.

## Task 12: Hierarchical Closed Loop and Required Physical Acceptance

**Files:** Create adapted/pll_top.vams, reference_clock.vams, pll.project.json, pll.bridges.json, pll.cir, `tests/integration/test_container_cp_pll_closed_loop.py`, `docs/acceptance/cp-pll-closed-loop.md`; update benchmark README/provenance and container documentation.

**Interfaces:** Use production project CLI from Task 9 and independent measurements from Task 11. New run artifacts include sampled-voltage NDJSON and selected solver-voltage observations. Reports include source/adaptation/policy/reference hashes and every required tool/container identity.

- [ ] Add `test_nominal_closed_loop_requires_lock_and_reference_agreement`: a 40 us run must show restoring polarity and pass all frozen targets/budgets; assert VCO connects to cp_out and N=200. Copy the exact production command into the benchmark README.
- [ ] Add `test_required_launchers_cannot_skip`: AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 fails for either missing CLI/engine; timeouts, solver errors and measurement failure cannot be recorded as completed acceptance.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_cp_pll_closed_loop.py -q`; confirm missing project failure before composition.
- [ ] Compose the verified child modules with named connections and explicit UP/DN voltage-source bridges; sampled-real target is the VCO instance's private real `control_sample` variable, with no source initializer or writer; it is not an implicit real event port. The VCO exposes only its binary clock output. Reference clock uses half-period=10000000 ticks. Set .tran to cover 40 us, max_step=10 ps (2 ps rerun for convergence), no UIC and the frozen solver options. Initial wall timeout=1800 s/run; event-dispatch ceiling=10000/boundary. Record actual resource use and stop on exceeded limits rather than reducing the horizon. Assert parent Python peak RSS <=512 MiB for the full nominal run; report container memory separately.
- [ ] From a clean committed execution checkout, run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_cp_pll_blocks.py tests/integration/test_container_cp_pll_closed_loop.py -q`. Require two complete nominal runs per launcher and a 2 ps convergence run per launcher. Canonical compilation bytes match across runs/launchers; every run passes measured budgets. Trace identity is assessed within each launcher, with cross-launcher equivalence judged by frozen numerical policy.
- [ ] Commit composition/tests, then record tested revision and measured evidence in a documentation-only commit. Include adaptation discrepancy, runtime/resource use, known unsupported original constructs and explicit non-M4 status.

## Task 13: Regression, Review, and Public Contract Alignment

**Files:** Update README.md, docs/PRD.md, ROADMAP.md, ARCHITECTURE.md, DECISIONS.md, VERILOG_AMS_SUBSET.md, AMS_IR_SPEC.md, COSIM_PROTOCOL.md, MIXED_SIGNAL_CONFIGURATION.md, CONTAINER_RUNTIME.md and relevant tests/docs.

- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q` from the clean implementation checkout. Resolve failures; distinguish optional host-library skips from required physical acceptance. Run `git diff --check` and inspect tracked files for accidental generated artifacts.
- [ ] Use requesting-code-review for the complete implementation. Fix blocking findings with focused red/green regression tests; repeat affected physical/full checks only when changes justify them.
- [ ] Record accepted semantic decisions for hierarchy, snapshots, computed delays, trigger lists, sampled VCO adaptation, and mixed derivatives. Document exact schema/config/CLI contracts and limitations; mark only this compatibility checkpoint accepted.
- [ ] Ensure new compiler features have construct-level tests, new boundaries have synchronization tests, independent references and tolerances are unchanged by product failures, and all required source locations/provenance survive.
- [ ] Commit `docs: record adapted CP-PLL closed-loop acceptance`; hand off through finishing-a-development-branch without inferring merge/push permission for this new feature. Suggested next task remains M4 CDR and final verify/report workflow, or separately designed noise compatibility at user direction.

## Plan Self-Review and Handoff

Coverage: Tasks 1/10 preserve upstream identity and explicit adaptations; Tasks
2-4 implement deterministic hierarchy/schema/projections; Tasks 5-6 implement
captured timing and state ownership; Tasks 7-8 define and physically verify
sampling; Task 9 supplies CLI/provenance/streaming/publication; Task 11 freezes
independent references and metrics before DUT loop work; Tasks 12-13 execute
required clean physical runs and final regression/review/documentation.

All five Review Focus items have tests in their owning tasks. Snapshot methods,
node payloads, origin names and CLI/project fields are shared exactly across
tasks. Two ordered evidence gates remain mandatory: block policy before product
physical models and converged loop reference before product loop composition.
They are executable deliverables, not unspecified acceptance thresholds.

This is an integrated compiler/runtime feature; each task is reviewable, and
its interfaces feed the next checkpoint. Recommended execution is Native to
keep this dependent pipeline in one session, followed by whole-branch review.
Preserve the user's previously selected Native method unless they change it.
The human must review this written plan before execution.
