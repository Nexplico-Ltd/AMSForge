# AMSForge Architecture

## 1. Architectural Boundary

AMSForge is a compiler plus mixed-signal runtime, not an LLM
source-to-source converter.

Front-end language semantics and AMS-IR are backend-neutral. The selected
container, launcher, analog simulator, and model compiler are execution
dependencies outside that semantic boundary. IIC-OSIC-TOOLS, ngspice,
OpenVAF, Docker, and Podman must not determine what source constructs mean or
whether unsupported behavior is silently accepted.

``` text
                 +----------------------+
                 | Verilog-AMS Source   |
                 +----------+-----------+
                            |
                            v
                 +----------------------+
                 | Parser / Front End   |
                 +----------+-----------+
                            |
                            v
                 +----------------------+
                 | Semantic Analysis    |
                 +----------+-----------+
                            |
                            v
                 +----------------------+
                 |       AMS-IR         |
                 +-----+-----------+----+
                       |           |
             analog    |           | event
                       v           v
              +-------------+ +-------------+
              | Analog      | | Event       |
              | Lowering    | | Lowering    |
              +------+------+ +------+------+
                     |               |
                     v               v
              ngspice/VAF       DES Runtime
                     \               /
                      \             /
                       v           v
                    Co-simulation Runtime
                            |
                            v
                    Results / Verification
```

## 2. Major Components

### Front End

Responsibilities: - lexical/syntactic parsing, - AST construction, -
source locations, - symbol table, - supported-subset validation.

### Semantic Analyzer

Responsibilities: - type/domain classification, - process
classification, - dependency graph, - bridge discovery, - illegal
mixed-domain operation detection.

### AMS-IR

Backend-neutral representation of signals, analog contributions, event
processes, scheduled events, bridge semantics, parameters, and source
mappings.

### Analog Backend

Initial target: ngspice with supported Verilog-A/VAF flow.

The backend owns backend-specific netlist/model generation and
workarounds.

Invocation details, tool-specific compatibility handling, and generated
formats remain in backend adapters or lowering passes. They do not leak into
the parser, semantic analyzer, or backend-neutral AMS-IR.

### Event Runtime

M2.1 provides an event-only priority queue through `EventScheduler` with
`schedule`, `peek_next_time`, `pop_next`, and `trace_bytes`. It uses
integer ticks and deterministic delta/phase/sequence ordering. Source event
IR and assignments are connected at M2.2 through a backend-neutral schema 1.2
builder and executor. The builder checks eligibility and cross-process
dependencies before dispatch. The executor initializes parameters and
variable slots, schedules independent `initial` processes at tick zero in
source order, and commits blocking assignments in statement order. It uses
the M2.1 scheduler trace and retains source spans for runtime value errors.
Analog synchronization is not connected yet.

M2.6 extends the event builder and executor with plain recurring `always`
processes in schema 1.6. The builder and IR validator require a positive-delay
path through every complete body iteration. The executor owns one
continuation stack per process: `initial` retires after completion, while
`always` resets its continuation immediately in the current active dispatch.
The scheduler still owns tick, delta, phase, and insertion order. The executor
checks the next event tick before dispatch and drains all deltas and
nonblocking updates at an inclusive `until_tick` boundary before stopping.
The CLI requires this finite boundary for a recurring process and the event
publisher records it in the manifest when supplied. Publication preserves
the existing five-artifact atomic contract. This remains event-only behavior;
analog synchronization, edge/event sensitivity, and mixed-domain execution
are not introduced by M2.6.

M2.7 extends the backend-neutral event IR and executor with edge-triggered
`always` processes. Schema 1.7 carries a typed edge, watched integer symbol,
and source span. The executor subscribes in source order and detects
transitions only when blocking writes or NBA updates commit. Blocking edges
queue current-delta active work; NBA edges queue active work in the next
delta. Per-process waiting/queued/running state provides deterministic
coalescing and rearming, while the scheduler remains responsible for time,
delta, phase, and insertion ordering. Binary watched-value validation and
runtime diagnostics remain in the event executor; no backend-specific phase
or analog synchronization is added. The CLI reuses the existing inclusive
boundary and five-artifact atomic publisher. Analog synchronization and
mixed-domain execution remain future work.

A lightweight deterministic DES engine supporting the MVP event
semantics.

Conceptual queue entry:

``` text
(time, delta, priority, sequence_id, event)
```

M2.2's event-only CLI path publishes validated IR, final state, event and
assignment traces, and provenance atomically. It does not invoke OpenVAF or
ngspice. The pure-analog path continues through the analog backend with a
user testbench. Mixed-domain sources are rejected before either execution
path; analog synchronization and bridges remain v0.3 work.

Future changes to the ordering policy or additional phases require
specification and tests.

### Co-simulation Runtime

Coordinates: - next event time, - analog advance limit, - analog
threshold/crossing notification, - event execution, - bridge updates, -
convergence at the synchronization boundary.

M3.1 defines this boundary through `EventSession`, `AnalogAdapter`, explicit
bridge bindings, and `CosimCoordinator`. Physical time is an exact
`fractions.Fraction`; event delays multiply the configured tick period.
At each boundary the coordinator commits A2D values, drains DES phases and
deltas, applies changed final D2A values in binding order, then reevaluates
the adapter at the same time. Event-time grouping tolerance defaults to zero
and is independent of analog solver and waveform tolerances. DES dispatch
and cross-domain iteration have separate bounds.
Tolerance-grouped active events keep M2 phase behavior: zero-delay work, NBA
commits, and their edge activations inherit the parent's nominal ordering
bucket; NBA edge activations run in the next delta. Positive delays start from
effective execution time. An adapter cannot report a same-time arrival
without changing an A2D value.

The coordinator, DES session, and analog adapter run in one container.
Docker/Podman only launch the pinned environment; they do not coordinate
simulation. M3.1 validated ordering with a deterministic test analog adapter.
M3.2 adds an ngspice shared-library adapter behind the same backend-neutral
contract. Its stop/resume commands, external-source callbacks, and callback
time normalization stay inside `backends/ngspice`; they do not change
front-end semantics or generic coordinator behavior. This checkpoint uses
programmatic bindings with event-only schema 1.7 IR. Source-level bridge
compilation, mixed-domain IR/CLI, and the full CDR acceptance remain deferred.

### Verification Layer

Compares: - waveforms, - event traces, - lock/acquisition metrics, -
runtime diagnostics.

### Container Execution Layer

Containers provide reproducible development, CI, and reference execution;
they do not provide language or synchronization semantics. The current
profiles use the shared native runtime built directly from immutable Ubuntu
and fixed OpenVAF/ngspice inputs under ADR-026. The prior immutable
`hpretl/iic-osic-tools:2025.01` profile remains a historical reference,
with reproduction instructions in `docs/CONTAINER_RUNTIME.md`:

- `amsforge-dev` is the development/reference profile. Headless execution is
  the default; optional GUI or VNC access is development-only.
- `amsforge-ci` is the automated headless profile. It uses the same CLI
  contract and compatible backend tool identity without requiring a display,
  VNC, or an interactive shell.

Both profiles use `/workspace` for source and inputs and `/artifacts` for
generated outputs. Environment-manifest output records the profile, upstream
image tag and digest, tool identities, source revision, and configuration
hashes. Docker and Podman are interchangeable launchers for this contract;
launcher-specific behavior must not alter compiler, runtime, or verification
semantics.

The container entrypoint preserves `amsforge env` for provenance and routes
other commands to the installed Python CLI. The CLI provides `amsforge
analyze`, AMS-IR compilation, pure-analog backend artifact generation, and
M1.4 `amsforge simulate`. The simulation adapter invokes OpenVAF and ngspice,
captures their outputs, records input/tool/runtime provenance, and atomically
publishes a completed run directory. The user-supplied testbench owns circuit
connections, stimulus, and analysis. Frontend support classifications do
not imply executable support. M1.4 covers pure analog execution; M2.2 adds
the separate event-only time-zero path. Mixed-signal synchronization remains
a later runtime responsibility.

## 3. Agent Architecture

``` text
Codex CLI / AI Agent
        |
        v
AMSForge Skill
        |
        +--> analyze
        +--> compile
        +--> simulate
        +--> verify
        +--> explain diagnostics
        |
        v
Deterministic AMSForge Toolchain
```

The agent orchestrates; it does not define simulation semantics.

## 4. Extensibility

Future backends may include other SPICE engines, Verilog-A
implementations, or external event simulators. The AMS-IR and runtime
contracts should prevent ngspice details from becoming front-end
semantics.

Replacing the container base, container launcher, or analog backend requires
adapter and validation work, but must not require redefining front-end
semantics. Acceptance evidence must identify the exact execution environment
used so backend changes remain reviewable and reproducible.

## M3.3 Mixed Compilation Boundary

A strict bridge configuration reader feeds the backend-neutral mixed builder.
Schema 1.8 stores source-mapped analog/event processes and bridge semantics;
ngspice node/source names stay in backend configuration. Validated immutable
projections reuse existing analog lowering and schema 1.7 event execution.
The production runner compiles OpenVAF, explicitly loads OSDI into the selected
shared library, and invokes the existing coordinator. CLI handlers route work;
they do not define scheduling or translation semantics. See ADR-013 and
MIXED_SIGNAL_CONFIGURATION.md for pinned backend model loading.

## Restricted Analog Derivative Boundary

The frontend prepares only reserved standard-header directives while
preserving source positions, then parses K/p literals directly. Source
context checking and independently loaded IR share the backend-neutral
analog_derivatives expression grammar and coefficient evaluator. Schema 1.9
adds a ddt node; schema 1.8 admits it in analog processes (ADR-049). The ngspice adapter
renames voltage probes and renders ddt without redefining it. OpenVAF/ngspice
provide reactive equations, solver state, and time integration; AMSForge
implements no finite-difference approximation. Benchmark measurement helpers
are independent validation code, not compiler or runtime semantics.

## Explicit Scalar Hierarchy Elaboration Checkpoint

The project parser feeds a backend-neutral typed connectivity graph. Each
instance specializes immutable numeric parameters before executable-subset
checking. Electrical nets and scalar integer event connections are unified
by canonical declaration order, without source-string rewriting. Event input
aliases share one state slot with their owner; distinct process writers and
output drivers are rejected. Input contribution restrictions are checked
before aliasing so hierarchy cannot erase local port direction rules.

ElaboratedDesign carries flattened immutable syntax, original captured source
bytes, instance/symbol aliases, and InstanceOrigin/NodeOrigin records. Origins
retain original source spans and override locations for every specialization.
Transparent block wrappers are normalized without changing statement order.
Canonical internal identifiers use declaration indices, avoiding collisions
between instance paths and legal underscores in source names. Unused module
source declarations are checked for invalid local declarations/references.

This checkpoint is a Python elaboration API, not yet executable project CLI
support. Extended timing, bridge, IR, and physical acceptance follow separately.

### Project orchestration and streaming publication

`project_commands` captures explicit input, invokes elaboration and validated
IR building, and orchestrates existing backend/runtime services. Analysis may
validate an unbound mixed design, but independently executable IR always repeats
full bridge validation. Backend-only derivative-to-deck state-node mapping lives
in ngspice lowering/orchestration; it does not alter frontend connectivity or
language eligibility. Only validated derivative-backed top ports become trusted
model state nodes after binding the actual N1 instance.

Private staged `TraceSink` files serialize ordered NDJSON using bounded batches
of 1024 records. Project execution injects sinks into schedulers, sessions,
coordinators, and selected ngspice observation callbacks. Consumed callback
samples are drained, duplicate histories are disabled, and complete messages are
streamed with a bounded diagnostic tail. Existing API callers retain in-memory
behavior. Success finishes streams before atomic no-replace directory publication;
any failure closes sinks and removes the private stage.

Project observation streaming verifies the dedicated shared library's
`circuit-scoped-save-none-v2` manifest before native startup, removes the deck's
save declarations, and generates exactly one `.save none`. ngspice collects
all eligible vectors while retaining only their latest value, so native output
storage is bounded by circuit size through every pause/resume. The downstream
patch resets the storage mode at a new circuit load and clears a released source
information pointer at quit; unrelated analyses switching modes within one
loaded circuit remain outside the supported storage contract.

Python callbacks retain configured A2D, sampled-real, and validated state-node
observations. The shared boundary filters unrequested vectors before finite-value
validation; required time and voltage records still fail on missing or nonfinite
values. Drained callback queues and streamed sinks avoid duplicate histories.
Default in-memory API execution keeps existing save declarations and history,
requires no storage manifest, and validates its complete native callback payload.
The backend-only `storage_capability` property returns an independent copy of
verified evidence for streamed execution, or `None` for ordinary execution.

Native output callbacks do not identify rejected solver trials. The existing
monotone observation filter is preserved; the precise origin of earlier-time
records requires native tracing. Endpoint normalization and event grouping
budgets are unchanged. Storage selection does not change circuit equations,
frontend eligibility, or the IR schema, and storage-probe success alone is not
closed-loop acceptance.

The ngspice adapter releases completed frontend command control nodes through
`ngSpice_Command(NULL)` after each synchronous resume worker has returned and
joined. This clears command memory rather than resetting circuit state, saved
waveforms, or active stop conditions. Clearing while a native background run is
active or awaiting its start callback is rejected. Background run/resume
commands mark a launch pending before entering the native command; waiting
covers both pending launch and execution through the exit callback. Close
waits for a pending start before halting, and fails explicitly if that start
is not observed. Ordinary shared-library command callers retain explicit
control over this operation.

Callback name decoding and normalization use bounded 256-entry caches of copied
bytes/strings. Numeric observations, time stamps, source providers, and native
pointers are never cached; payload name changes and source rebinding still use
current data. Each trace sink reuses one JSON encoder under its existing lock,
with the same canonical encoding, finite-value checks, and bounded row buffer.

The adapter retains the native-double representation of its active rational
stop limit until that limit changes. Sync callbacks reuse this representation,
and a data callback at that exact native double retains the rational endpoint
without first constructing a discarded binary Fraction. Other timestamps keep
their exact binary Fraction identity. Each shared data callback builds a fresh
owned value dictionary before invoking the adapter; no second shared-layer copy
is needed. The adapter still takes its own normalized observation snapshot.

The pinned CI runtime sets `OMP_NUM_THREADS=1` before native library loading.
This fixes the OpenMP default inherited by newly created resume workers; it does
not claim that every native thread or initial circuit-setup team has size one.
The upstream `spinit` setting remains intact. Environment and mixed project
manifest evidence record `openmp_num_threads` as the actual environment value,
or `not configured: runtime default` when unset.

## Dedicated ngspice Storage Build

Streamed project runs verify and load a dedicated ngspice 44.2 shared library
with circuit-scoped latest-value storage. The pinned source revision,
downstream patch, configure arguments, installed manifest, and binary digest
are checked as build identity. The native patch resets `.save none` only when
a new circuit is loaded and clears a stale source-list tail during shared
`quit`; it does not reset storage at output-plot recreation or between pauses.
The backend clears completed top-level command history after a synchronous
resume worker has joined, which releases frontend command nodes without
resetting circuit or waveform state.

This build choice supersedes ADR-011/013's original shared-library identity;
their adapter, OSDI-loading, and synchronization decisions remain unchanged.
Ordinary shared-library sessions keep their normal save declarations and
history. Streamed execution requires verified capability metadata. Mode
switching within one loaded circuit is unsupported. See ADR-016 and the
six-run adapted CP-PLL evidence in
`docs/acceptance/cp-pll-adapted-closed-loop.md`.

## CDR Circular Integral Backend Correction

ADR-020 retains schema 1.11 circular-integral semantics in frontend and IR.
The ngspice lowering pass allocates one private native `idt(f,0.0)` state
per operation, adds constant initial phase, and computes algebraic modulo.
State identities, source spans, and instance origins survive into generated
backend metadata and project manifests. Conditional integral evaluation is
rejected. Backend-only `idt` and `floor` records do not expand source language
support. The pinned native `idtmod` failure remains separate characterization;
corrected generated-model qualification and full CDR acceptance are physical
gates, not consequences of compilation success.

## Saved CDR Verification Boundary

`cdr_evidence` captures original input bytes inside the staged CDR run before
publication. `verification.inputs` rebuilds source-mapped IR from those saved
bytes, preserving recorded diagnostic locations without reading original paths.
`verification.reference` validates the explicit independent reference bundle;
installed verification never imports benchmark generator code or starts a
native simulator. The reference measurement and generator remain frozen.

`verification.measure` adapts change observations to established signal state,
filters initialization from edges, measures half-open windows and recovered
decisions, and uses actual fixed-grid Vctrl. Inclusive endpoint records remain
structurally checked; no phase samples or resampling are fabricated.
`verification.compare` applies all six families and both Vctrl inequalities.

Schema 1.0 results retain every check, DUT/reference measurement, consumed
artifact hash, exact comparison-policy bytes, and separate execution/verifier
identity. `verification.result` validates schema and measurement/check/status
consistency; `verification.report` renders saved results without original
inputs. Original policy bytes bind the embedded policy to its reference hash.
Hash consistency is not signed attestation. Activity-summary validation permits
at most 32 ULP of accumulation rounding across Python versions; numerical
acceptance limits are unchanged.

`verification.publish` atomically creates new destinations without replacing
existing ones. Valid numerical failure publishes a complete result and returns
1; malformed or unsupported input returns 2 without a result. Reporting a
failed verification succeeds with exit 0. This boundary supports the frozen
nominal profile only; physical correlation qualification remains a separate
gate.

### Solver execution evidence and verification schema 1.1

Explicit ngspice project precision belongs to the backend, independent of
frontend and bridge semantics. A strict original-byte solver profile owns
RELTOL, ABSTOL, and VNTOL; the generated control deck and current-option listing
at time zero are saved with manifest hashes. A shared pure deck preparer lets
saved-run verification rebuild actual controls from captured inputs without
native execution. Verifier identity includes these backend validation modules.

Verification schema 1.1 embeds profile bytes and requested/observed settings,
with artifact hash bindings. Default/legacy precision is `unrecorded`.
Standalone report validates embedded values and bindings; it cannot reparse
unembedded native listing bytes or regenerate an unavailable runtime deck.
These hashes describe provenance, not signed attestation. Report also accepts
schema 1.0 with its existing validation contract. The six correlation families
and frozen measurement/comparison rules remain unchanged.

### External excitation startup and saved provenance

The ngspice backend coalesces same-time external-source changes by comparing
their final values with the values used by the last native advance. A dedicated
downstream ABI marks a circuit-scoped pending discontinuity only at an accepted
positive-time transient pause. The next resume selects first-order startup
before state rotation without changing accepted solution or integration
history. Generic scheduling, frontend semantics and AMS-IR remain independent
of this backend mechanism.

`backends.ngspice.discontinuity` verifies the separate native binary sidecar and
provides pure recorded-evidence validation. D2A initialization resolves the
configured native path once, verifies that binary, and loads the same absolute
path for both ordinary and streamed execution. New execution manifests copy
`ngspice_discontinuity_capability`; verification schemas 1.0 and 1.1 validate a
present block against the recorded native-library digest without reading the
live library. Absence remains valid legacy evidence and reports `not recorded`.
Verifier identity includes discontinuity and storage validation dependencies.
Capability hashes describe provenance, not signed attestation or physical
qualification. All six frozen correlation families still decide acceptance.


## Refined Model-Output Clock Trips and Conditioned Phase

The ngspice backend arms proven model-output trips in circuit-owned native
monitors and rejects crossing trials before acceptance until their bracket is
at most 0.1 fs. Accepted callback times and native feedback history stay
coherent. Normal step growth resumes after a refined trip, without changing
maximum step, solver tolerances, frontend semantics or DES ordering. The third
pinned patch and `.crossing.json` bind this behavior to the actual native
binary. Publication and saved-run validation check the recorded strategy,
resolution, endpoint inventory and capability (ADR-023).

Full-horizon diagnosis also identified loss of precision when fine crossing
steps integrate a large constant carrier frequency in an unwrapped state.
For additive integrands with exactly one provably time-invariant operand,
backend lowering uses the exact identity
`integral(c + g(t)) = c*$abstime + integral(g(t))`. It still emits one zero-origin
native integral and algebraic modulo, preserves source IDs/spans/origins, and
keeps frontend IR unchanged. Parameters and arithmetic composed entirely of
parameters/literals are time invariant; local analog variables are not inferred
constant. Other integrands retain the previous lowering.

Conditioned artifacts use `constant-frequency-split-integral-modulo-v2` and
record the original constant operand IR identity. Saved v2 runs are checked
against deterministic re-lowering of captured source IR; legacy v1 runs remain
readable. Full execution qualification is separate from algebraic equivalence
and recorded capability. The frozen reference has an independently reproduced
phase-reset defect; its replacement requires explicit authorization and new
qualification rather than changing data to hide a DUT failure (ADR-024).

## Minimal M4.1 Execution Environment

ADR-026 supersedes the IIC-OSIC profile base for new required builds. A common
native toolchain stage builds OpenVAF and baseline/production ngspice, and a
small runtime stage retains only execution libraries, Python, provenance
utilities and notices. Both installed profiles share its input-keyed identity.
The production library path and capability sidecars remain unchanged; legacy
comparison uses `/opt/amsforge/tools/ngspice-baseline/lib/libngspice.so`.
Current environment inspection verifies the built file record, copied source
lock and native input digest. Historical manifests and accepted physical
evidence retain their original source/image/native identities. This migration
changes execution dependencies and provenance rather than compiler semantics;
physical compatibility and standard-runner capacity require measured gates.

### Optional external benchmark boundary

CP-PLL source is external user-provided input under ADR-027. Test infrastructure
resolves `AMSFORGE_CP_PLL_SOURCE_DIR` and checks recorded model hashes; production
compiler/runtime code continues to consume explicit source inputs and enforce
the deterministic supported subset. No model downloader, Git submodule, or
implicit transformation is part of the compiler. Independent capacitor and
native capability tests retain their bundled fixtures and required checks.

### M5.1 native lowering investigation

The repository-only `scripts/m51-native-ngspice.py` experiment selects
`external` or `native` explicitly. Capability evidence binds the actual
production library, installed code-model hashes, source lock and configure
arguments. Each model probe runs in an isolated child; bundles and reference
outputs publish through the existing atomic no-replace helper.

The initial ADC/DAC/DFF candidates have no qualified native source mapping.
Pure eligibility revalidates mixed IR, configuration equality and deck bindings,
then rejects with source spans or configuration pointers. Native selection cannot
fall back to external execution. Separate external reference runs consume
captured input bytes and retain their original path/hash correspondence.

Native-double node history is available, but it does not supply source assignment
multiplicity, active/NBA/delta identities or nullable integer initialization.
No native execution, comparison or performance module is admitted on this
no-go branch. Public CLI, IR schemas, frontend semantics and the ordinary
co-simulation backend retain their existing contracts. See
[the feasibility record](acceptance/m51-native-feasibility.md) for physical
counterexamples, observation limits and unmet milestone exit criteria.

### Restricted source cross partition

Schema 1.12 retains backend-neutral source cross descriptors, source aliases,
body processes, source spans/origins, and explicit owned-state initialization.
Analog projection excludes event bodies and owned scalar state; runtime
projection retains the source monitor inventory. Domain `none` scalar storage
does not override explicit cross ownership. Continuous equations cannot read
or write this state. Digital consumers may read it; feedback uses explicit D2A.

The ngspice lowering adapter resolves canonical aliases to proven voltage
contributions and concrete OSDI port connections before loading tools. Native
strict-side monitors refine converged unaccepted crossing trials, preserve
accepted history through pauses, and share the 64-slot budget with A2D. Backend
notifications carry actual accepted time and observation identity. Source bodies
remain deterministic runtime code. Qualification binds binary, pinned source,
patch, build probe script, and physical probe evidence.

Parent publication and offline verification recompile captured source/config,
validate capability and waveform evidence, reconstruct cross notifications, and
replay event assignments/state. They do not authenticate coherently replaced
bundles or independently re-solve analog equations. See ADR-029.

Runtime source projections carry separate `cross_electrical` declaration proof;
empty analog/port lists never authorize an untyped monitor reference. D2A
monitor outputs require conservative backend dataflow proof of held state.
Offline replay derives bridge observations from accepted voltages, executes the
existing coordinator, and compares its complete synchronization output. Source
captures use an isolated `inputs/sources/` namespace and preserve logical versus
resolved identity without consulting original files during verification.

## Passive probe selection (M6.1)

`amsforge.probes` consumes captured elaboration and validated AMS-IR through a
frozen observation context. The context lazily caches an immutable inventory;
elaboration retains original connectivity representatives, port directions, and
source spans. Public signal IDs hash source-level entity keys, independent of
generated declaration indices and diagnostic file locations. Ports and connected
aliases are views, while explicit bridge relations retain separate identities.

Typed selectors and strict YAML/JSON requests share one resolver and frozen
operation registry. Deduplication preserves selection provenance. Required
participant roles drive static adapter checks; event state slots and proven
ngspice observation bindings are declared without execution. Native node names,
solver access details, and deck-dependent fingerprints belong to adapters.

Validation publishes either a complete logical plan, aggregated errors, or a
separate pending candidate. Versioned strict artifact readers check typed record
content and canonical integrity. Fresh revalidation resolves selectors against
the current context and adapter environment, including when stored fingerprints
claim equivalence. Material selection, operation, policy, or binding changes need
explicit content-bound whole-diff approval. Approval records detect inconsistent
content but provide no authentication. Read-only inventory metadata has separate
minor-version forward compatibility.

This layer never writes model state, introduces triggers or solver stops, or
records observations. M6.2 owns capture and export. See [PROBES.md](PROBES.md) for
the public contracts and qualification boundary.

M6.2 uses strict policy and fresh bindings in `probes/recording`, optional
backend-neutral event/transfer hooks, and a bounded deterministic gzip sink.
Native voltage capture remains in the ngspice adapter. Supervised workers consume
captured input bytes and validate authoritative artifacts before publication.
Offline CSV streams all observations. Direct libfst FST export preflights exact
binary-event times, then streams final values per physical time to a verified
isolated helper. Both passes verify stream integrity. Exports use atomic
no-replace publication, and a native reader checks generated FST.


## Offline observation inspection (M6.3)

`probes.inspection` consumes completed M6.2 recordings and optional saved
assignment, synchronization, IR, origin and manifest artifacts. It snapshots and
hashes fixed input names, exhausts the recording reader, and validates explicit
commit/transfer links before exposing results. Source locations come from saved
metadata and IR; inspection does not elaborate original inputs or load a simulator.

A private SQLite index preserves exact rational coordinates, global commit
ordinals and original capture order while bounding memory. Requested snapshots
retain separate requested and actual native coordinates. Same-coordinate capture
order does not establish cross-domain causal order. Candidate ambiguity and
unavailable historical hash bindings remain explicit in text and JSON output.

Renderers stream to a private spool. Input changes and malformed hidden records
prevent successful publication; file output uses atomic no-replace publication.
Stdout delivery follows validation but cannot promise transport-level atomicity.
Existing recording/export contracts and runtime semantics remain unchanged.

## Performance baseline and profiling (M7.1)

The repository `scripts.performance` runner materializes deterministic workloads
and launches fresh production CLI processes sequentially. It measures external
wall time and observed process ancestry, independently of the runtime's resource
supervision. Sampled resource coverage and missing observations remain explicit.

Private `performance` contracts, collectors and reporting do not define compiler
or scheduler semantics. Optional fixed-name timer/counter aggregates propagate
through captured job schema 1.2 to the mixed worker; disabled jobs retain 1.0/1.1.
Worker telemetry is digest-checked and transferred outside simulation results.
Native callbacks retain their owning collector across threads. Separate parent
and worker profiles avoid mistaking parent orchestration for runtime costs.
Optional `trace.finish`, `trace.fsync` and `recording.fsync` scopes expose final
trace/recording durability work in the owning process. Ordinary execution does
not activate these diagnostic timers; sink flushing, synchronization, error
handling and publication semantics follow the existing pipeline.

Reports validate semantic results and preserve failed trials before atomic
no-replace publication. Ordinary distributions exclude warmups and diagnostic
trial modes. Native-call inclusive time is not pure solver time. See
[PERFORMANCE.md](PERFORMANCE.md) for measurement boundaries and limitations.

Event-only project simulation passes its validated design, IR and resolved
configuration directly into in-process execution, avoiding a second preparation
of the same captured bytes. Reuse lasts for one invocation; there is no global
design cache. Mixed execution retains its captured job bundle and independent
worker preparation, and releases the unused parent design before supervision.

## M7.3 optional Rust event core status

M7.3 is complete: ADR-030 adopts the optional event-only Rust engine after
revision `bdabc01` passed the frozen correctness, performance and memory gates
in Docker and Podman. Python remains the reference engine; ADR-033 defines the
current domain defaults. See
[M7.3 acceptance](acceptance/m73-rust-event-core.md).

Engine selection permits explicit overrides (`--event-engine python|rust`) with no fallback; the Rust core
owns the queue, state and process interpretation for eligible event-only programs, while
front-end semantics and the Python reference stay independent of it. Mixed and analog
execution remain on Python.

The qualified M7.3 private protocol 2 renders canonical trace bytes in Rust from templates derived
from the Python sink encoders. Bounded frames transfer watched commits, while the
adapter checks batch invariants and commit continuity. Differential tests retain
byte-identical traces, state and recordings. Unsupported constructs are rejected
recursively, including unchosen branches, with source-mapped diagnostics.

## M7.2 trace and recording optimization status

The first bounded optimization unit reuses validated observation-encoding setup
per recording sink and writes joined trace batches within the existing 1,024-row
bound. Canonical encoding, validation, locks, gzip settings, chunk boundaries,
publication and simulation artifacts remain unchanged. The full Docker and
Podman comparison passed all 14 wall-regression and RSS budgets, but missed the
frozen event-probes-16 and mixed-probes-16 improvement targets in both launchers.
This unit remains unaccepted; the candidate is isolated pending a separately
scoped follow-up. See [M7.2 acceptance](acceptance/m72-trace-recording.md).

## M7.4 adopted compatibility expansion

The adopted implementation adds protocol 3 and project event IR 1.10/1.11
checked arithmetic/bitwise operations, computed delays, captured transport
updates, multi-term/change triggers and ADR-019 ownership. Rust owns these
operations; Python still validates/lowers input and consumes bounded frames.
The frame structure and canonical public artifacts remain unchanged.
Saved protocol 2/3 evidence is validated independently of the live extension;
the frozen M7.4 live interface required protocol 3.

ADR-032 adopts this expansion after the complete ADR-031 re-qualification passed
the baseline, compatibility and shared-code regression gates in Docker and
Podman. The original no-go remains historical evidence for its original protocol.
At the M7.4 checkpoint, mixed/analog dispatch and IR 1.12 were outside the
Rust subset. ADR-034 extends the project mixed scope below. See the
[M7.4 acceptance record](acceptance/m74-rust-event-parity-adr031-20261019.md).

ADR-033 resolves an omitted simulation engine after domain classification:
event-only inputs select Rust. Its historical mixed Python default is superseded
by ADR-036: supported project-mixed execution selects the native Rust worker.
The CLI and public simulation APIs share this policy. Explicit Python execution
does not load the Rust extension. Unavailable/incompatible or unsupported Rust
fails without retrying on Python. ADR-033 initially rejected explicit mixed/analog
Rust execution; ADR-034 adds the qualified project mixed scope below.
The optional native package remains separate from the pure Python base package.
Low-level Python execution and co-simulation sessions remain the reference.
ADR-035 introduces a standalone Rust/ngspice executable-only worker image.
The Python parent prepares immutable jobs, owns supervision and verifies sealed
outputs; the worker invokes OpenVAF and loads ngspice without Python. Installed
Docker and Podman tests pass on ordinary prepared mixed jobs with zero or sixteen
probes, including byte-identical Python reference outputs. Fresh 2026-10-23
Python-free worker images passed the full 4096 UI nominal CDR profile (all six
reference families), the six-case installed source-cross matrix with and without
recording, and the full 40 us CP-PLL worker profile with repeated nominal trials
and the unchanged 2 ps refinement comparison. A syscall trace of the complete
worker child tree for each source-cross case records no Python executable. The 2026-10-26 audit completes the frozen development comparison with 1,920
valid trials and zero issues. ADR-036 adopts native mixed defaults and archives
Python/hybrid feature development; the historical official acceptance flag
remains separate from this owner-approved development adoption.

## Explicit Rust mixed execution (ADR-034)

The current optional extension uses private protocol 4 for both integer and
physical sessions. The shared Rust interpreter owns exact rational physical
scheduling, state, atomic bridge commits, cross activations and bounded output.
`PhysicalSession` selects the Python reference or Rust adapter; one Python
`CosimCoordinator` retains arrival sampling, ngspice coordination and iteration
limits. Physical queue keys never use a binary64 time conversion.

Explicit Rust selection is available for supported project mixed execution,
including schema-1.12 source cross projections. Pure analog and legacy raw-source
mixed Rust execution remain rejected. Event-only defaults to Rust; supported
project-mixed defaults to Rust native under ADR-036. Explicit hybrid execution
is retained as a frozen reference. Missing/incompatible native code fails without fallback.

Captured job schema 1.3 carries the selected engine and recording/measurement
policies. Historical descriptors decode as Python. The parent verifies returned
Rust identity before publication. Saved protocol 2/3/4 provenance can be inspected
without loading Rust; source-cross verification replays with Python and validates
recording agreement. The earlier M7.3/M7.4 sections describe their frozen protocols
and qualified scope, not the current live interface. See
[qualification](acceptance/rust-mixed-cosimulation-20261019.md).
