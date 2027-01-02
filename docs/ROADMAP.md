# AMSForge Roadmap

The product milestones are cumulative. The final MVP is accepted at `v0.4`;
`M4.1` prepares the repository for public release before the post-MVP `v0.5`
release. v0.5 development may proceed in parallel with M4.1; M4.1 publication
and release gates remain required before the v0.5 release. A construct is
supported only after its syntax,
semantics, AMS-IR representation, lowering or runtime behavior,
construct-level tests, and documentation are all present. Unsupported or
ambiguous behavior must fail with a structured, source-located diagnostic.

Current execution policy follows ADR-036 (2026-10-26): Rust is the event-only
default, and the standalone Rust/ngspice worker is the supported project-mixed
default. Python and hybrid execution backends are frozen references. New
execution features and performance work target Rust; the Python compiler, CLI,
saved-artifact readers and independent verification remain actively supported.
See [reference backend archive](REFERENCE_BACKEND_ARCHIVE.md) for preserved
source, explicit reference selectors and adoption evidence. The M4.1
publication gates closed with release 1.0.0; v0.8 integration remains planned.

## Phase 0 — Repository and Specifications

Deliverables:

- repository structure and contribution conventions;
- supported-subset, AMS-IR, co-simulation, and CDR specifications;
- product requirements and accepted architecture decisions; and
- CI and test conventions.

Tests:

- documentation consistency checks; and
- specification review against the source-of-truth order in `AGENTS.md`.

Exit criteria:

- implementation can proceed without inventing compiler, runtime, or
  synchronization semantics; and
- unresolved choices are recorded explicitly rather than implemented by
  assumption.

## v0.1 — Analog-First Compiler Baseline

Internal implementation checkpoints:

- **M1.1 — Verilog-AMS Frontend Baseline** — implemented: installable
  Python package, source-located parser and semantic analysis, deterministic
  `amsforge analyze` text/JSON reports, explicit support classification, and
  container CLI integration. This checkpoint does not provide AMS-IR
  generation, lowering, or execution support.
- **M1.2 — SemanticAST to versioned AMS-IR** — implemented: deterministic,
  validated, source-mapped pure-analog AMS-IR with event-process rejection.
  M1.3 source compilation emits schema 1.1; legacy schema 1.0 remains
  readable without inferred port directions.
- **M1.3 — Pure-analog ngspice backend lowering** — implemented: lower
  supported analog IR forms to deterministic `model.va` and `model.cir`
  artifacts. New source compilation emits AMS-IR 1.1 port directions while
  retaining IR 1.0 reading; portful 1.0 modules are rejected by the backend
  because their direction is unknowable. Artifact publication is all-or-
  nothing. OpenVAF compilation, ngspice loading and simulation, and clean
  container reruns remain outside M1.3.
- **M1.4 — v0.1 OpenVAF/ngspice integration acceptance** — implemented:
  `amsforge simulate` executes a complete user-supplied testbench, records
  generated model artifacts and run provenance, and publishes results
  atomically. Gain, current-contribution, and transient voltage-follower
  fixtures passed twice in both pinned `amsforge-dev` and `amsforge-ci`
  profiles using Docker and Podman. OpenVAF 23.5.0 `transition()` remains
  unsupported and is not approximated.

Deliverables:

- CLI foundations for analysis and compilation;
- parser, semantic analysis, supported-subset checks, and source-located
  diagnostics;
- deterministic, schema-versioned, source-mapped, backend-neutral AMS-IR;
- pure-analog lowering through the initial ngspice/Verilog-A/VAF backend;
- construct-level tests for every supported analog construct; and
- pinned `amsforge-dev` and headless `amsforge-ci` container profiles with
  explicit workspace, artifact, and environment-manifest contracts.

Tests:

- parser, semantic, diagnostic, source-mapping, AMS-IR, and analog-lowering
  tests;
- deterministic rerun tests for AMS-IR and generated backend artifacts; and
- container contract and headless environment-inspection tests.

Exit criteria:

- supported pure-analog examples analyze and compile deterministically;
- unsupported constructs fail with actionable source-located diagnostics;
- all source-derived executable IR nodes retain source mappings; and
- the baseline flow runs headlessly in a recorded, pinned container
  environment.

## v0.2 — Deterministic Event Runtime

Internal implementation checkpoint:

- **M2.1 — Deterministic event queue and same-time ordering** — implemented:
  a backend-neutral scheduler API using exact integer ticks and stable
  `(tick, delta, phase, insertion_sequence)` ordering, an inspectable
  dispatch trace, explicit invalid-input diagnostics, and a bounded
  same-time dispatch guard. Source event processes and assignment execution
  remain deferred to later v0.2 checkpoints.
- **M2.2 — Time-zero event execution** — implemented: portless event-only
  modules with scalar integer/real variables, numeric parameters, and
  independent `initial` processes with blocking assignments compile to
  schema 1.2 AMS-IR and execute at tick zero. The CLI atomically publishes
  final state, deterministic event and assignment traces, and provenance.
  Acceptance fixtures cover two independent parameterized processes,
  byte-identical reruns, and a source-located process-order conflict.
  Delay controls, `always`, edge controls, nonblocking assignments,
  conditionals/case, and mixed-domain execution remain deferred at M2.2.
- **M2.3 — Integer delay event execution** — implemented: bare nonnegative
  decimal `#delay` controls in eligible `initial` processes compile to
  schema 1.3 and resume deterministically across ticks and deltas.
  Delayed blocks and nested delays execute in source order. `always`,
  edge controls, nonblocking assignments, event conditionals/case, and
  mixed-domain execution remained deferred at M2.3.
- **M2.4 — Nonblocking assignment execution** — implemented: eligible
  event-only `initial` processes capture NBA right-hand values during active
  execution and commit them in the same tick and delta's
  `nonblocking-update` phase. Mixed blocking/NBA/delay bodies compile to
  schema 1.4 and produce deterministic traces. Delay-only and no-delay
  source retain schemas 1.3 and 1.2. Indexed targets, recurring `always`,
  edge controls, event conditionals/case, and mixed-domain execution remain
  deferred at M2.4.
- **M2.5 — Event conditional execution** — implemented: nested `if`/`else`
  and integer `case` branches execute in eligible event-only `initial`
  processes. Conditions provide numeric truthiness, exact comparisons, and
  short-circuit boolean operators. Case labels are integer constant
  expressions; duplicates and duplicate defaults fail before dispatch.
  Nested delays and NBA updates resume through deterministic continuation
  frames. Conditional source emits schema 1.5; sources without conditionals
  retain the lowest compatible prior schema. The five-artifact atomic
  publication contract is unchanged. At the M2.5 checkpoint, recurring
  `always`, edge controls, indexed targets, analog content, and mixed-domain
  execution remained future work in v0.2/v0.3.
- **M2.6 — Recurring delayed `always` execution** — implemented: eligible
  plain `always` processes restart immediately after each complete body, with
  every possible iteration path required to include a positive delay. Source
  containing `always` emits AMS-IR 1.6 while earlier compatible schemas and
  their exact fields remain readable and writable. Event-only simulation
  requires an inclusive `--until-tick` boundary for recurring processes,
  drains all work at the boundary tick, records the boundary in the manifest,
  and atomically publishes the existing five artifacts. Construct, IR,
  continuation, boundary, CLI, deterministic rerun, and publication tests
  cover the contract. Edge/event sensitivity, indexed targets, analog
  content, and mixed-domain execution remain future v0.2/v0.3 work.
- **M2.7 — Edge-triggered event processes** — implemented: eligible
  `always @(posedge integer_name)` and `always @(negedge integer_name)`
  processes execute from committed binary transitions. Initial `0`/`1`
  writes establish a baseline; subsequent transitions queue matching
  subscribers deterministically, with NBA-triggered work promoted to the
  next delta. Edge processes may wait without a positive delay; plain
  `always` retains M2.6's positive-delay proof. Schema 1.7 carries strict,
  source-mapped triggers while schemas 1.0–1.6 retain their contracts.
  Finite-boundary simulation publishes the existing five artifacts
  atomically. Four-state values, multiple sensitivity terms, signal-change
  controls, indexed state, ports, analog content, and mixed-domain execution
  remain unsupported.

Deliverables:

- deterministic event queue with simulation-time, delta, priority, and stable
  sequence ordering;
- approved `initial`, `always`, delay, and edge-trigger behavior;
- specified blocking and nonblocking assignment scheduling; and
- deterministic event traces.

Tests:

- construct-level event tests;
- same-time and nonblocking scheduling tests; and
- repeated-run event-trace regression tests.

Exit criteria:

- event-only reference models execute deterministically on repeated runs;
- traces expose enough ordering information to diagnose same-time behavior;
  and
- unsupported event semantics fail explicitly.

## v0.3 — Mixed-Signal Co-Simulation

Internal implementation checkpoint:

- **M3.1 — Co-simulation runtime foundation** — implemented and accepted:
  resumable schema 1.7 DES sessions, exact rational physical time, explicit
  A2D/D2A programmatic bindings, deterministic test analog adapter contract,
  earliest-boundary synchronization, same-time iteration and dispatch
  limits. The focused runtime suite passed twice inside the pinned headless
  image through both Docker and Podman.
- **M3.2 — ngspice shared-library adapter** — implemented and accepted:
  backend-specific stop/resume adapter, sampled A2D Schmitt crossings,
  explicit external-source D2A updates, and closed-loop capacitor-state RC
  feedback. Docker and Podman each passed two runs with byte-identical bridge,
  event, assignment, and state artifacts. The pinned library ABI and SHA-256
  are reported by `amsforge env`.

M3.2 was a programmatic adapter checkpoint. M3.3 connects source/configuration,
mixed-domain AMS-IR and CLI. Full CDR and waveform correlation remain v0.4
under ADR-012; M3.3 physical acceptance is recorded in `acceptance/m3-3.md`.

Deliverables:

- explicit, configurable A2D and D2A bridges;
- analog crossing handling and earliest-boundary synchronization;
- deterministic same-time cross-domain iteration; and
- bounded zero-time loop detection with actionable diagnostics.

Tests:

- event-before-crossing, crossing-before-event, and simultaneous-boundary
  synchronization tests;
- repeated same-time update and A2D-to-DES-to-D2A feedback tests; and
- zero-time oscillation failure tests.

Exit criteria:

- small mixed-domain examples run end to end without causality violations;
- repeated runs produce equivalent bridge events and event traces; and
- non-convergent zero-time behavior terminates with a bounded diagnostic.

## v0.4 — Behavioral CDR and Final MVP Acceptance

**Status:** Implemented and accepted for the documented supported subset and
noise-free 4096 UI CDR. The [final MVP record](acceptance/v04-mvp.md) maps all
ten PRD Section 8 criteria to cumulative tests, repeated physical qualification
and installed offline Docker/Podman development/CI workflows.

Deliverables:

- complete behavioral Alexander/bang-bang CDR benchmark;
- versioned stimulus and independently maintained golden data;
- acquisition, frequency, phase-error, control-voltage, UP/DN activity, and
  recovered-data measurements; and
- machine-readable and human-readable correlation reports with complete
  provenance.

Tests:

- construct, synchronization, integration, and end-to-end regression suites;
- deterministic clean reruns in the pinned headless environment; and
- correlation checks using separately documented solver, event-time, and
  waveform-comparison tolerance policies.

Exit criteria:

- the complete analyze, compile, simulate, and verify workflow executes
  through the open-source path;
- every required CDR metric satisfies its documented tolerance;
- reports retain source, data, configuration, toolchain, image tag, image
  digest, and project revision metadata; and
- every final MVP criterion in `docs/PRD.md` passes.

## M4.1 — Public Release Readiness (post-MVP)

M4.1 begins after v0.4 MVP acceptance and gates public release before the v0.5
release. v0.5 development may proceed in parallel with M4.1; M4.1 publication
and release gates remain required. M4.1 is a repository publication gate, not
a change to compiler semantics or the v0.4 acceptance criteria. Selection for
an external open-source program and adoption metrics are not M4.1 exit
criteria.

Deliverables:

- documented review of current files and Git history for credentials,
  confidential material, personal information, and publication rights, with
  any findings remediated before publication;
- review of third-party code, test data, tools, models, and container contents
  for attribution and applicable redistribution terms;
- current README, installation, supported-subset, container, contributor, and
  security reporting guidance that matches implemented behavior;
- a reproducible installation and full test workflow in a clean environment,
  with public CI configured to exercise it; and
- a release checklist, versioned release notes, and an initial release whose
  scope and limitations are stated accurately.

Tests:

- documentation consistency checks for the v0.4 → M4.1 → v0.5 sequence;
- clean-environment installation, package smoke tests, and the full applicable
  test suite; and
- pinned headless container checks plus a successful public CI run after the
  repository visibility change.

Exit criteria:

- the publication and third-party rights reviews are recorded, and their
  blocking findings are resolved;
- a new contributor can follow documented steps to install, run a supported
  example, and execute tests in a clean environment;
- public claims, release notes, and security reporting instructions are
  accurate and accessible; and
- the configured CI checks pass on the published revision, with no generated
  build artifacts accidentally included in the release.

## v0.5 — Agent Skill (post-MVP)

v0.5 development may proceed in parallel with M4.1; M4.1 publication and
release gates remain required before the v0.5 release.

Initial increment:

- consume `amsforge analyze --format json` output;
- explain the existing diagnostic and give a next step grounded in project
  documentation; and
- preserve diagnostic severity, code, source location, and supported-subset
  classification and must not change compiler semantics.

Deliverables:

- AMSForge skill for Codex CLI and compatible agents;
- deterministic analyze, compile, simulate, and verify orchestration;
- diagnostic explanation and regression-test scaffolding; and
- documentation-aware contribution guidance.

Tests:

- skill workflows invoke the supported deterministic CLI;
- unsupported-subset checks cannot be bypassed; and
- agent output does not become compiler or simulation semantics.

Exit criteria:

- an agent can assist supported workflows without silently translating
  unsupported behavior or weakening deterministic semantics.

## Post-v0.5 Delivery Sequence

Prioritize useful engineering workflows in this order: signal observation,
performance measurement and improvement, then ngspice/XSPICE integration
expansion. The releases below are planned delivery stages, not dates or
claims of currently implemented support.

| Release | Planned scope | Primary dependency |
| --- | --- | --- |
| v0.6 | Signal Probing & Waveform Tooling | Existing source maps, traces and observation adapters |
| v0.7 | Performance Engineering | Validated observations and reproducible workloads |
| v0.8 | ngspice/XSPICE Integration | Performance evidence and preserved M5.1 blockers |
| v0.9 | Validated Language & Interoperability Expansion | User-selected use cases and qualified execution capabilities |
| v1.0 | Stable Engineering Workflow | Accepted supported scope and compatibility evidence |

Milestones remain cumulative. Research may proceed independently, but adoption
requires the documented semantic, numerical and reproducibility gates. A Rust
or native-execution no-go does not block useful improvements in its parent
release; record the decision, measured results and limitations explicitly.
No speedup factor or full-language compliance is presumed.

The existing M5.1 investigation below remains a no-go for the tested direct
built-in candidates, with unmet prototype and measurement criteria. Accepted
restricted source cross execution under ADR-029 does not qualify those mappings:
its source event bodies still execute in the deterministic AMSForge runtime.
M4.1 publication gates, optional external CP-PLL inputs under ADR-027 and CDR
exclusion from CI under ADR-028 retain their existing scope. Future changes may
require targeted local physical qualification without adding CDR back to CI.

## M5.1 — Native ngspice Mixed-Signal Lowering Feasibility (post-v0.5)

**Status:** Investigation completed with a no-go decision for the initial
direct built-in candidates. The prototype and measurement exit criteria remain unmet.
The repository experiment characterizes the locked runtime and rejects all
unqualified native mappings explicitly. See
[mapping inventory](acceptance/m51-native-mapping.md) and
[feasibility evidence](acceptance/m51-native-feasibility.md).

**Goal:** Determine whether supported Verilog-AMS event and mixed-signal
constructs can be lowered deterministically to ngspice's built-in XSPICE
analog, hybrid, and digital code models, reducing the current external
co-simulation context-switching overhead.

**Reference:** `docs/ngspice-47-manual.pdf`, Chapters 8–10 (particularly
Sections 8.2–8.7 for analog, hybrid, digital, event-node, and automatic
bridge models; Chapter 9 for the existing OpenVAF/OSDI path; and Chapter
10 for digital device alternatives). The separate XSPICE programming
chapters are relevant only if built-in models prove insufficient.

Deliverables:

- inventory the currently supported mixed-signal IR constructs, bridge
  semantics, and external ngspice synchronization calls; map each candidate
  to a specific built-in model, or document why no equivalent exists;
- prototype a deterministic, opt-in ngspice-native lowering path for a
  narrow set of representable constructs, retaining the current external
  co-simulation backend as the reference and fallback;
- preserve source diagnostics, time and delta ordering, event scheduling,
  analog/digital crossing behavior, and source-to-IR provenance; explicitly
  reject unsupported or semantically non-equivalent mappings;
- compare against the existing backend on shared RC feedback and
  edge-triggered fixtures, including analog-to-digital and
  digital-to-analog crossings, feedback, and same-time events;
- measure wall time, CPU time, memory, simulator advances, and external
  synchronization/context-switch counts with repeatable workloads and
  recorded toolchain identity; distinguish one-time compilation cost from
  runtime cost; and
- record a go/no-go decision for production native lowering, including
  unsupported constructs, numerical differences, and the actual speedup.

Tests:

- construct-level lowering and explicit-rejection tests with stable output;
- cross-backend event trace and waveform comparisons under the existing
  synchronization and numerical acceptance contracts;
- repeat runs at increasing event densities to isolate per-event overhead;
  and
- pinned ngspice capability checks to verify the required XSPICE models
  are available in the chosen runtime.

Exit criteria:

- a documented mapping matrix identifies supported, conditional, and
  unsupported constructs, with evidence for each supported mapping;
- the opt-in prototype reproduces required reference behavior within
  existing tolerances, with no silently changed event ordering;
- reproducible measurements quantify any speedup and its limitations; and
- an explicit decision either promotes native lowering to a future
  implementation milestone or retains the current backend and records
  the blockers. No unmeasured speedup is presumed.

M5.1 follows the v0.5 implementation sequence and does not change M4.1
publication gates, completed v0.4 acceptance, or current default behavior.

## v0.6 — Signal Probing & Waveform Tooling

**Status:** M6.1 selection/identity, M6.2 recording/export and M6.3 offline
inspection are implemented and qualified for their documented supported subsets.
For M6.2 qualification, see
[its acceptance record](acceptance/m62-recording-export.md) for executed gates
and exclusions. M6.3 qualification is recorded in
[its acceptance record](acceptance/m63-offline-inspection.md).

Generalize user access to supported observations beyond bridge-specific and
CDR-specific workflows. Existing bounded trace streaming, selected callbacks,
sampled-real arrival snapshots and source mappings provide the foundation.

### Dependencies

- validated project identities, hierarchy aliases and original source spans;
- existing event traces and ngspice observation capabilities; and
- a separate probe design defining selection, recording and export contracts.

### Deliverables

- **M6.1 — Probe selection and identity:** explicit selection of supported
  electrical voltages, scalar event variables and bridge signals; an inspectable
  signal inventory; source/hierarchy mapping and adapter capability checks.
  Backend vector names remain in adapters. Invalid, ambiguous or unavailable
  probes fail clearly rather than relying on inferred endpoints.
  Implemented interfaces include the Python API, strict YAML/JSON configuration,
  project CLI, versioned saved plans, deterministic revalidation, and explicit
  approval of material whole-plan changes. See [PROBES.md](PROBES.md).
- **M6.2 — Recorded observations and export:** bounded streaming with signal
  type, initialization status, available exact timing and provenance. Export
  analog/scalar records to CSV and supported binary event signals directly to FST;
  reject unsupported encodings rather than silently coercing them.
- **M6.3 — Waveform and event inspection:** headless offline alignment of
  recorded observations, assignments and bridge events for debugging and
  comparison. An interactive GUI is a later option.

Distinguish accepted analog solver samples, requested sample times, committed
event changes and existing arrival snapshots. Preserve tick, delta, phase and
stable event ordering where available; native analog timestamps do not imply
source event phases. Keep uninitialized state explicit. Branch currents and
internal analog quantities are later capability-dependent extensions.

Passive probes do not write model state or generate source triggers. Requested
sampling can introduce solver stops; record its policy and qualify its effects.
Label interpolation explicitly, without redefining crossings or inventing
evidence for uncaptured events. Behavioral sampled-real bridges retain their
separate execution semantics.

### Tests

- selection, source/hierarchy mapping, capability and unsupported-type checks;
- initialization, simultaneous changes, deterministic CSV/FST export and
  legacy saved-run compatibility;
- bounded storage, atomic publication and failure cleanup; and
- probe-enabled versus probe-disabled event and waveform comparisons, including
  requested sampling that introduces solver stops.

### Exit criteria

- selected supported signals can be inspected and exported reproducibly with
  source identity, recording policy and provenance;
- event ordering and assignments are identical with and without probing;
- analog differences satisfy the applicable unchanged numerical policy;
- initialization and same-time event information remain inspectable even when
  an export format cannot represent every field; and
- unavailable observations fail explicitly and partial results are not
  published as successful runs.

## v0.7 — Performance Engineering

**Status:** M7.1 baseline/profiling is qualified for the balanced workload matrix.
The first bounded M7.2 trace/recording optimization unit was measured but missed
its frozen improvement targets, so its adoption remains incomplete. M7.2 requires
a separately designed qualifying candidate. M7.3 is complete: ADR-030 adopts the
optional event-only Rust engine after
revision `bdabc01` passed the frozen correctness, performance and memory gates
in Docker and Podman. Python remains the reference engine; ADR-033 sets Rust as
the event-only simulation default. ADR-035 introduced the standalone
Rust/ngspice worker, and ADR-036 adopts it as the supported project-mixed
default after installed physical checks and the completed Docker/Podman
development comparison. Python and hybrid execution backends are now frozen
references. This adoption does not change the historical official performance
verdict or complete M7.2.

**Backlog (owner decision, 2026-12-20):** the formal M7.2 qualification is deferred
until all other milestones are finished. It is the full 14-scenario Docker and Podman
matrix against the unchanged frozen targets (`event-probes-16` at most 0.90 and
`mixed-probes-16` at most 0.95 of the control). The recording re-read fast path
reached 0.835 and 0.740 in an indicative Nix run, which is not qualification; see the
addendum in the [M7.2 optimization record](acceptance/m72-trace-recording.md). Until the
formal run passes, M7.2 stays unaccepted.

See
[Performance Engineering](PERFORMANCE.md), the
[M7.1 acceptance record](acceptance/m71-performance-baseline.md), and the
[M7.2 optimization record](acceptance/m72-trace-recording.md).

### Dependencies

- validated observation and trace contracts from v0.6;
- repeatable event-only and small analog/event-feedback workloads; and
- frozen per-workload improvement targets and regression budgets established
  after baseline measurement and before evaluating optimizations.

### Deliverables

- **M7.1 — Baseline and profiling:** vary event density, simulation duration and
  probe count. Separate frontend/lowering, native compilation and setup costs
  from transient solving, DES dispatch, callbacks, synchronization processing
  and trace serialization/I/O. Record wall/CPU time, peak process-tree memory,
  output size, event throughput, callbacks and analog advances.
- **M7.2 — Measured improvements:** optimize identified hot paths, allocations,
  copies, callback processing and output work while preserving the existing
  semantic and numerical contracts. Existing streaming and callback caches are
  baseline features, not new unmeasured improvements.
- **M7.3 — Conditional Rust acceleration investigation (complete, ADR-030):** prototype a measured
  runtime hot path in DES execution, queue operations or trace processing.
  Compare complete workloads, including language-boundary costs, and record
  an adoption or no-go decision. Retain Python as the reference implementation
  and ngspice as the analog solver.

- **M7.4 — Rust event runtime compatibility expansion (complete, ADR-032):**
  the adopted optional core implements existing project event features under the
  [approved design](superpowers/specs/2026-10-17-m7-4-rust-event-parity-design.md).
  Following the original no-go, ADR-031 re-qualification passed all baseline,
  compatibility and shared-code regression gates in Docker and Podman; see the
  [acceptance record](acceptance/m74-rust-event-parity-adr031-20261019.md).
  ADR-033 made Rust the event-only default; at that checkpoint, mixed/analog
  defaults remained Python/ngspice. ADR-034 added explicitly selected
  Rust/ngspice execution for existing supported mixed projects, following
  [separate physical qualification](acceptance/rust-mixed-cosimulation-20261019.md).
  This correctness checkpoint makes no mixed performance claim.

- **Standalone Rust/ngspice worker and default adoption (ADR-035/036):**
  the standalone worker owns mixed execution without loading or spawning Python.
  The Python frontend, prepared-input builder, supervision/publication and
  independent verification remain shared. Installed source-cross, full CDR and
  optional external CP-PLL checks, followed by 1,920 audited development trials
  across Docker and Podman, support the owner-approved adoption. Supported
  project-mixed CLI/API calls now default to `rust-native`, including explicit
  `--event-engine rust`. Missing or unsupported native execution fails without
  fallback. Explicit Python and hybrid selectors remain frozen reference
  interfaces; new execution capabilities target Rust. See the
  [reference backend archive](REFERENCE_BACKEND_ARCHIVE.md) for the preserved
  source and comparison results. The development comparison is not an official
  performance qualification; historical failures and M7.2's unaccepted status
  remain unchanged. Pure analog and legacy single-source mixed Rust execution
  remain unsupported.

Count logical synchronization calls separately from actual operating-system
context switches. Record repeated sample distributions, workload/configuration
hashes, probe policy, toolchain/image identity and thread settings. Separate
profiled timings from ordinary benchmark timings and disclose missing resource
observations. Use CDR locally when relevant; optional external benchmarks retain
their explicit input and licensing boundaries.

### Tests

- repeatable baseline workloads and result/provenance validation;
- unchanged event ordering, integer/rational time, overflow checks,
  initialization, diagnostics and artifact contracts after optimization;
- waveform and synchronization regressions under unchanged numerical criteria;
  and
- for any promoted Rust path, Python/Rust differential runtime and deterministic
  artifact checks, reproducible packaging and explicit engine-selection failures.

### Exit criteria

- reproducible evidence identifies dominant costs and quantifies adopted
  improvements against the frozen workload targets and regression budgets;
- semantic, numerical, source-mapping and bounded-storage gates remain intact;
- the Rust investigation records measured results and an explicit decision;
  migration is conditional rather than a release prerequisite;
- a promoted Rust path preserves supported runtime behavior and fails clearly
  without silent fallback when explicitly selected; and
- microbenchmark results or faster orchestration alone are not presented as
  proof of faster end-to-end analog simulation.

## v0.8 — ngspice/XSPICE Integration

**Status:** M8.1 complete for the documented pinned installation. M8.2 closed as a
measured no-go (ADR-041). M8.3 has no qualified candidate and is not pursued.
ADR-036 adopts a standalone Rust/ngspice co-simulation
worker, not XSPICE code-model mappings. The M5.1 direct-mapping no-go remains
applicable; these integration tracks require separate design and qualification.

M8.1 provides `amsforge backend inspect ngspice`; see the
[capability management record](acceptance/m81-capability-management.md).

M8.2 step 0 (boundary measurement) passed its frozen gate: boundary time is 31.7% of
loop time and 3.8% of end-to-end time on the RC feedback workload; see
[the record](acceptance/m82-boundary-measurement.md) and ADR-040. A native D2A source code model
was then closed as a measured no-go; see ADR-041. Scopes B (A2D bridge model) and C (event
execution in ngspice) were not selected and have no measured case, so M8.2 is closed with them
unexercised. Reopening any scope needs a new measurement that shows a credible end-to-end gain
against the 3.8% boundary ceiling, plus a design that addresses the M5.1 blockers.

### Dependencies

- v0.7 performance evidence identifying useful integration targets;
- the existing external co-simulation reference and binary capability evidence;
  and
- the [M5.1 mapping inventory](acceptance/m51-native-mapping.md) and
  [no-go evidence](acceptance/m51-native-feasibility.md).

### Deliverables

- **M8.1 — Capability and model management (complete):** inventory required APIs, model
  libraries and downstream patches by actual binary identity. Validate loading,
  compatibility, lifecycle and reproducible build inputs.
- **M8.2 — Narrow execution feasibility (closed, no-go; ADR-041):** separately design a custom code model
  or alternative deterministic built-in composition that directly addresses
  documented M5.1 blockers. Model availability alone does not prove equivalence.
- **M8.3 — Qualification and adoption decision (not pursued; no qualified candidate):** compare qualified candidates
  with the existing external runtime on shared source/configuration and
  repeatable workloads, then promote only proven mappings.

Frontend and AMS-IR semantics remain backend-neutral. Native generation and
workarounds belong in adapters/lowering. The adopted standalone Rust/ngspice
co-simulation worker is the current production baseline. Archived Python/hybrid
backends remain available explicitly for historical reference, while independent
verification stays active. Any candidate XSPICE execution path must reject
unsupported inputs without silently switching engines. A simulator upgrade or
additional patch requires its own reviewed design, binary capability evidence
and qualification. A newer manual is not proof of installed API availability.

### Tests

- actual-library capability, model loading, lifecycle and deterministic
  unsupported-mapping diagnostics;
- startup/uninitialized state, threshold equality, hysteresis, both crossing
  directions and repeated same-value assignment visibility;
- exact ties, active/NBA/delta ordering, delays, final D2A batching, retained
  analog state, inclusive horizons and bounded zero-time failures; and
- cross-backend construct, synchronization, waveform and repeated physical
  qualification under unchanged criteria, followed by workload measurements.

### Exit criteria

- model and API capabilities are explicitly tied to reproducible native builds;
- each adopted mapping has source-semantic and physical evidence, including
  assignment records that native event node histories alone cannot supply;
- qualified workload comparisons establish useful benefit without changing
  reference data or numerical limits; and
- failed feasibility remains an explicit no-go with unsupported mappings.
  Integration infrastructure may be accepted independently; production native
  execution is not a mandatory research outcome.

## v0.9 — Validated Language & Interoperability Expansion

**Status:** Planned.

### Dependencies

- concrete user models and independently specified expected behavior; and
- qualified execution capabilities and preserved source/IR/runtime contracts.

### Deliverables

- prioritize broader event/analog constructs, richer discipline/connectmodule
  behavior, RNM interoperability and additional benchmarks/backends by actual
  model needs;
- select individual tracks with separate specifications, implementation plans
  and acceptance cycles rather than committing to every candidate; and
- define value encodings, timing, ownership and failure behavior explicitly for
  each interoperability boundary.

### Tests

- construct-level semantics, versioned IR, lowering/runtime and source mappings;
- explicit rejection of adjacent unsupported cases;
- synchronization tests for every cross-domain addition; and
- independently checked runnable examples and legacy compatibility regressions.

### Exit criteria

- each adopted increment has explicit semantics, deterministic implementation,
  tests, documentation and an independent expected-behavior example;
- new interfaces preserve their declared timing, encoding and ownership rules;
  and
- unselected candidate tracks remain deferred rather than implied support.

## v1.0 — Stable Engineering Workflow

**Status:** Released as 1.0.0. All four parts are implemented. The first part, `amsforge check` for pure-analog transient runs
(see [Spec Check](SPEC_CHECK.md) and ADR-043), is implemented. The loop contract (`--format envelope` on the loop commands, a diagnostic code
registry and a stability policy; see [Loop Contract](LOOP_CONTRACT.md) and ADR-044) is implemented.
The agent skill (the `amsforge-harness` skill with its lock-enforcing helper, packaged skills and
`amsforge skill install`; see [Agent Skill](AGENT_SKILL.md) and ADR-045) is implemented.
The compatibility policy (tiers, version and deprecation rules, a registry of every versioned
surface and the `tests/compat` enforcement; see [Compatibility](COMPATIBILITY.md) and ADR-046) is
implemented. The 1.0.0 release gate is prepared (ADR-047): 1.0.0 is the first public release, the
release notes and checklist name the candidate, `tests/compat` and a real-tool loop gate are required
qualification stages. Version 1.0.0 was released on 2026-12-25 from public commit `ddeb4a7`, on
which the full qualification, including the physical profiles, and public CI passed. The evidence is in
[the release checklist](release/CHECKLIST.md). License evidence for the pinned tool image is deferred
until an image is distributed; 1.0.0 distributes none.
Version 1.1.0 was released on 2027-01-02 from public commit `42d02f4`: it adds fixed-width vectors,
analog state in mixed modules and current loads on inputs, and fixes `EXTERNAL` source values that were
applied twice. Its evidence is in [the 1.1.0 checklist](release/1.1.0-checklist.md).

### Dependencies

- accepted supported scope and workflow qualification from earlier releases;
  and
- evidence for the versions and environments covered by compatibility claims.

### Deliverables

- publish CLI, configuration and artifact compatibility policies;
- document schema evolution, migration and stable probe/export formats;
- provide reproducible installation, runtime, regression and qualification
  instructions; and
- retain visible supported-subset boundaries and known limitations.

### Tests

- compatibility for declared supported versions and saved artifacts;
- clean installation and documented example reproduction; and
- end-to-end supported workflows with complete provenance and applicable
  semantic/numerical qualification.

### Exit criteria

- the documented supported workflows and compatibility policies are backed by
  passing tests and reproducible qualification;
- schema migrations and retained provenance support existing users; and
- stable release claims remain limited to qualified scope. Full IEEE
  Verilog-AMS, commercial-simulator replacement and additional host platforms
  require separate evidence and are not implied by v1.0.

## M3.3 — Source-to-CLI Mixed-Signal Execution

**Status:** Implemented and accepted.

Implementation connects explicit bridge JSON, mixed-domain schema 1.8,
analog/event projections, and atomic CLI execution. Acceptance requires
source-driven RC feedback, deterministic traces, bounded zero-time diagnostics,
and repeated pinned Docker/Podman runs. See ADR-012 for M3/M4 scope and ADR-013
for shared-library OSDI model loading. Full CDR and correlation remain v0.4.

M3 / v0.3 synchronization acceptance is complete at implementation revision
`02938bc27100805cdecc49f69d75ee3158d736a5`. The full suite passed with
876 tests and one host-library skip; both required launcher acceptances passed.
See `acceptance/m3-3.md` for identities, artifact hashes, and limitations.
At this earlier checkpoint, M4 / v0.4 was next. It is now accepted, and later
runtime work has reached ADR-036 Rust default adoption. M4.1 public release
readiness was completed later, with release 1.0.0.

## CP-PLL LPF Compatibility Checkpoint (toward M4)

ADR-027 now makes CP-PLL an optional external benchmark. Current source excludes
upstream/adapted models; a user-prepared workspace is selected explicitly with
`AMSFORGE_CP_PLL_SOURCE_DIR`. The historical checkpoints below retain their
measured source identities. CP-PLL is outside required M4.1 release qualification.

Limited header input, K/p literal parsing, and restricted ddt compilation
are implemented. Independent capacitor and explicitly port-adapted LPF
physical acceptance passed in pinned Docker and Podman environments; see
acceptance/cp-pll-lpf-ddt.md. Original LPF contribution signs are
preserved; ADR-049 later allowed its current contribution to an input port.

The explicitly adapted, noise-free CP-PLL loop also passed its frozen six-run
40 us physical acceptance under Docker and Podman. Two 10 ps nominal runs and
one 2 ps convergence run per launcher satisfied the independent correlation,
lock, deterministic trace, parent RSS, and wall-time gates. The results and
native build provenance are in
`acceptance/cp-pll-adapted-closed-loop.md`; ADR-016 records the dedicated
patched ngspice shared-library decision. M3 / v0.3 synchronization remains
complete under ADR-012. This compatibility checkpoint does not establish
unchanged upstream execution, noise equivalence, full PLL hierarchy behavior,
or final M4 CDR/MVP acceptance.

## Completed v0.4 and Parallel Work: M4.1 and v0.5

The behavioral Alexander/bang-bang CDR and all ten PRD Section 8 criteria are
accepted. See [the final MVP record](acceptance/v04-mvp.md) for final profile
identities, regression results, scope and reproduction.

The original [source execution](acceptance/cdr-source-execution.md),
[correlation failure](acceptance/cdr-correlation.md) and
[solver precision failure](acceptance/cdr-solver-precision.md) records remain
historical evidence. The independently diagnosed reference phase defect was
repaired with explicit user approval; the original bundle is archived.
[Final CDR qualification](acceptance/cdr-clock-crossing.md) establishes
repeat/refinement and six-family correlation at unchanged numerical limits.

The M4.1 deliverables above (publication and redistribution review,
installation/release documentation, release versioning and public CI) were
completed with release 1.0.0. The initial v0.5 diagnostic skill increment was
developed in parallel.
The CP-PLL checkpoint remains supporting compatibility evidence; original
upstream execution and noise equivalence are separate work. A portable setup
and handoff are in [DEVELOPMENT_HANDOFF.md](DEVELOPMENT_HANDOFF.md).
