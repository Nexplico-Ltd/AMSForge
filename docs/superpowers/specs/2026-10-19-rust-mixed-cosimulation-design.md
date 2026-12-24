# Rust Event Execution for Mixed ngspice Co-Simulation

Date: 2026-10-19
Status: Owner-approved design and plan implemented; physical qualification recorded under ADR-034.

## Goal and accepted intent

Extend the Rust event runtime to participate in supported mixed simulations with
ngspice, including A2D/D2A transfers, source `cross` bodies, and repeated work at
the same physical time. The owner approved keeping the existing Python
coordinator and ngspice adapter while moving event execution into Rust.

Success means semantic parity with the Python reference, exact physical-time
ordering, preserved source diagnostics, deterministic artifacts, and verified
installed execution through the supervised project workflow. This specification
does not claim a mixed-run speedup or authorize changing the mixed default.

## Requirements and authority

Accepted decisions in [DECISIONS.md](../../DECISIONS.md), including ADR-032 and
ADR-033, take precedence. The relevant product contracts are determinism, source
traceability, architectural separation, and verification/provenance in
[PRD.md](../../PRD.md), Section 4. Existing semantics are defined by
[COSIM_PROTOCOL.md](../../COSIM_PROTOCOL.md), especially the physical-time,
arrival-sampling, source-before-clock, and source-cross contracts, and by
[AMS_IR_SPEC.md](../../AMS_IR_SPEC.md), including schema 1.12 runtime projection.
The [architecture](../../ARCHITECTURE.md) describes the domain boundaries.

This is the mixed-execution extension following M7.4, not a reinterpretation of
its event-only qualification. Implementation must record a new decision covering
explicit Rust mixed execution before claiming adoption. ADR-033 remains the
default-selection authority: event-only defaults to Rust; mixed defaults to
Python/ngspice. The new decision supersedes its explicit mixed-Rust rejection
only for the newly qualified supported scope.

## Approaches and selected boundary

1. Extend the native event session behind the existing coordinator: selected.
   This preserves the proven analog handshake and gives both engines the same
   orchestration and differential tests.
2. Port the coordinator and adapter orchestration into Rust: deferred because it
   changes analog lifecycle and synchronization ownership at the same time.
3. Execute physical scheduling or cross bodies in Python while Rust handles only
   ordinary events: rejected because it splits event ownership and weakens the
   meaning of selecting the Rust engine.

Python retains parsing, elaboration, public IR validation, domain partitioning,
bridge validation, analog coordination, recorder integration, supervision, and
atomic publication. ngspice retains analog integration, crossing detection,
accepted-observation history, and backend endpoint normalization. Rust owns DES
state, process interpretation, event queues, external event commits, cross-body
activation, active/NBA/delta ordering, and native trace rendering.

## Supported execution and exclusions

Support explicit Rust selection for existing project mixed workflows that use
the current supported A2D/D2A bindings, held-real sampling, or source-cross
runtime projections. Retain all previously supported event-only execution.
Support ordinary arrival-first and the existing source-before-clock tie policy
where the Python coordinator admits them. Source-cross execution continues to
require zero event-time grouping and arrival-first operation.

Do not extend Verilog-AMS syntax, IR semantics, cross expressions, electrical
endpoint proof, bridge kinds, or ngspice capability claims. Pure-analog
single-source execution remains the existing analog workflow; explicit Rust
selection there remains an error. Unsupported combinations must fail with
source-mapped diagnostics before publication. Never fall back to Python when
Rust is missing, incompatible, or ineligible.

## Shared physical session contract

Introduce a narrow internal physical-session interface used by
`CosimCoordinator`. Its operations match existing coordinator needs:

- inspect current state, current physical time, and terminal status;
- initialize a binary external baseline before physical execution;
- commit a complete ordered binary external-update batch at an exact boundary;
- commit a complete ordered held-real sample batch without edge notifications;
- activate a validated cross body using monitor and observation identities;
- obtain the next nominal event time and drain at a physical boundary;
- obtain final state and canonical physical traces, and terminate the session.

The Python reference implements this contract without changing its semantics.
An explicit session factory selects the Rust implementation; the coordinator
does not branch on engine inside its synchronization algorithm. The existing
default constructor behavior remains Python for direct coordinator callers.
State inspection exposes a read-only view or snapshot; coordinator code must not
mutate native state through a Python mapping.

Callbacks and trace sinks receive the same ordered records as the reference,
including bridge and cross source identities. Commit sequence numbers are
session-wide and monotonic across external writes and process assignments.
Physical reads never require full event-history replay.

## Native exact time and scheduler

Add a native exact nonnegative rational time type with arbitrary-precision
numerator and positive denominator, reduced to canonical form. Zero has
denominator one. Comparison uses exact cross multiplication. No binary64
conversion, fixed tick grid, or nanosecond quantization may define DES order.
Retain the integer event-only API and its existing canonical artifacts.

The private physical wire representation is a pair of unsigned hexadecimal
integer strings for numerator and denominator. Reject malformed, negative,
zero-denominator, and noncanonical representations at the native boundary.
Python converts this representation losslessly to and from `Fraction`.
Public artifact time records continue to use the existing `time_record` format.

Physical configuration contains exact tick period, inclusive horizon, and
event-time grouping tolerance, together with the existing dispatch limit.
Positive event delays advance from effective execution time by ticks times
tick period. Zero delays advance delta only. Preserve separate nominal and
effective time and the reference ordering for tolerance-grouped events,
including inherited nominal buckets for zero-delay and NBA work. Never group
events beyond the inclusive horizon.

Repeated drains and external commits at one physical time preserve delta context,
insertion sequence, and dispatch counts. A native output-frame boundary must not
reset any scheduler limit or scheduling context. A decreasing boundary, an
out-of-horizon operation, or an operation on a terminal session fails clearly.

## External inputs, held samples, and cross activation

Validate external ownership at construction: unique registered mutable targets,
compatible types, no initializer, and no source-process writer. Preserve the
existing typed cross-owned-state initialization separately from external inputs.

Validate every external batch before applying its first value. Binary inputs
accept actual integers 0 and 1 only. Preserve binding order and the shared delta
context used by the reference. Baselines establish state and commit evidence
without firing edges and are closed at the same point as the Python reference.
Held-real batches accept finite binary64 values with the same type checks as
Python, update state before arrival work, and never notify edge subscribers.
Sample refresh and completeness validation remain coordinator responsibilities.

Schema 1.12 lowering accepts validated runtime projections, including monitor,
owned-state, and electrical-proof metadata. It must not discard these fields to
make an otherwise invalid program eligible. Preserve monitor/body associations,
source origins, and the existing restricted cross-body forms. Cross bodies do
not start at time zero. Activation requires a known matching monitor and body,
a positive observation identity, and a positive in-horizon monotonic time.
Duplicate activation identities fail at the session boundary. The coordinator
continues consuming identical callback replays once and rejecting stale or
changed duplicate observations before creating new activations.

Cross-event IDs and source ordering match the Python reference. Bodies start
fresh per admitted activation; existing queued work retains its position.
Time-zero strict-side baselines, direction history, accepted observations, and
threshold refinement remain analog/coordinator responsibilities.

## Synchronization behavior

Keep the existing coordinator sequence. At each newly advanced arrival, capture
held-real samples once. Apply A2D changes in binding order, activate fresh cross
bodies in source order, and drain active/NBA/delta work. Batch each D2A source's
final changed value, reevaluate analog at the identical exact time, and repeat
when new notifications require work. Held samples remain fixed throughout these
iterations.

For the existing source-before-clock policy, preserve the preliminary DES drain,
final D2A application, and reevaluation before committing arrival A2D inputs.
Do not admit this policy for source-cross runs. Preserve exact requested
observation stops and earliest-boundary selection across analog and DES work.

Keep separate bounds for DES dispatch and cross-domain same-time iterations.
Exhaustion reports the boundary, relevant bridge/monitor identities, and source
span. Solver tolerances, crossing-refinement settings, external-discontinuity
notifications, integration history, and endpoint normalization do not change.

## Native protocol, output, and failure lifecycle

Bump the matching live Python/native protocol from 3 to 4 for the expanded
session contract. A live mismatch is an explicit error, including for event-only
execution; installation documentation must require a matching rebuilt extension.
Saved protocol 2 and 3 evidence remains inspectable without loading a native
extension. Extend saved evidence validation to protocol 4 with explicit tests.

Use bounded native frames for physical event and assignment output and watched
commit transfers, retaining limits on records, payload bytes, and dispatch work.
External operations must use the same bounded output path; a large valid batch
may span output frames without interleaving unrelated dispatch. Frame splitting
must not change canonical output or callback order. Validate incoming batches
completely before mutation. After execution or an output callback fails, make
the session terminal and preserve the existing no-publication failure policy.

Map native errors through retained source-span indices. Validate physical frame
headers, time encodings, record counts, commit order, and state snapshots as
strictly as existing integer frames. Engine provenance records the actual loaded
extension version, protocol, and binary digest, and is checked across execution.

## Project supervision, recording, and offline verification

Carry explicit engine selection through captured job descriptors and workers.
Introduce a new descriptor version for the added engine field; legacy descriptor
versions keep their historical Python behavior. Reject unknown engine values and
malformed version/field combinations. The supervisor validates returned engine
evidence against the requested engine before publication; a worker cannot
silently return a Python execution for a Rust request.

Preserve deadlines, resource limits, descendant cleanup, recording quotas,
artifact ownership, and atomic publication. Streaming observation records retain
their existing sequence and boundary semantics. Engine provenance is additional
evidence, not permission to change trace or recording contents.

Saved mixed and source-cross verification remains simulator-free and independent
of an installed Rust extension. Validate protocol-4 provenance, reconstruct inputs
from captured evidence, and replay the Python reference against complete
canonical traces, synchronization logs, held samples, recording semantics, and
final state. Preserve existing tamper rejection, including rehashed changes to
operation order or missing D2A applications. Historic protocol-2/3 runs keep
their existing verification behavior.

## Likely implementation areas

- `native/event-runtime`: rational time, physical queue context, external commits,
  schema-1.12 interpretation, rendering, transfer frames, and PyO3 interface.
- `src/amsforge/runtime`: physical-session contract/factory, Rust lowering and
  adapter, protocol/provenance validation, and coordinator construction.
- Project CLI/API preparation, job capture/protocol, worker execution, worker
  result validation, manifests, recording, and offline mixed/source verification.
- Runtime, native, project, release, recording, and physical integration tests.
- Decisions, architecture, synchronization and installation guidance, roadmap,
  and a new qualification record bound to the actual tested revision.

No generated wheel, compiled library, build tree, or qualification output is
committed as source. Existing golden/reference data and numeric tolerances are
not changed to obtain parity.

## Verification and exit criteria

Inspect and parameterize existing reference tests where appropriate; add tests
for the new native contract before implementation. Qualification must include:

1. Native unit tests for rational normalization/comparison, huge times, grouped
   ordering, frame boundaries, monotonic limits, malformed inputs, and terminal
   lifecycle; retain all event-only native regressions.
2. Python/Rust differential session tests for baselines, atomic invalid-batch
   rejection, external ownership, binary edges, held samples, cross-owned state,
   cross ordering/deduplication, exact inclusive horizons, transport updates,
   NBA, and repeated delta work at one time.
3. Both-engine coordinator tests using deterministic adapters, including earliest
   crossings, nonzero grouping where admitted, source-before-clock ties,
   same-time oscillation bounds, observation grids, and sampled-real-before-cross
   execution. Require byte-identical canonical event/assignment traces and
   matching final state, synchronization, transfer, and sampling evidence.
4. CLI/API and supervised-worker tests for explicit Rust mixed selection,
   unchanged defaults, Python overrides, missing/incompatible native runtime,
   descriptor compatibility, worker engine mismatch, timeout cleanup, recorder
   failure, and no partial publication.
5. Installed package tests with matching rebuilt Python/native wheels; offline
   inspection and replay without the native wheel; legacy saved protocol
   compatibility and protocol-4 tamper rejection.
6. Real ngspice tests in pinned Docker and Podman images built from the frozen
   implementation revision. Exercise A2D/D2A feedback and external discontinuity,
   held-real sampling, source cross, exact ties/inclusive stops, recording, and
   independent offline verification. Compare both engines under identical inputs
   and solver settings using existing analog acceptance criteria.

Run the practical broader regression suite after focused checks. Record skipped
physical gates as unqualified work, never as passes. Publish the tested revision,
image/wheel identities, commands, counts, failures/skips, and evidence locations.
Any performance measurements are separate from correctness and do not establish
speedup without their own comparison and acceptance criteria. M7.4 results remain
historical evidence for their original inputs and revision.

## Known limitations and review boundary

Only the existing supported mixed subset is covered. Rust does not replace the
analog solver or add new waveform accuracy guarantees. Python coordination and
recorder overhead remain. Mixed default selection and a full Rust coordinator
are deferred decisions. Public release publication remains separate.

The owner approved this written specification after reviewing the conversational
architecture. Implementation follows review of the written implementation plan
and selection of its execution method. No product code is changed by this
document.
