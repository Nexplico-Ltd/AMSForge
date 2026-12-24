# M7.3 Conditional Rust Event Core Investigation

Date: 2026-10-16
Status: Written specification approved by the owner on 2026-10-16, including the
project IR 1.10 correction. The owner approved the implementation plan and native execution on 2026-10-16.
Implementation is complete and reviewed once; no performance matrix completed, so adoption remains unqualified (see docs/acceptance/m73-rust-event-core.md).
Milestone: M7.3, first conditional Rust acceleration investigation

## Purpose and accepted intent

Reduce complete execution time for event-dense simulations by investigating a
Rust event execution core. The owner selected dense event execution over probe
recording as the priority, then selected a core owning the queue, instruction
execution, and state rather than a queue-only extension. Keep Python as the
reference implementation and default engine. Determine adoption or no-go from
complete workload measurements and equivalent deterministic behavior.

The approved primary targets are at least 20% lower ordinary wall-time medians
for both `event-delay-1` and `event-horizon-200000`, independently under Docker
and Podman. All 14 existing scenarios retain wall and memory regression budgets.
Failure to meet the criteria is a valid investigation result, not permission to
relax the targets or expand into mixed execution.

Authoritative context is `docs/DECISIONS.md`, `docs/PRD.md` Sections 4 and 10,
`docs/ROADMAP.md` v0.7, `docs/ARCHITECTURE.md`, `docs/AMS_IR_SPEC.md`,
`docs/PROBES.md`, `docs/PERFORMANCE.md`, and the M7.1/M7.2 acceptance records.
ADR-027 and ADR-028 retain their external benchmark and CI boundaries.

## Existing evidence and baseline

M7.1 qualified the fixed 14-scenario matrix. The first M7.2 trace/recording unit
passed correctness and regression gates but missed its improvement targets.
Preserve its commits, evidence, targets, and incomplete status. M7.3 does not
retroactively qualify that unit or complete v0.7.

Saved candidate Docker diagnostics for `event-delay-1` contain 680,034 DES
dispatches and 1,960,098 trace encoding calls. Call paths include instruction
dispatch, value commits, queue operations, and trace production. Instrumentation
and cProfile add overhead; their durations are neither ordinary timings nor
disjoint wall-time partitions. Parent cProfile thread attribution is uncertain.
These records motivate the candidate without proving a Rust speedup.

Use the current M7.2-derived source state as the common implementation base.
At qualification, build both engines from the same clean candidate revision and
the same installed Python distribution and native inputs. Measure a fresh
Python control and Rust candidate; historical M7.1/M7.2 samples provide context
only and are not pooled with the new comparison.

## Supported scope and the project IR correction

Support validated, event-only IR schemas 1.2 through 1.7 with their existing
semantics:

- scalar integer/real variables and numeric parameters;
- initialization, literals, references, unary plus/minus, and checked addition,
  subtraction, and multiplication;
- blocking and nonblocking assignments, including captured NBA values;
- fixed nonnegative integer delays and next-delta zero delays;
- numeric conditions, comparisons, short-circuit boolean expressions, and case;
- initial processes, recurring delayed always processes, and single binary
  posedge/negedge processes with their existing coalescing and rearming rules;
- inclusive finite horizons, drain-to-empty initial execution, and resumable
  sessions with deterministic snapshots.

Repository inspection during specification writing found a necessary correction
to the conversational schema list: the performance runner uses project input,
and `ir/build_project.py` emits schema 1.10 even for the selected basic event
workloads. Accept event-only schema 1.10 when a recursive eligibility check proves
that every executable node belongs to the subset above. Preserve project origin
identity and the applicable schema 1.10 runtime rules, including positive-progress
checks and pending edge activation behavior; do not relabel or downgrade the IR.
This schema correction is explicitly included in the written-spec review.

Reject all other schemas and out-of-scope executable nodes before dispatch.
In particular, computed delays, delayed captured updates, extended arithmetic
operators, multiple/change sensitivities, analog processes, bridges, and source
cross execution are outside this first unit. A schema number alone never proves
eligibility. The eligibility walk covers declarations, initializers, expressions,
all branches, process triggers, and statements, including unreachable branches.
Reject invalid IR through the existing validator before engine eligibility.

Do not recognize the benchmark source text or substitute a workload-specific
algorithm. Execute the declared subset for arbitrary eligible inputs.

## Architecture and ownership

### Python preparation

Python retains source parsing, semantic analysis, elaboration, public IR building
and validation, probe preparation, configuration validation, and publication.
A deterministic lowering pass translates validated eligible IR into a private
versioned instruction format with symbol, process, statement, expression, and
source-location tables. Stable IDs map each instruction and runtime failure back
to the original source span and project origin. This format is not a public IR
schema or an additional accepted source language.

The Rust constructor validates the instruction format, indices, operand types,
and version rather than trusting arbitrary Python objects as executable input.
Lowering/setup and construction occur inside the measured CLI boundary.

### Rust session

Rust owns variable initialization flags and values, process continuations, queue
entries, insertion sequences, current dispatch context, pending NBA values,
edge subscriptions/status, dispatch limits, horizon, and terminal status.
Use deterministic tables and explicit ordering; hash-map iteration cannot decide
execution or output order. The core executes multiple events per Python call.

Operations provide initialization state, bounded advancement through an inclusive
horizon, next scheduled time, snapshots, and terminal close. A private adapter
supports the production event-only project route and differential session tests.
The existing Python `EventSession` remains the reference API; arbitrary user
callbacks and custom scheduler factories are not redirected into Rust.

### Bounded transfer and Python output

Return one ordered stream of tagged event, assignment, and passive commit
records. The adapter replays it into the existing trace sinks and recorder,
preserving assignment-before-observation order, global commit sequence, event
insertion sequence, and every committed same-value write. Initial observations
are emitted before dispatch in the existing signal order.

Default advancement limits are 4,096 completed dispatches, 1,024 output records,
and 1 MiB of transfer payload per call. Stop at the first applicable limit or
the requested horizon. A continuation can pause between instructions within a
dispatch without creating a scheduler event or changing dispatch counters.
Oversized individual records transfer alone, retaining existing input/record
validation rather than introducing a new language or trace-size restriction.
Transfer memory is bounded by the configured batch and largest admitted record,
not run duration. Queue, process, and pending-update memory remain proportional
to live runtime state. Do not retain a second full trace or observation history.

A completed batch must be replayed before the next advancement. Output consumers
are passive and cannot change simulated state. On replay failure, close the core
terminally and stop delivery. If execution finds a runtime error after a valid
prefix, return that prefix followed by its structured error; replay the prefix
before raising the mapped Python exception. No later records may be emitted.
Snapshots become externally visible only after the returned batch is drained.

Keep canonical JSON serialization, source mapping, observation validation,
compression level/metadata/chunking, sink locks, fsync, and atomic publication
in their existing Python components. Boundary transfer, object construction,
record replay, recording, and serialization costs count in full-workload timing.

## Semantic and failure contracts

Order events by exact tick, delta, phase, and insertion sequence. Preserve active
and NBA ordering, next-delta scheduling, stable duplicate event IDs, and future
tick reset. An inclusive horizon drains all eligible work at that tick and never
dispatches a later event. Pause/resume and batch-size changes must not affect
results. Preserve the existing pending-NBA identity behavior rather than silently
repairing or reinterpreting it during the port.

Use signed 32-bit checked integer value arithmetic with the same intermediate
checks and diagnostics as Python, including minimum-integer literal handling.
Use finite binary64 real arithmetic with identical evaluation order, promotion,
integer conversion, and signed-zero behavior. Do not fuse operations or enable
fast-math transformations. Match real-to-integer conversion and overflow errors
through differential boundary tests.

Ticks, deltas, and insertion sequences retain Python's arbitrary-precision
nonnegative integer semantics; machine-word overflow must not truncate or wrap.
Preserve existing CLI decimal-conversion limits separately from runtime capacity.
Tick representation must never impose a new unsigned-64-bit execution ceiling.

Match initialization, uninitialized-read failures, short-circuit behavior,
binary watched-value checks, dispatch-limit boundaries, diagnostic messages,
exception categories, and source spans. Invalid preparation must not mutate a
session. Runtime failure makes it terminal, and later resume fails clearly.
Preserve the reference session's observable failure prefix in differential tests.

Rust errors and panics must not cross the extension boundary unchecked. Map a
panic or malformed transfer to a terminal engine failure and existing cleanup.
I/O, observation validation, compression, and finalization errors cannot publish
a completed result or replace a pre-existing destination. This unit does not
claim to fix pre-existing persistent cleanup failures disclosed by M7.2.

## Engine selection, provenance, and packaging

Add explicit `simulate --event-engine python|rust`, defaulting to `python`.
Support selection on eligible event-only project and single-source simulation
routes. Reject explicit Rust for mixed/analog execution, unsupported IR, missing
extension, incompatible private protocol, or incompatible extension version.
Never fall back silently. Existing implicit/default Python mixed routes retain
their behavior, and extension imports remain lazy.

Provide the extension as the optional `amsforge-rust-runtime` distribution,
exporting `amsforge_rust_runtime`, with a PyO3 binding and maturin build. Keep the
base AMSForge package installable and usable without Rust or this distribution.
The extension version must match the base package and expose a private protocol
version. Pin the Rust toolchain, build backend, direct/transitive crate inputs,
and required build dependencies before implementation qualification; commit the
toolchain declaration and Cargo lockfile. Build locked inputs and retain source,
compiler, target, extension digest, and wheel digests in qualification evidence.

First qualify Linux x86_64 and the pinned Python 3.12.3 container environment.
Do not claim a Rust wheel/support matrix for other platforms or Python versions
without separate evidence. Pure Python retains its existing supported versions.
The sdist must contain extension source/build/license inputs; generated binaries,
target directories, and qualification artifacts are excluded from source control.

Completed Rust runs add an optional versioned `event_engine` manifest block with
engine, distribution version, protocol, and extension SHA-256. Python runs retain
legacy manifest shape. Readers validate a present block and treat its absence
as legacy provenance, without inferring Rust execution. Benchmark trial evidence
records requested/actual engine and extension/build identity. Keep manifests
truthful; do not erase provenance differences to obtain artifact equality.

## Differential and integration qualification

Inspect and reuse scheduler, event-value, executor, delay, condition, always,
edge, session, observation, trace, and publication tests. Add Rust comparisons
for every declared construct and schema-specific rule. Exercise integer/real
boundaries, signed zero, large ticks/sequences, nested conditions, source-ordered
ties, NBA capture, zero delays, edge coalescing, dispatch limits, and failures.
Use deterministic generated instruction/source combinations in addition to
handwritten cases; keep their seed and input with failure evidence.

Compare complete state, ordered records, and diagnostics. Vary batch limits down
to one record and interrupt inside a dispatch. Compare one-shot and repeated
resume with both engines. Verify bounded transfer under long runs, initialization
ordering, same-value observation sequences, independent sessions, and terminal
behavior after replay, encoding, write, flush, compression, and fsync failures.

For successful identical inputs and pinned dependencies, require byte-identical
event/assignment traces, state JSON, uncompressed observations, and compressed
recording bytes. IR and origin maps must agree except for explicitly enumerated
private staging-path differences; retain and validate source names/spans.
Manifest differences must be limited to declared engine/environment/run identity
and consequent hashes, with each actual manifest validated independently.

Run installed-package event-only integration, optional-extension absence and
version/selection failures, clean wheel/sdist installation, and supported Rust
build checks. Run affected tests and broad regression under existing CI/CDR
selection rules. Mixed synchronization and analytic RC validation retain all
existing numerical tolerances, even though mixed execution remains Python.

## Frozen performance criteria and measurement

For ordinary per-scenario medians B (fresh Python control) and C (candidate):

| Metric | Required outcome in each launcher |
| --- | --- |
| event-delay-1 wall time | C <= 0.80 * B |
| event-horizon-200000 wall time | C <= 0.80 * B |
| All 14 scenarios, wall time | C <= 1.05 * B |
| All 14 scenarios, sampled process-tree RSS | C <= B + max(0.05 * B, 4194304 bytes) |

Preserve the existing 14 scenarios, sources, horizons, event density, probe
selection, recording policies, thread settings, native inputs, and timeouts.
Each matrix has one excluded warmup, five ordinary repetitions, one instrumented
trial, and one profiled trial per scenario: 112 trials per matrix, four matrices
across two engines and two launchers. Execute matrices sequentially. Retain
failures and do not replace failed repetitions or pool launcher populations.

Candidate event scenarios explicitly request Rust. Candidate mixed scenarios
explicitly run Python because mixed Rust is outside scope; report that engine
matrix in every comparison. This is deliberate scenario selection, never a
Rust request that falls back. Mixed scenarios are regression controls and cannot
support a claim of Rust mixed-signal acceleration.

Measure the existing boundary exactly: `CLI launch to exit; excludes inputs,
plan preparation and postchecks`. Include Python startup, Rust import, lowering,
construction, execution, transfers, output/recording, production verification,
publication, and exit. Image building, wheel building, container startup, input
materialization, and independent postchecks remain outside CLI timing, with
build costs reported separately. Keep instrumented/profiled times separate from
ordinary samples. Disclose cache/host sharing and partial resource observations.

Create a distinct M7.3 comparison policy/reporter with the new engine identity
checks and frozen primary targets. Preserve M7.2 comparison behavior and its
historical thresholds. Validate complete trial inventories, timing boundaries,
input/probe hashes, tool identities, actual engines, summary recomputation, raw
sample distributions, and resource availability. A missed threshold and invalid
evidence must have distinguishable outcomes. No speed threshold is added to CI.

## Likely files and documentation

Implementation will introduce focused Rust crate/binding/build files, private
runtime lowering/adapter modules, and engine selection integration in the CLI
and event-only project/single-source publishers. Existing `runtime/event_session.py`,
`scheduler.py`, and `event_values.py` remain the semantic reference. Reuse
`TraceSink`, `ProbeRecorder`, and `RecordingSink` through adapters.

Affected tests include `tests/runtime`, event-only project integration,
`tests/performance`, and `tests/release` packaging/selection coverage. Keep new
differential tests separately identifiable and require the extension in Rust
qualification instead of silently skipping them.

Update README, architecture, performance, installation, probe/provenance, and
roadmap documentation for the actual supported optional engine and outcome.
Record an accepted decision if the engine is adopted. Write an M7.3 acceptance
record with commits, build/image identities, test outcomes, all ordinary samples,
artifact comparisons, evidence paths/hashes, limitations, and adoption/no-go.

## Decision and review boundaries

Adoption requires all declared semantics, deterministic artifacts, failure,
bounded-storage, installed packaging, and both-launcher performance gates.
A microbenchmark gain cannot replace these gates. Keep Python as default after
adoption. Distinguish an implemented experimental candidate from an adopted
optional engine and do not advertise unqualified support.

If correctness or performance fails, preserve the isolated candidate and complete
evidence, record the failing conditions and no-go/incomplete status, and leave
default/public support claims at their qualified level. Incomplete evidence
cannot establish a measured no-go or adoption. Further scope expansion or a new
target requires a separate design decision before new qualification.

The owner approved this written specification, including the project IR 1.10
correction, on 2026-10-16. Use writing-plans to produce a reviewable implementation
plan and obtain the owner's plan approval and execution-method selection before
implementation begins.

## Addendum 1 (2026-10-17): revision 2 boundary

Approved by the owner on 2026-10-17 after the revision 1 Docker matrices missed the
frozen targets (see the acceptance record). This addendum supersedes the two
statements listed below for the revision 2 candidate only. Targets, tolerances, the
scenario set, the measurement boundary and the adoption rules are unchanged.

- Supersedes "Keep canonical JSON serialization ... in their existing Python
  components" for the event and assignment traces: the native core renders the final
  trace lines. Each line must be byte-identical to what the Python `TraceSink`
  encoder (including its mapper) produces; line templates are derived in Python from
  the real encoder so that identity holds by construction. Recording, observation
  validation, compression, sink locks, fsync and publication stay in Python.
- Supersedes per-record replay validation: the adapter validates batch-level
  invariants (status, counts, coordinates, commit sequence continuity, bounds,
  nothing after a terminal error) and relies on byte-equality differential tests for
  record content. Output consumers stay passive.
- Private protocol 2 replaces tagged JSON with a binary frame carrying the rendered
  trace line blobs and, as compact tuples, only the commits for targets that a
  consumer declared at construction. Commit sequence numbers remain global.
- Real values render exactly as Python `repr(float)` does; any mismatch found by the
  differential tests is a stop condition.
- Revision 1 evidence (Docker comparison status `failed`) is retained as attempt 1 and
  is never overwritten; the same frozen criteria apply to revision 2.

Execution plan: [boundary optimization plan](../plans/2026-10-17-m7-3-boundary-optimization.md).
No ADR is added for the revision; an adoption ADR is accepted only on passing gates and
with the owner's approval.
