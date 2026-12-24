# M7.4 Rust Event Runtime Compatibility Expansion

Date: 2026-10-17
Status: Specification/plan approved on 2026-10-17; native implementation and qualification executed. The 2026-10-18 outcome is a performance no-go: correctness and added-workload gates pass, but seven baseline wall gates miss. The extension is not adopted. See [actual qualification record](../../acceptance/m74-rust-event-parity.md).
Milestone: M7.4, first stage of incremental runtime migration to Rust.

## Goal and accepted intent

Move runtime execution incrementally from Python to Rust. The owner selected a
staged runtime migration rather than a default-engine-only change or a complete
compiler rewrite. M7.4 extends the existing Rust event core to execute the event
features already supported by Python. Later stages separately address mixed
execution, measured synchronization/recording bottlenecks, and default selection.
Those later stages are a direction, not approved implementation scope.

Python remains the default engine and executable reference. Parsing, semantic
analysis, elaboration, public IR validation, CLI preparation, and publication
remain in Python. ngspice remains the analog solver. Faster event-only execution
in M7.3 does not establish a speedup for these added constructs or mixed runs.

Success means equivalent supported event execution, diagnostics, source identity,
and deterministic artifacts, with complete installed qualification and preserved
performance/resource gates. No LLM approximation defines execution semantics.

## Relevant requirements and authority

Use accepted decisions in [DECISIONS.md](../../DECISIONS.md), especially ADR-019
and ADR-030, followed by [PRD.md](../../PRD.md) Sections 4 and 10, the
[language subset](../../VERILOG_AMS_SUBSET.md), [IR specification](../../AMS_IR_SPEC.md),
and [synchronization protocol](../../COSIM_PROTOCOL.md).
The [architecture](../../ARCHITECTURE.md), [performance guide](../../PERFORMANCE.md),
and [M7.3 acceptance record](../../acceptance/m73-rust-event-core.md) describe
current boundaries and evidence. M7.4 must be added to the roadmap as planned
work when implementing this specification; this design does not mark it complete.

ADR-030 qualifies the optional engine for its existing subset only. This design
proposes extending that subset; new qualification and an explicit recorded
acceptance decision are required before claiming the extension is adopted.
M7.2 remains unaccepted. ADR-027 external-input and ADR-028 CI boundaries remain.

## Current implementation and approaches

M7.3 owns queue, values, process interpretation, and trace rendering in
`native/event-runtime`. Python lowering, adapter validation, observation
recording, and publication surround bounded native execution. Private protocol 2
accepts legacy event schemas 1.2-1.7 and a recursively eligible portion of project
schema 1.10. Current lowering rejects the new expressions, statements, trigger
lists, and schema 1.11; these restrictions are deliberate, tested boundaries.

Three approaches were considered:

1. Change only default selection: small, but does not extend runtime coverage.
2. Extend the existing Rust core: selected; it keeps execution ownership together
   and allows construct-by-construct differential qualification.
3. Rewrite the compiler and runtime together: unnecessary scope and no demonstrated
   performance justification for replacing the frontend.

Delegating the added executable operations back to Python is not the selected
architecture. Python continues preparing validated instructions and consuming
bounded output, rather than interpreting the newly supported operations.

## Supported scope

Preserve all previously eligible event-only input. Extend project event-only
schema 1.10 and 1.11 eligibility to include:

- integer and real division, and checked integer `$ceil`;
- signed 32-bit integer `&`, `|`, `^`, `<<`, and `>>` where schema 1.11 permits them;
- computed integer delays;
- captured delayed nonblocking transport updates;
- multiple scalar integer trigger terms and change sensitivity;
- existing parameter-only constant variable initializers and their baseline rules;
- ADR-019 complementary-edge shared ownership under its existing restrictions.

A schema number alone does not authorize execution. Validate the public IR first,
then recursively inspect declarations, initializers, expressions, statements,
all branches, and triggers. Preserve schema and origin identity; do not downgrade
1.11 to 1.10 or extend legacy-source grammar implicitly. Accept a validated,
self-contained event-only 1.11 module through the existing project route.

Reject analog processes, bridges, source cross descriptors/state/electrical proof,
IR 1.12, and all other unsupported executable constructs before native dispatch.
An event projection originating from a mixed run is not permission to route that
mixed run through Rust. General external-input/co-simulation APIs, arbitrary
Python callbacks, custom schedulers, and default-engine changes are out of scope.

## Architecture and data flow

1. Existing Python preparation builds and validates source-mapped public IR.
2. `runtime/rust_core/lower.py` proves event eligibility and emits deterministic
   expression, statement, trigger, declaration, process, and source tables.
3. The Rust constructor independently validates the private instruction format,
   types, references, schema restrictions, and required fields before execution.
4. Rust owns numeric evaluation, captured values/delays, continuations, pending
   transport updates, trigger subscriptions, and process activation state.
5. Existing bounded output transfers canonical trace bytes and watched commits.
   The Python adapter validates continuity before replay and publication.

Use private protocol 3 for the changed instruction shape. Update Python lowering,
loader, adapter expectations, Rust exports, and direct-input tests together.
Represent computed ticks by expression references, captured updates by a distinct
statement operation, and process sensitivities by ordered trigger lists.
Legacy single-trigger IR is normalized without changing its public representation
or semantics. No requirement exists to load protocol-2 binaries with the new
adapter; mismatches fail clearly before running. Preserve old saved-run inspection
without requiring the live native extension.

Keep the output frame structure unchanged. Protocol 3 changes executable input
and compatibility identity while preserving strict frame validation, continuity,
terminal-error ordering, and bounded output. Pending
updates are live simulation state, not an output history. Resource use may grow
with queued future updates, but not with a second retained full trace.

## Execution and numeric contracts

### Expressions

Integer division truncates toward zero without a floating-point round trip.
Check division by zero and signed 32-bit intermediate/final range, including
minimum integer divided by minus one. Real division keeps finite binary64 results,
existing promotion and evaluation order, and signed zero. Do not enable fast-math
or fused transformations that change the reference result. `$ceil` returns a
checked signed 32-bit integer. Preserve short-circuit conditions around extended
numeric expressions.

Bitwise operands are integers. Shift counts are in [0, 31]; negative right shift
is arithmetic and left-shift overflow fails rather than wrapping. Legacy schemas
retain their narrower expression rules. Preserve error precedence and locations,
including uninitialized references and assignment conversion errors.

### Timing and captured updates

Evaluate a computed delay when its control is reached. Later state changes do not
reschedule it. Negative or invalid delays fail at the existing expression span;
zero resumes at the next delta. Literal ticks, deltas, and insertion sequences
retain arbitrary-precision nonnegative integer semantics. Computed expression
results retain the existing checked integer range.

For a delayed update, evaluate and convert the RHS, then evaluate its delay in
the reference order. Capture both without suspending the issuing process. Assign
each issuance its own pending-update identity, including repeated execution of
the same statement. Preserve existing generated event IDs, insertion ordering,
and the nonblocking commit phase. Zero-delay captured updates remain NBA work;
ordinary NBA identity behavior remains unchanged. Dynamic plain always bodies
must advance positive time per completed iteration, with the existing diagnostic
on zero-time completion. Inclusive horizons drain eligible deltas/NBAs and leave
later updates pending.

### Triggers and ownership

Preserve declaration initialization and binary watched-value baselines. First
initialization establishes state; same-value writes remain observable without
creating change activations. Preserve trigger and subscriber traversal order.
Multiple matching terms coalesce one queued activation. For project semantics,
a change during a running process records pending activation, which starts in
the following delta after completion. NBA-triggered work retains next-delta
ordering. Do not apply these extended project rules to legacy schemas implicitly.

ADR-019 permits exactly two opposite-edge writers on the same canonical binary
clock, with shared writes blocking and preceding any possible path delay. Keep
existing public validation for additional writers, same-edge/different-clock
writers, NBAs, delayed shared writes, clock self-writes, and hierarchy drivers.
Rust lowering must preserve the proven ownership and not impose an accidental
single-writer restriction on valid 1.11 input.

## Failures, artifacts, and compatibility

Preparation and malformed instruction failures must not dispatch work. Inspect
unsupported constructs even in unchosen branches. Native instruction rejection
must identify the offending table entry and map its valid source index safely;
invalid indices must not panic or access invalid memory.

For runtime errors, preserve the valid output prefix before the error, then make
the session terminal. Match reference exception category, message, source span,
and externally visible failure prefix. No records follow the error. A replay or
frame-validation failure closes execution and prevents successful publication.
An explicitly requested Rust engine never falls back to Python.

Compare event and assignment traces, final state, observation records, and
compressed recordings byte-for-byte for the same route and environment. Validate
engine/version/binary/protocol provenance separately where it intentionally
differs. Preserve original source/origin maps, initialization evidence, global
commit continuity, and same-value writes. Retain atomic no-replace publication,
cleanup, existing output names, and offline reading of historical artifacts.

## Tests to add or update

Start with the reference tests in `tests/runtime/test_computed_delays.py`,
`test_delayed_updates.py`, and `test_extended_triggers.py`, and the existing
schema-1.11 expression/ownership tests. Tests exercising physical external input
remain Python tests; port their event-only semantic cases without claiming a
Rust co-simulation API. Existing rejection tests for newly supported constructs
become positive coverage plus schema-specific and malformed-input rejection.
Do not delete rejection coverage for constructs that remain unsupported.

Add native unit tests and Python/Rust differential tests for each construct,
numeric boundary, error precedence, and source span. Include:

- computed delays and division/ceil in conditions, initializers, and nested bodies;
- repeated captured updates from one statement, zero/future delays, active/NBA
  collisions, and updates pending at an inclusive horizon;
- mixed trigger lists, simultaneous matches, running-pending activation, repeated
  same-value writes, initialization, and dispatch-limit failures;
- negative bitwise values, shift boundaries, overflow, and valid/invalid ownership;
- combined computed timing, captured updates, trigger lists, and bitwise state;
- pause/resume and output partitions at record/byte/dispatch limits, including
  split dispatches and runtime errors after a valid prefix;
- malformed protocol-3 tables, wrong schemas, old/missing binaries, and unchanged
  atomic failure/publication and saved-run inspection contracts.

Use fixed deterministic generated cases where useful; do not add a runtime
property-testing dependency solely for this migration. Tests must assert the
public semantics, not merely the private instruction encoding.

## Qualification and performance

Run focused native/differential tests, then the applicable broader suite. Execute
installed smoke, recording/FST/offline inspection, clean wheel/sdist rebuild,
and required integration gates in pinned Docker and Podman environments. Retain
Rust/cargo 1.75.0 and locked dependencies unless separately reviewed. Missing
mandatory prerequisites fail qualification rather than becoming optional skips.
Run unchanged independent RC/synchronization regression gates to detect collateral
changes; these remain Python mixed runs and do not qualify Rust mixed execution.

For the existing 14-scenario matrix, use fresh Python control and Rust candidate
arms from the same clean candidate revision and image per launcher. Retain the
M7.3 gates: primary `event-delay-1` and `event-horizon-200000` wall medians at most
0.80 of Python; every scenario wall median at most 1.05 of Python and sampled
process-tree RSS at most Python plus max(5%, 4 MiB). Mixed scenarios explicitly
use Python in both arms. Never reuse historical samples to qualify new code.

Add event-only workloads covering computed arithmetic/delays, repeated captured
updates, trigger coalescing/running-pending behavior, and schema-1.11 bitwise/
ownership behavior. Freeze their exact source/configuration hashes, durations,
probe selection, and comparison budgets in a committed qualification configuration
before timing the candidate. For these added workloads, require wall medians at
most 1.05 of a fresh same-image Python control and RSS within control plus
max(5%, 4 MiB); no minimum speedup is required for this compatibility milestone.
Use one excluded warmup, five ordinary samples, and separate instrumented/profiled
trials per scenario and engine. Validate workload semantics independently of timing.

These ratios compare engines, not old Rust versus new Rust; do not describe them
as proof of zero regression against M7.3's historical Rust timings. Report actual
per-scenario ratios, distributions, memory limitations, tool/image identities,
input hashes, exact commands, and failed attempts. Keep profiled and ordinary
measurements separate. Missed gates require remediation or an explicit no-go;
do not relax budgets after seeing results. No mixed/analog speedup is claimed.

## Files likely affected during implementation

- `native/event-runtime/src/{program,values,session,edges,queue}.rs` and native tests;
- `src/amsforge/runtime/rust_core/{lower,loader,adapter,wire,templates,provenance}.py`
  where required by the protocol and added execution records;
- runtime differential, project integration, packaging, performance, and container tests;
- repository performance workloads/configuration and qualification helpers;
- `docs/ROADMAP.md`, `PROBES.md`, `PERFORMANCE.md`, `INSTALLATION.md`,
  `ARCHITECTURE.md`, `DECISIONS.md`, README, native-runtime documentation, and a new
  M7.4 acceptance record as their public claims change.

No public IR schema change or frontend language expansion is planned. Update
supported-subset and IR documentation only where needed to describe engine
eligibility without changing the existing language contract. Do not edit frozen
references, numerical tolerances, or historical acceptance evidence to obtain a pass.

## Risks and completion criteria

Main risks are numeric boundary differences, captured-update identity collisions,
project versus legacy activation rules, instruction validation gaps, provenance
mismatches, and increased queue/output-boundary cost. Differential boundary and
composition tests are mandatory; a passing benchmark is insufficient.

M7.4 completes only when every listed feature has construct and composition
coverage, required installed gates pass, deterministic artifacts and failure
contracts match, performance/resource gates pass, and current documentation and
an explicit acceptance decision identify the qualified scope. Full Python removal,
Rust mixed execution, IR 1.12, new platforms, default selection, remote push, and
release publication remain outside this milestone.

The next process step after owner review of this written specification is an
implementation plan. Implementation starts only after plan review and selection
of its execution method.
