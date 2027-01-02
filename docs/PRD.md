# AMSForge Product Requirements Document

**Version:** 0.2
**Status:** Approved product contract for MVP implementation

## 1. Problem and Product Goal

Open-source analog simulation can execute SPICE and useful Verilog-A
models, but practical execution of mixed Verilog-AMS behavioral models
remains fragmented. Implementing the complete Verilog-AMS language and
runtime is too broad for the first release.

AMSForge is an open-source compatibility and transpilation framework for a
deliberately constrained, validated Verilog-AMS subset. It compiles supported
source into a backend-neutral intermediate representation, analog-backend
artifacts, deterministic discrete-event runtime artifacts, explicit A2D/D2A
bridges, and a synchronization plan. The product goal is to execute useful
behavioral mixed-signal models through an open-source simulation path and
verify the results against versioned reference data.

The MVP is delivered cumulatively through v0.1, v0.2, v0.3, and v0.4. The
v0.4 exit criteria are the final MVP acceptance gate; an individual earlier
milestone is not the MVP by itself.

## 2. Product Boundary and Non-Goals

AMSForge is a deterministic compiler and mixed-signal runtime. An AI agent
may invoke or explain the tools, but it must not define compiler or simulation
semantics. The supported language boundary is explicit: unsupported or
ambiguous constructs fail with source-located diagnostics rather than being
silently approximated.

The MVP does not provide:

- full IEEE Verilog-AMS compliance;
- a drop-in replacement for commercial AMS simulators;
- a full SystemVerilog simulator;
- transistor-level performance optimization;
- arbitrary multi-kernel distributed co-simulation;
- silent translation of unsupported language constructs; or
- the AMSForge Agent Skill, which is a post-MVP v0.5 deliverable.

Commercial simulation may provide independently generated golden data, but
it is not required to compile or run AMSForge. Linux is the first supported
host environment; the architecture must not preclude future Windows or macOS
support.

Detailed semantics remain authoritative in dedicated specifications and are
not duplicated in this product document:

- syntax and supported constructs: `docs/VERILOG_AMS_SUBSET.md`;
- AMS-IR entities, invariants, and schema: `docs/AMS_IR_SPEC.md`;
- event ordering and synchronization algorithms: `docs/COSIM_PROTOCOL.md`;
- benchmark topology, observables, and metrics: `docs/CDR_BENCHMARK.md`.

For product delivery sequencing and release acceptance, the v0.1 through v0.4
product delivery sequence in Section 5 is authoritative. Where milestone or
release labels in `docs/VERILOG_AMS_SUBSET.md` and `docs/CDR_BENCHMARK.md`
conflict with that sequence, those labels are legacy planning labels and do
not override it. Those documents, along with the other dedicated
specifications listed above, remain authoritative for technical semantics in
their respective domains.

Accepted architecture decisions in `docs/DECISIONS.md` take precedence over
this document. Delivery status is tracked in `docs/ROADMAP.md`, which must
conform to the sequence in Section 5.

## 3. Primary Users and User Stories

### 3.1 Primary Users

- analog and mixed-signal IC designers;
- verification engineers;
- researchers and educators;
- open-source EDA developers; and
- teams that need executable behavioral AMS models in restricted or
  open-source environments.

### 3.2 User Stories

#### US-1: Analyze

A user can run `amsforge analyze design.vams` and receive the discovered
constructs, analog and event domains, cross-domain signals, supported and
unsupported constructs, and source-located diagnostics.

#### US-2: Compile

A user can compile a supported model into AMS-IR, analog-backend artifacts,
event-runtime artifacts, bridge definitions, and a runtime manifest.

#### US-3: Simulate

A user can execute generated artifacts through the reproducible open-source
mixed-signal runtime and obtain deterministic results and event traces.

#### US-4: Verify

A user can compare open-source results against stored golden or reference
waveforms and receive machine-readable and human-readable quantitative
reports.

#### US-5: Agent-Assisted Workflow (post-MVP)

At v0.5, Codex CLI or a compatible agent can use the AMSForge Agent Skill to
analyze failures, invoke deterministic tools, scaffold tests, and guide model
adaptation without replacing compiler semantics or bypassing supported-subset
checks.

## 4. Cross-Cutting Product Contracts

These contracts apply to every MVP milestone.

### 4.1 Supported-Subset Contract

A construct is supported only when its syntax, semantics, AMS-IR
representation, lowering or runtime behavior, construct-level tests, and
documentation are all present. Parsing alone is not support. Unsupported or
ambiguous semantics must terminate the affected workflow with an actionable,
structured diagnostic.

### 4.2 Determinism Contract

Given identical source, configuration, tool versions, and environment, the
compiler must emit equivalent artifacts and the event runtime must produce the
same ordering and event trace. Runtime behavior must not depend on hash-map
iteration order, host scheduling, or unrecorded environment state.

### 4.3 Source Traceability Contract

Source locations must survive parsing, semantic analysis, and AMS-IR
generation. Diagnostics and generated executable IR nodes derived from source
must map back to the relevant source span.

### 4.4 Architectural Boundary Contract

Front-end semantics and AMS-IR remain backend-neutral. Backend-specific
netlists, model generation, integration details, and workarounds belong in
backend adapters or lowering passes. Cross-domain dependencies pass through
explicit bridge or synchronization entities.

### 4.5 Verification and Provenance Contract

Regression and correlation results must identify the source revision,
configuration, stimulus and golden-data revisions, tool versions, container
image identity, and applicable numerical tolerances. Golden data must never be
changed solely to make an AMSForge failure pass.

## 5. Milestone Requirements and Exit Criteria

Milestones are cumulative. Every release retains the requirements and passing
tests of all preceding releases.

### 5.1 v0.1 — Analog-First Compiler Baseline

Requirements:

- provide the initial CLI for analysis and compilation (FR-1);
- parse and semantically classify the approved initial subset while
  preserving source locations (FR-2);
- emit structured, actionable diagnostics for unsupported constructs (FR-3);
- generate deterministic, inspectable, versioned, and backend-neutral AMS-IR
  (FR-4);
- lower the supported pure-analog subset through the initial
  ngspice/Verilog-A/VAF backend path (FR-5); and
- establish the pinned, reproducible container baseline described in
  Section 6 (FR-6).

Exit criteria:

- every declared supported construct has a construct-level test;
- supported pure-analog examples analyze and compile deterministically;
- repeated compilation produces equivalent AMS-IR and backend artifacts;
- source mappings are present for source-derived executable IR nodes;
- unsupported constructs fail with source-located diagnostics; and
- the baseline flow runs headlessly in the recorded container environment.

#### M1.2 — SemanticAST to Versioned AMS-IR

M1.2 is the next implementation checkpoint within v0.1. It delivers a
backend-neutral, typed, validated, and versioned IR for the approved
pure-analog subset. The front end must retain the semantic details needed to
represent parameters, ports and signals, expressions, analog contributions,
and their source spans. IR generation must not recover semantics from raw
source text or embed ngspice-specific operations.

The CLI must expose this checkpoint through
`amsforge compile model.vams --emit-ir output.json`. A successful M1.2
invocation means that validated AMS-IR was generated; analog-backend
artifacts and execution are delivered by later checkpoints. The IR output
must include a schema version and have deterministic node identity, ordering,
and serialization. The IR validator must reject malformed references, types,
and source mappings, including when reading serialized IR.

M1.2 must reject any input containing deferred event processes, unsupported
constructs, or invalid semantics with source-located diagnostics. It must not
emit a partial executable IR or leave a partial output file on failure.
Frontend recognition or a `SUPPORTED` analysis classification alone does not
promote a construct to executable language support; the v0.1 supported-subset
contract still requires backend lowering, tests, and documentation.

M1.2 exit criteria:

- construct-level IR tests cover each analog form accepted by the M1.2
  emitter, including typed expressions, probes, conditionals, and
  contributions;
- every source-derived executable IR node retains a source span, and IR
  round-trip validation preserves references and types;
- repeated generation from identical source and configuration produces
  byte-identical JSON;
- event-containing, unsupported, and invalid inputs fail with actionable,
  source-located diagnostics and no partial IR artifact; and
- the CLI emits inspectable JSON without requiring an analog backend or
  simulator.

#### M1.3 — Pure-Analog ngspice Backend Lowering

M1.3 is the next v0.1 implementation checkpoint. Its purpose is to turn the
validated, backend-neutral M1.2 analog AMS-IR into deterministic artifacts
for the initial OpenVAF/OSDI and ngspice path. The users are model authors who
need inspectable backend output before the v0.1 integration run. Success at
this checkpoint means artifact generation, not simulator execution or a claim
that the model has passed an OpenVAF/ngspice run.

The backend must accept every pure-analog form admitted by the M1.2 IR 1.0
schema and the direction-preserving IR 1.1 schema: declarations and ports,
parameter initializers, numeric and boolean
expressions, V/I probes, `transition()`, voltage and current contributions,
and nested analog conditionals. It must validate IR before lowering, preserve
the IR's source spans for backend diagnostics, and explicitly reject any IR
form or backend-incompatible use that cannot be emitted with defined
semantics. Adding a source construct to frontend recognition alone does not
expand this backend contract. Backend-specific restrictions and naming rules
belong in the lowering layer, not in frontend semantics or the IR schema.

New source compilation emits AMS-IR 1.1 semantics, including the declared
direction of each port. The reader remains compatible with AMS-IR 1.0. Since
1.0 has no port direction, the ngspice backend rejects a 1.0 module that has
ports rather than guessing their direction; a 1.0 module without ports remains
eligible. Electrical input ports cannot be voltage contribution targets and must
fail with a source-located diagnostic; current loads on them are allowed (ADR-049).

The lowering layer converts IR into a small backend-specific representation;
a separate renderer emits Verilog-A and an ngspice netlist template. The
Verilog-A file contains the module and analog behavior. The netlist template
uses the OpenVAF/OSDI loading and model-instantiation conventions and refers
to the future `.osdi` artifact by a stable relative name. It does not embed
stimulus or an analysis command. A module with no external ports still gets
a deterministic template, without implying that it is a runnable circuit.
Neither artifact may be generated by copying unvalidated source text.

The existing `amsforge compile model.vams --emit-ir output.json` contract
remains available. M1.3 adds a backend output mode,
`amsforge compile model.vams --backend ngspice --output-dir DIR`, which emits
`model.va` and `model.cir` into a new output directory. The command must
validate and render both artifacts before publication, refuse an existing
destination directory, and publish the completed directory as one unit so a
failed invocation leaves no one-file-only result. Repeated compilation from
identical source and configuration must produce byte-identical artifacts;
ordering, generated identifiers, numeric formatting, and line endings must
be specified by the renderer. Any unsupported or invalid input must fail with
an actionable source-located diagnostic. Filesystem and tool-availability
failures must also be reported clearly without leaving partial output.

M1.3 exit criteria:

- construct-level lowering tests cover every M1.2 IR 1.0 and IR 1.1 analog
  form,
  including both probe polarities, contribution targets, `transition()`,
  parameter dependencies, and nested conditionals;
- port-direction propagation tests cover input, output, and inout from source
  through AMS-IR 1.1 and generated Verilog-A, and reject input contributions;
- IR 1.0 remains readable; backend tests accept portless 1.0 and reject
  portful 1.0 with a source-located missing-direction diagnostic;
- tests cover deterministic artifact bytes, backend naming and escaping,
  rejection diagnostics with original source spans, and preservation of the
  existing `--emit-ir` mode;
- failure tests verify that neither artifact is published alone and that an
  existing destination remains untouched; and
- where OpenVAF is available, a compile-only check of representative
  generated Verilog-A is run and its tool identity is recorded. This check
  does not replace the mandatory containerized OpenVAF/ngspice loading,
  simulation, and deterministic rerun acceptance in M1.4.

If full M1.2 IR 1.0 lowering proves incompatible with the initial backend,
M1.3 is not complete until the incompatibility has an explicit, reviewed
resolution. It must not silently weaken the supported-subset contract.

#### M1.4 — v0.1 OpenVAF/ngspice Integration Acceptance

M1.4 turns M1.3's inspectable pure-analog artifacts into a repeatable,
headless execution path for model authors and CI users. A representative set
of pure-analog models, rather than every M1.3 construct combination, is the
integration acceptance scope. A successful M1.3 compile alone remains
insufficient evidence of simulator execution.

The CLI adds `amsforge simulate SOURCE --testbench DECK --output-dir DIR`.
It uses the existing supported-subset checks and backend lowering, writes
`model.va` and `model.cir`, invokes OpenVAF to produce `model.osdi`, and
runs ngspice in batch mode on the user-supplied testbench. The testbench owns
the circuit connections, stimulus, and analysis commands. It refers to the
generated `af_model` model, `model.osdi`, and documented instance naming
contract. The M1.3 `model.cir` remains an inspectable template, not a
standalone executable testbench. The CLI invokes locally available tools;
the pinned IIC-OSIC development and CI images provide the acceptance
environment. Docker or Podman orchestration is outside this CLI command.

The command must refuse an existing output directory. It publishes a new
result directory only after frontend compilation, OpenVAF compilation,
OSDI loading, and ngspice analysis succeed. The result includes the generated
model artifacts, the testbench used, simulator output, and an inspectable
manifest with source/testbench hashes, tool identities, image provenance
when available, and completion status. Failures identify the stage and
include tool diagnostics on stderr without publishing a successful result
directory. Missing tools, unreadable inputs, invalid testbenches, and
nonzero tool exits must fail explicitly.

M1.4 exit criteria:

- headless integration tests in both pinned container profiles compile and
  execute representative voltage-gain, current-contribution, and
  pulse-driven transient input-following examples;
- tests confirm OpenVAF compilation, OSDI loading, ngspice analysis
  completion, and documented expected numeric observables for each example;
- repeated runs in the same pinned environment yield byte-identical
  generated model artifacts and fixture-produced numeric data; tool logs
  containing timestamps or host resource measurements are not compared
  byte-for-byte;
- tests cover missing tools, OpenVAF failures, ngspice failures, invalid
  source and testbench inputs, existing destinations, and publication
  cleanup; and
- each container acceptance run records the upstream image tag and digest, profile,
  compiler/simulator identities, source revision, and input hashes. The
  run must be reproducible headlessly from its recorded inputs.

The fixture-specific expected values and numeric tolerances must be stated
in tests and reviewed if changed. M1.4 does not introduce event execution,
mixed-domain co-simulation, automatic stimulus generation, or a general
waveform correlation/report layer.

OpenVAF 23.5.0 rejects the Verilog-A `transition()` function as unsupported.
M1.4 therefore verifies transient behavior with a supported continuous
voltage-following model and does not claim `transition()` compilation or
simulation support. AMSForge must preserve the OpenVAF diagnostic; it must not
approximate this function. Adding executable `transition()` support requires
a separate reviewed implementation and acceptance change.

### 5.2 v0.2 — Deterministic Event Runtime

Requirements:

- implement a deterministic event queue and stable same-time ordering
  (FR-7);
- support the approved `initial`, `always`, delay, and edge-trigger behavior
  (FR-8);
- implement specified blocking and nonblocking assignment scheduling (FR-9);
  and
- emit deterministic event traces suitable for debugging and verification
  (FR-10).

Exit criteria:

- event-only reference models execute deterministically on repeated runs;
- construct-level tests cover each supported event construct and scheduling
  phase;
- event traces expose enough ordering information to diagnose same-time
  behavior; and
- unsupported event semantics fail explicitly rather than being approximated.

#### M2.1 — Deterministic Event Queue and Same-Time Ordering

M2.1 is the first v0.2 implementation checkpoint. It establishes a
backend-neutral scheduling API for the later event executor and co-simulation
coordinator. Its users are runtime implementers who need a stable ordering
contract before connecting Verilog-AMS event processes. M2.1 does not make
`initial`, `always`, delay, edge triggers, or assignments executable from
source; those constructs remain deferred until their IR, runtime semantics,
tests, and documentation are complete.

The scheduler accepts a nonempty UTF-8-encodable event identifier, a
nonnegative integer simulation tick, and a phase. It exposes event insertion,
the next pending tick, and removal of the next event. A single priority queue
orders events by
`(tick, delta, phase, insertion_sequence)`. The initial phases are `active`
and `nonblocking-update`, in that order. The latter is an ordering slot only;
M2.1 does not perform nonblocking assignments. The first event at a tick uses
delta zero. During dispatch, an event inserted at the current tick for the
current or a later phase stays in the current delta; insertion into an earlier
phase advances to the next delta. Events inserted at a future tick start at
delta zero. The insertion sequence is assigned monotonically by the
scheduler, not by host iteration order. The tick is an exact runtime unit;
source delay conversion and analog-time synchronization are later work.

Negative or noninteger ticks, unknown phases, empty or non-UTF-8-encodable
event identifiers, insertion into a past tick, and invalid scheduler limits
fail explicitly without changing the queue, insertion sequence, dispatch
position, or trace. A configurable positive maximum number of dispatched
events per tick stops unbounded same-time activity
with a diagnostic naming the tick and last dispatched event. This guard
does not replace the v0.3 cross-domain convergence policy. Each dispatch
appends a machine-readable trace record
containing tick, delta, phase, insertion sequence, and event identifier.

M2.1 exit criteria:

- focused tests prove ordering across ticks, deltas, phases, and insertion
  sequence, including same-phase insertion and promotion from a later phase
  to an earlier phase at the same tick;
- tests cover empty-queue behavior, invalid inputs, past-time rejection,
  the same-time dispatch limit, and unchanged queue and trace after an
  invalid insertion;
- repeated equivalent scheduling runs produce byte-identical event traces;
  and
- source event processes remain deferred by the compiler, and M1.4 pure-
  analog compilation and simulation regressions remain passing.

#### M2.2 — Time-Zero Event Execution

M2.2 is a partial v0.2 checkpoint. It executes portless, event-only modules
with scalar integer and real variables, numeric parameters, and one or more
independent `initial` processes containing blocking assignments. Source
compilation emits AMS-IR schema 1.2; `simulate` runs each process at tick and
delta zero in source order and publishes final state, dispatch and assignment
traces, and provenance. Process-order read/write and write/write conflicts
fail before dispatch. Uninitialized reads and out-of-range numeric results
fail with source-located diagnostics and without a published run.

M2.2 exit criteria:

- a parameterized event-only fixture with two independent `initial` processes
  produces the exact final state and source-ordered events and assignments;
- repeated runs produce byte-identical IR, event traces, and assignment
  traces, and a conflicting fixture reports the later reference span;
- event-only `simulate` requires no testbench, pure-analog `simulate` still
  requires a testbench, and mixed-domain input fails explicitly; and
- schema 1.0/1.1 compatibility and the existing pure-analog regression suite
  remain passing.

Delay controls, recurring `always` processes, edge controls, nonblocking
assignments, event conditionals/case, and mixed-domain execution remain later
v0.2/v0.3 work. M2.2 does not satisfy the full v0.2 exit criteria above.

#### M2.3 — Integer Delay Event Execution

M2.3 extends eligible event-only `initial` processes with bare nonnegative
decimal integer `#delay` controls. A positive delay resumes at the future
tick in delta zero; `#0` resumes in the next delta of the current tick.
Delayed blocks and nested delays execute assignments in source order.
Cross-process conflicts are checked over each complete process.

Delayed source emits AMS-IR 1.3 with typed, source-mapped delay nodes.
No-delay event source retains byte-identical schema 1.2 output. Simulation
publishes the existing five artifacts atomically and records the last
dispatched tick. Unsupported delay forms and nested constructs fail with
source-located diagnostics.

M2.3 exit criteria:

- tests cover zero, positive, sequential, and nested delays and complete
  delayed blocks, including ordering across independent processes;
- schema 1.3 round trips reject malformed nodes while schemas 1.0–1.2
  remain compatible;
- repeated CLI runs produce byte-identical IR and traces, and failures
  publish no partial result; and
- the scheduler proves next-delta ordering and no mutation on invalid input.

At M2.3, `always`, edge controls, nonblocking assignments, event
conditionals/case, and mixed-domain execution remained future checkpoints.
M2.3 is a partial v0.2 implementation.

#### M2.4 — Nonblocking Assignment Execution

M2.4 executes ordinary nonblocking assignments in eligible, portless,
event-only `initial` processes. Blocking assignments, nonblocking assignments,
and M2.3 integer delays may appear together in source order. An NBA evaluates
and converts its right-hand value when reached in the active phase, then
commits the captured value at the same tick and delta in the
`nonblocking-update` phase. A `#0` continuation resumes at the next delta.
The existing whole-process cross-process conflict rule includes NBA reads and
writes. Source with any NBA emits schema 1.4; delay-only source retains 1.3,
and event source without either retains byte-identical 1.2.

M2.4 exit criteria:

- tests cover captured values, active-before-update ordering, multiple NBA
  updates, positive and zero delays, and source-located dispatch-limit errors;
- schema 1.4 round trips reject malformed NBA nodes while schemas 1.0–1.3
  retain their exact fields and versions;
- repeated CLI runs produce byte-identical IR and traces, while invalid
  source and runtime errors leave destinations unpublished or unchanged; and
- unsupported indexed targets, `always`, edge controls, event
  conditionals/case, and mixed-domain constructs fail explicitly.

M2.4 remains a partial v0.2 checkpoint.

#### M2.5 — Event Conditional Execution

M2.5 extends eligible portless, event-only `initial` processes with nested
`if`/`else` and integer `case` execution. Conditions support finite numeric
truthiness, exact numeric comparisons, and short-circuit `!`, `&&`, and `||`.
Case selectors are integers; labels are signed 32-bit integer constant
expressions over literals and integer parameters. Blocking assignments,
nonblocking assignments, and bare integer delays may appear in selected
branches. Continuations preserve nested branch and parent statement order
across ticks, deltas, and NBA commits.

Conditional source emits AMS-IR schema 1.5. Source without conditionals keeps
the lowest compatible schema 1.2, 1.3, or 1.4. Duplicate defaults are
rejected during analysis; duplicate evaluated case labels are rejected before
dispatch. Whole-process conflicts inspect every branch. The five event
artifacts and atomic publication contract are unchanged.

M2.5 exit criteria:

- construct and runtime tests cover nested conditions, ordered case items,
  short-circuit reads, branch-local delays and NBA updates, and source spans;
- schema 1.5 strictly validates and round-trips while schemas 1.0–1.4 retain
  their exact fields and versions;
- deterministic CLI reruns and atomic failure behavior remain verified; and
- recurring `always`, edge controls, indexed targets, analog content, and
  mixed-domain execution remain unsupported.

M2.5 is a partial v0.2 checkpoint. At the M2.5 checkpoint, recurring
processes and edge-trigger execution remained future work.

#### M2.6 — Recurring Delayed `always` Execution

M2.6 adds plain, sensitivity-free recurring `always` processes to the
portless, event-only subset. Their bodies use the supported M2.5 scalar
declarations, expressions, blocking and nonblocking assignments, integer
delays, and conditional statements. Each possible path through one complete
body must encounter a positive delay; zero delay alone does not prove
progress. The front end reports ineligible paths at their source location,
and AMS-IR validation enforces the same rule for serialized input.

Processes start at tick zero in source order. A completed `always` body
restarts immediately in its current active dispatch; positive delays resume
at the future integer tick and `#0` resumes at the next delta. The event-only
CLI requires `--until-tick N` for recurring processes. The boundary is
inclusive and drains all deltas and nonblocking updates at that tick, but
does not dispatch later events. The five event artifacts retain atomic
publication, source diagnostics, and deterministic serialization. Eligible
source containing `always` emits AMS-IR 1.6; source without it retains the
lowest compatible schema from 1.2 through 1.5.

M2.6 exit criteria:

- construct tests prove positive-delay path eligibility and source-located
  rejection of paths that may recur without positive delay;
- schema 1.6 validates and round-trips recurring processes while schemas
  1.0–1.5 retain their exact field sets and versions;
- executor tests cover immediate restart, source-order startup, continuation
  across delay and branch frames, and inclusive boundary handling including
  boundary-tick deltas and nonblocking commits;
- CLI tests cover required and validated boundaries, manifest provenance,
  deterministic reruns, and atomic publication on failure; and
- focused frontend, IR, runtime, documentation, and applicable full
  regressions pass, with edge/event sensitivity, indexed targets, analog
  content, and mixed-domain execution still explicitly unsupported.

M2.6 completes recurring delayed `always` for this event-only subset. It is
still a partial v0.2 checkpoint: edge and signal-sensitive processes and
v0.3 analog synchronization and mixed-domain execution remain future work.

#### M2.7 — Edge-Triggered Event Processes

M2.7 adds one-term `@(posedge name)` and `@(negedge name)` controls to
eligible event-only `always` processes, where `name` is a scalar integer
variable in the same module. The first committed binary write establishes
the signal's baseline; later `0 -> 1` and `1 -> 0` commits trigger matching
processes. Watched values other than `0` or `1` fail at the assignment span.
Edge processes may complete without a positive delay and then wait for the
next matching edge. A process queues at most one activation while pending or
running. Plain `always` keeps M2.6's positive-delay-on-every-path rule.

Blocking commits schedule matching processes in the current active tick and
delta; NBA commits schedule them in the next delta. Event ordering,
coalescing, process state, and source mappings remain deterministic and
backend-neutral. Edge-bearing source emits AMS-IR schema 1.7; schemas 1.0
through 1.6 retain their existing fields and behavior. Any `always`, plain
or edge-controlled, requires an inclusive `--until-tick` for simulation.
The existing five artifacts, manifest provenance, and atomic publication
contract remain unchanged. The supported subset still excludes four-state
values, multiple sensitivity terms, signal-change controls, `reg`/`logic`/
`wire` state, indexed variables, ports, analog content, and mixed-domain
execution.

M2.7 exit criteria:

- construct and IR tests cover typed, source-mapped edge controls and strict
  schema 1.7 validation while preserving schemas 1.0–1.6;
- executor and CLI tests cover baseline writes, both edge polarities,
  blocking/NBA ordering, coalescing, busy-process behavior, delayed
  continuation, source-located errors, and the inclusive boundary;
- CLI acceptance verifies deterministic five-artifact output and atomic
  failure without replacing an existing destination; and
- relevant documentation, focused suites, and the full regression suite
  pass.

M2.7 completes the approved `posedge`/`negedge` event behavior for this
portless scalar event-only subset. It remains a partial v0.2 checkpoint, not
the final MVP; analog synchronization and mixed-domain execution remain v0.3
work.

#### M3.1 — Co-Simulation Runtime Foundation

M3.1 introduces a backend-neutral Python synchronization foundation. A
resumable DES session executes the validated schema 1.7 event interpreter
against an analog adapter using exact rational physical time. Programmatic
A2D/D2A bindings declare ownership and value mappings. A finite inclusive
horizon and earliest-boundary coordinator keep either domain from advancing
past known work.

At a boundary, the coordinator commits A2D values, drains active/NBA/delta
work, batches final D2A values, and reevaluates the adapter at the same
physical time until the boundary is quiescent. Event-time equality tolerance
is independently configurable and defaults to zero. Separate dispatch and
same-time iteration limits bound failure. Trace records preserve exact
nominal/effective time and deterministic operation order.
Tolerance-grouped active events retain M2 phase behavior: zero-delay
continuations, NBA commits, and their edge activations inherit the parent's
nominal ordering bucket; NBA edge activations run in the next delta. Positive
delays use effective execution time as their origin. An adapter arrival at the
current time must report a changed A2D value.

M3.1 acceptance uses a deterministic test analog adapter inside the pinned
headless container, with repeated runtime tests through both Docker and
Podman. It establishes runtime ordering but not physical solver accuracy or
real ngspice coupling.

#### M3.2 — ngspice Shared-Library Adapter

M3.2 implements the existing backend-neutral `AnalogAdapter` contract with
ngspice's shared-library API. Immutable backend configuration declares
sampled A2D Schmitt thresholds, hysteresis, maximum transient step, and
external D2A voltage/current sources. The adapter initializes the deck-defined
source values, stops and resumes one retained transient analysis at accepted
threshold or time boundaries, and resolves a crossing from the first accepted
sample satisfying its trip inequality. Maximum step is a physical crossing
resolution bound; event grouping and waveform tolerances remain independent.
Same-time reevaluation is restricted to capacitor-state circuits without
direct observed-voltage feedthrough.

Acceptance executes a closed-loop RC fixture in the pinned ngspice-44.2
container, with DES writing the A2D-owned state that maps to D2A feedback.
Docker and Podman each run the fixture twice and produce byte-identical
synchronization, event, assignment, and state artifacts. The environment
manifest reports the shared-library path, required ABI symbol probe, and
SHA-256 digest. This is a programmatic adapter checkpoint: source-level bridge
compilation, mixed-domain AMS-IR, and mixed-domain CLI remain deferred. Full
CDR execution and correlation remain v0.4 requirements, so this
checkpoint does not complete v0.3 or the MVP.

### 5.3 v0.3 — Mixed-Signal Co-Simulation

Requirements:

- provide explicit, configurable A2D and D2A bridges (FR-11);
- resolve analog threshold crossings without advancing either domain past the
  earliest known synchronization boundary (FR-12);
- coordinate analog and event execution according to the dedicated
  co-simulation protocol (FR-13);
- iterate same-time cross-domain updates deterministically (FR-14); and
- detect non-convergent zero-time loops and terminate with a diagnostic
  (FR-15).

Exit criteria:

- synchronization tests cover an event before a crossing, a crossing before
  an event, simultaneous boundaries, repeated same-time updates, and
  A2D-to-DES-to-D2A feedback;
- small mixed-signal examples run end to end through both domains;
- repeated runs produce equivalent bridge events and event traces; and
- zero-time oscillation fails with a bounded, actionable diagnostic.

### 5.4 v0.4 — Behavioral CDR and Final MVP Acceptance

The public saved-run `verify` and standalone `report` commands implement the
frozen nominal CDR measurement/report contract. Verification schema 1.1 retains
six-family values, differences, limits, statuses, original-input hash evidence,
and separate execution/verifier identities. Numerical failure publishes a
report with exit 1; unverifiable input or processing failure returns 2 without
publishing a result. Implemented commands do not alone satisfy the physical
correlation or final system acceptance gates below.

Explicit solver profiles add original-byte settings, actual native readback,
and generated-control hash evidence. Standalone reports retain schema 1.0
compatibility. The first explicit-profile full run passed five families and
failed Vctrl; its [solver precision record](acceptance/cdr-solver-precision.md)
is retained as historical evidence. Subsequent repair and qualification pass
nominal-repeat/refinement and physical acceptance at unchanged limits. All ten
Section 8 criteria are accepted in the [final MVP record](acceptance/v04-mvp.md).

Requirements:

- provide the complete behavioral analog CDR benchmark and versioned stimulus
  and golden datasets (FR-16);
- measure acquisition and locked behavior using documented metrics and
  tolerances (FR-17);
- generate machine-readable and human-readable correlation reports (FR-18);
  and
- execute the complete analyze, compile, simulate, and verify workflow in the
  reproducible headless environment (FR-19).

Exit criteria:

- the behavioral CDR executes end to end through the open-source path;
- required waveforms and event traces are captured;
- every CDR MVP metric listed in Section 8 satisfies its documented
  tolerance;
- the generated report records all required environment and provenance
  metadata; and
- every criterion in Section 8 passes, completing final MVP acceptance.

## 6. Container and Reproducibility Requirements

The reference development and CI environments must use the common AMSForge
native runtime built directly from immutable Ubuntu 24.04 and the fixed tool
inputs in `docker/toolchain.lock.json`, as accepted in ADR-026. The required
profiles must not use IIC-OSIC-TOOLS as a build input. The previous immutable
`hpretl/iic-osic-tools` environment remains a historical reference, with its
accepted evidence and reproduction instructions preserved. Configuration must not use
`latest`. The resolved immutable image digest must be recorded alongside the
human-readable tag so a run can be reproduced even if a registry tag changes.
The external image is an execution dependency, not a semantic boundary.

The repository must provide two related profiles:

- `amsforge-dev`, containing the AMSForge CLI, pinned project dependencies,
  test and CDR verification tooling, and initial analog-backend integration.
  Headless operation is the default; optional GUI or VNC access may support
  development and debugging but is not an acceptance prerequisite.
- `amsforge-ci`, containing the minimum deterministic compiler, runtime,
  backend, and test dependencies needed by CI. It may be smaller than the
  development image, but it must exercise the same CLI contracts and
  compatible tool versions and must not silently substitute a different
  simulator semantic implementation. This headless CI profile must require no
  graphical display or manual input.

The source, AMS-IR, generated artifacts, traces, and reports must be kept in
explicit mounted or artifact directories. The profile contract must document
these directories so automated runs can collect outputs without relying on
host-specific absolute paths or undeclared host tools.

An `amsforge env` command or equivalent environment manifest must record the
AMSForge version, base image tag and digest, Python version, simulator and
compiler versions, project revision, runtime profile, and relevant
configuration hashes. Acceptance evidence must retain this metadata with its
artifacts and reports.

Docker and Podman launchers must implement the same runtime contract; compiler,
simulation, and verification semantics must not depend on the launcher. The
same supported model and configuration must produce equivalent compiler
artifacts and deterministic event traces in clean reruns of the pinned
environment.

The project must preserve upstream and bundled dependency license notices. It
must not imply that the upstream repository license covers all bundled tools
or PDKs; applicable tool and PDK terms must remain identifiable to users.

## 7. Quality Requirements

- **Determinism:** compilation, scheduling, bridge ordering, and reports are
  stable under repeated equivalent runs.
- **Testability:** every newly supported construct has a focused
  construct-level test; cross-domain behavior has synchronization tests; and
  end-to-end behavior has regression coverage.
- **Diagnostics:** unsupported, ambiguous, and non-convergent behavior fails
  clearly with source context and remediation guidance where practical.
- **Traceability:** source spans are preserved through front-end and IR
  stages, and generated reports identify their inputs and environment.
- **Numerical integrity:** solver, event-time, and waveform-comparison
  tolerances are explicit, separate, justified, and never weakened solely to
  pass a test.
- **Backend isolation:** initial ngspice/VAF constraints do not become
  front-end language semantics.
- **Reproducibility:** the supported CI workflow is non-interactive,
  containerized, pinned, and records enough metadata to recreate a run.
- **Reviewability:** generated formats and diagnostics are inspectable by
  humans and automation.

## 8. Final MVP Acceptance Criteria

The [final MVP record](acceptance/v04-mvp.md) records acceptance against this
contract. The v0.4 release is accepted as the final MVP only when all of the
following are true:

1. The cumulative v0.1 through v0.4 requirements and exit criteria pass.
2. The benchmark source is accepted by the documented supported-subset
   checker, and every construct it relies on has a construct-level test.
3. AMS-IR is generated deterministically, validates against its versioned
   schema, remains backend-neutral, and preserves required source mappings.
4. Analog, event, bridge, and runtime artifacts are generated without silent
   approximation of unsupported semantics.
5. Co-simulation completes without causality violations, uncontrolled
   same-time iteration, or undiagnosed zero-time loops.
6. Repeated clean runs produce equivalent generated artifacts, event traces,
   and reported measurements within explicitly documented numerical policy.
7. Every CDR MVP metric must meet its documented tolerance: acquisition/lock
   time, steady-state frequency error, phase-error statistics, Vctrl
   trajectory error, UP/DN activity statistics, and recovered-data
   correctness after acquisition.
8. Unsupported constructs and invalid cross-domain behavior fail with
   actionable, source-located diagnostics.
9. Machine-readable and human-readable reports record source, stimulus,
   golden-data, configuration, toolchain, container tag and digest, and
   project revision metadata.
10. The full acceptance workflow passes in the pinned headless container
    profile without an undeclared host dependency.

## 9. Success Metrics

Engineering success is measured by:

- supported constructs with complete construct-level coverage;
- construct, synchronization, integration, and regression test pass rates;
- deterministic rerun consistency for AMS-IR, event traces, and reports;
- explicit unsupported-diagnostic coverage;
- source-mapping completeness for source-derived executable IR nodes;
- behavioral CDR end-to-end pass rate;
- acquisition, frequency, phase, control-voltage, event-activity, and
  recovered-data correlation results defined by the benchmark specification;
  and
- percentage of acceptance runs with complete, reproducible environment
  metadata.

Raw language-reference-manual coverage percentage is not an MVP optimization
target.

## 10. Deliverables and Post-MVP Roadmap

The final MVP deliverables are:

- CLI and source-located diagnostics;
- parser, semantic analysis, and supported-subset validation;
- versioned AMS-IR and source mappings;
- analog backend adapter and lowering path;
- deterministic event runtime and event traces;
- co-simulation runtime and A2D/D2A bridge library;
- behavioral CDR benchmark, versioned golden data, and correlation reports;
- construct, synchronization, integration, and regression test suites;
- pinned development and headless CI container workflows with environment
  metadata; and
- user, contributor, architecture, and technical specification documentation.

### M4.1 — Public Release Readiness (post-MVP)

After v0.4 final MVP acceptance, M4.1 prepares the repository for public
release. v0.5 development may proceed in parallel with M4.1; M4.1 publication
and release gates remain required before the v0.5 release. M4.1 does not
redefine MVP acceptance or add language and runtime semantics. External
program selection and adoption metrics are outside this milestone's exit
criteria.

M4.1 requires a documented review of current files and Git history for
credentials, confidential material, personal information, and publication
rights. Any blocking findings must be remediated before publication. The
review must cover third-party code, test data, tools, models, and container
contents under their own attribution and redistribution terms.

Documentation must accurately state current behavior, supported and
unsupported constructs, installation and test steps, contributor guidance,
and security reporting procedures. Installation, a supported example, package
smoke tests, and the full applicable test suite must pass in a clean environment.
The pinned headless container checks must pass. Public CI must be configured
before publication and pass on the published revision after visibility changes.

The initial release must have an accurate version, release notes, known
limitations, and no accidentally included generated build artifacts. M4.1
exits when the publication reviews and checks are recorded and all blocking
findings are resolved.

### v0.5 — Agent Skill (post-MVP)

v0.5 development may proceed in parallel with M4.1; M4.1 publication and
release gates remain required before the v0.5 release. The initial increment
will consume `amsforge analyze --format json` output and provide a diagnostic
explanation with a documented next step. It must preserve the compiler's
diagnostic and support classification, and must not change compiler semantics.

The AMSForge Agent Skill for Codex CLI and compatible agents may later analyze
source, explain diagnostics, select and run supported workflows, propose
mappings, generate test scaffolding, and interpret correlation reports. It
must call the deterministic toolchain and must not bypass supported-subset
checks or invent compiler and runtime semantics.

The planned post-v0.5 delivery sequence prioritizes signal observation,
performance measurement and improvement, then ngspice/XSPICE integration
expansion. These stages are cumulative delivery plans, not dates or claims of
currently implemented support. Detailed checkpoints, dependencies, tests and
exit criteria are specified in [ROADMAP.md](ROADMAP.md).

| Release | Planned product outcome |
| --- | --- |
| v0.6 — Signal Probing & Waveform Tooling | Select supported voltage, event and bridge signals with source/hierarchy identity; record and inspect observations with explicit sampling policies and deterministic CSV/binary-event FST export. |
| v0.7 — Performance Engineering | Establish repeatable workloads and profiles, optimize measured costs, and investigate conditional Rust runtime acceleration while retaining Python as the reference and ngspice as the analog solver. |
| v0.8 — ngspice/XSPICE Integration | Manage actual binary/model capabilities and investigate separately designed native mappings or custom models, adopting only semantically qualified, physically validated candidates with measured benefit. |
| v0.9 — Validated Language & Interoperability Expansion | Select model-driven language, discipline/connectmodule, RNM and benchmark/backend tracks, each with a separate design, implementation plan and acceptance cycle. |
| v1.0 — Stable Engineering Workflow | Stabilize qualified CLI, configuration, artifact and probe/export contracts with compatibility policies, schema migration guidance and reproducible supported workflows. |

Observation work preserves initialization, event ordering and provenance, and
qualifies numerical effects from requested sampling. Performance evidence
separates compilation/setup, solving, DES, callbacks, synchronization and
trace output; no speedup factor is presumed. Rust adoption requires complete
workload benefit and equivalent deterministic runtime semantics. Native
adoption requires construct and synchronization evidence under unchanged
numerical criteria; explicitly selected native execution cannot silently fall
back to another engine. A research no-go does not block useful improvements
in its parent release. Broader language tracks and v1.0 remain limited to
qualified supported scope rather than full IEEE Verilog-AMS compliance.

The existing M5.1 **Native ngspice Mixed-Signal Lowering Feasibility**
investigation recorded a no-go for the tested direct built-in ADC/DAC/DFF
candidates. No native source mapping or speedup is qualified; prototype,
equivalence and measurement exit criteria remain unmet. Preserve the
[mapping inventory](acceptance/m51-native-mapping.md) and
[feasibility evidence](acceptance/m51-native-feasibility.md) as inputs to any
new integration design. ADR-029 restricted source cross execution does not
qualify these native mappings. M4.1 publication gates and ADR-028 CDR exclusion
from CI retain their existing scope; relevant future changes may require
targeted local physical qualification.

One explicit later benchmark goal is to add
`https://github.com/aporiachip/cp-pll-verilogams` as an optional external
benchmark. AMSForge cites upstream and accepts a user-prepared adapted source
directory through `AMSFORGE_CP_PLL_SOURCE_DIR`; it does not bundle upstream or
adapted models, acquire them automatically, or use a Git submodule. Integration
requires a separate supported-subset and dependency review; CP-PLL is outside
M1.2, v0.4, and M4.1 required acceptance. ADR-027 records the publication and
qualification scope. The behavioral CDR remains the first system acceptance benchmark.

### M3.3 — Source-to-CLI Mixed-Signal Execution

FR-11 through FR-15 are exercised from source with explicit bridge JSON,
schema 1.8, and mixed compile/simulate CLI routing. The RC acceptance requires
source-defined analog behavior, a real A2D crossing, DES reaction, D2A feedback,
and deterministic repeated Docker/Podman results. ADR-012 assigns complete CDR
and correlation to v0.4. Explicit OSDI loading through the existing shared library is required for
source analog execution; see MIXED_SIGNAL_CONFIGURATION.md and ADR-013.

M3.3 is implemented and accepted through required repeated Docker/Podman CLI
runs and the full regression suite. M3 synchronization exit criteria are
complete; evidence is recorded in `acceptance/m3-3.md`. This earlier checkpoint
required subsequent M4 CDR and correlation qualification, now established in
[the final MVP record](acceptance/v04-mvp.md).

### CP-PLL LPF Compatibility Checkpoint

The user-approved incremental compatibility contract adds a reserved standard
header profile, K/p real literals, and restricted pure-analog voltage time
derivatives. Schema 1.9 preserves ddt explicitly; the existing source
traceability, legacy schema, unsupported-subset, backend, and atomic
publication contracts remain in force. Mixed derivative source is rejected.

Input-port contributions remain prohibited. The benchmark changes only the
upstream LPF input declaration to inout and preserves equation signs. Its
physical capacitor/LPF acceptance uses independent equations and a native
SPICE reference in both pinned launchers, with separate solver/comparison
budgets. See acceptance/cp-pll-lpf-ddt.md.

The adapted, noise-free closed-loop project subsequently passed two nominal
40 us runs at 10 ps and one 2 ps convergence run in each required pinned
launcher. The frozen independent reference, correlation, lock, deterministic
trace, parent RSS, and per-run wall limits passed unchanged. This is a CP-PLL
compatibility checkpoint toward M4, not full original-source or noise
equivalence and not final M4 CDR/MVP acceptance. See
`acceptance/cp-pll-adapted-closed-loop.md` and ADR-016.

### Restricted source cross checkpoint

The accepted checkpoint executes direct analog-block source events of the form
`@(cross(V(node)-constant, direction))` through project workflows. Frontend and
IR define source ownership, constant specialization, and immediate event bodies.
The ngspice adapter supplies qualified accepted observations; deterministic DES
executes the bodies. This does not promote full analog event semantics or the
M5.1 native ADC/DAC/DFF candidates.

Acceptance requires source spans, explicit endpoint proof, typed zero or constant
initialization, private strict-side history, exact arrival ordering, repeated
constant assignments, bounded same-time feedback, qualified native capability,
atomic publication, and offline evidence replay. Docker and Podman each repeat
physical probes and project cross-only/explicit-D2A workloads twice. Known-root
error and paired half-step difference must each be at most 1 fs under the stated
solver profile. Required prerequisites cannot be satisfied by optional skips.
See [the acceptance record](acceptance/source-cross-events.md).
