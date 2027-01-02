# Co-Simulation Protocol

**Status:** M3.3 source-to-CLI synchronization acceptance complete

## 1. Goal

Define deterministic synchronization between the analog solver and
discrete-event runtime.

## 2. Core Rule

Neither domain may advance past the earliest known synchronization
boundary.

At a high level:

``` text
1. Determine next scheduled DES event time Te.
2. Ask analog domain to advance no later than Te.
3. If analog domain detects a relevant crossing at Ta < Te:
      stop/resolve at Ta;
      emit bridge event;
      execute resulting DES work;
      apply D2A updates;
      resume.
4. Otherwise reach Te:
      execute DES events at Te;
      resolve same-time/delta updates;
      apply D2A changes;
      resume analog integration.
```

## 3. Event Ordering

The runtime must define: - physical simulation time, - delta-cycle
ordering, - deterministic sequence ordering, - nonblocking update
phase, - bridge update phase.

The implementation must never depend on hash-map iteration order or host
scheduling.

## 4. A2D Bridge

Minimum configurable properties: - threshold, - optional hysteresis, -
edge direction, - output encoding.

An analog crossing generates an event at the resolved crossing time.

## 5. D2A Bridge

Minimum configurable properties: - value mapping, - transition/rise/fall
time, - output electrical node/quantity.

A DES state change updates the analog excitation at the same physical
synchronization time according to defined bridge semantics.

## 6. Zero-Time Loop Protection

The runtime must detect excessive same-time cross-domain iterations and
terminate with a diagnostic rather than hang.

## 7. Numerical Policy

The protocol must distinguish: - event-time equality tolerance, - analog
solver tolerance, - waveform comparison tolerance.

These values must not be conflated.

## 8. MVP Validation

Synchronization tests must include: - event scheduled before analog
crossing, - analog crossing before event, - simultaneous boundary within
tolerance, - repeated same-time digital updates, - A2D → DES → D2A
feedback, - zero-time oscillation detection.

## 9. M3.1 Runtime Contract

M3.1 represents physical time as exact nonnegative rational seconds with
`fractions.Fraction`. A positive `tick_period_seconds` converts event `#N`
delays to physical duration; `#0` advances delta only. The finite physical
horizon is inclusive. Event-time equality tolerance is a separate exact
rational value with default zero; analog solver and waveform tolerances do
not affect event ordering.

At a synchronization boundary the coordinator commits resolved A2D values
in binding order, drains DES active/NBA/delta work, batches each D2A source's
final mapped excitation, and reevaluates the analog adapter at the same
physical time. Changed A2D values begin another same-time iteration. Delta
and dispatch count remain monotonic across these iterations. Events grouped
by a nonzero equality tolerance execute at the earlier boundary; events past
the inclusive horizon are never grouped.

The Python `AnalogAdapter` contract provides initialization, bounded advance,
same-time input application, and same-time reevaluation. M3.1 acceptance uses
a deterministic test adapter. M3.2 implements this contract with an ngspice
shared-library adapter in the pinned Docker and Podman environment.

### 9.1 M3.2 ngspice Adapter Boundary

The ngspice adapter accepts backend-specific A2D node/threshold/hysteresis
configuration and D2A external voltage/current source configuration. It
retains one transient analysis and installs stop conditions for the next
requested time boundary and each armed Schmitt trip. An A2D transition is
reported at the first accepted ngspice sample meeting the configured
inequality. Proven `model_output` observations additionally use native pre-accept
bracketing under ADR-023; `max_step_seconds` bounds ordinary sample spacing and does not alter DES
event grouping or waveform tolerances. Callback times are represented as
exact `Fraction` values of the ngspice double. A callback exactly equal to
the floating representation of the active rational forced endpoint retains
that rational endpoint, including coincident A2D crossings. Neighboring
representable callback times are not grouped by this rule. Separately, a
time-stop endpoint without crossing notifications within 1024 ULPs is
normalized to the requested exact endpoint to absorb accumulated solver
representation error.

D2A values update explicitly declared `EXTERNAL` sources whose deck DC values
provide initialization.
ngspice adds the DC value of an `EXTERNAL` card to the value returned by its
callback. The callback returns the whole source value, so the generated runtime
deck sets that DC value to 0; the user deck is not changed. Releases up to 1.0.0
left it in place, so a nonzero DC value was applied twice during the whole run.
Rerun such runs: checks that regenerate their runtime deck now report a mismatch.
Updates are ideal and instantaneous. Same-time
reevaluation is supported for capacitor-state circuits where source changes
alter derivatives without direct observed-voltage feedthrough. Direct
algebraic feedthrough and ngspice UIC decks are rejected in M3.2. Crossings
between accepted samples may be missed, so the configured maximum step is the
resolution bound, not a guarantee for narrower pulses. These details belong
to the ngspice adapter and do not define frontend or generic IR semantics.

The pinned D2A backend requires the verified `external-discontinuity-v1`
capability. It validates a complete update batch before changing providers.
After same-time settling, final source values are compared with the last
integrated values. A changed positive-time source triggers exactly one native
notification before installing stops and resuming a later advance. Restoring
the integrated values before resume avoids notification; time-zero updates
retain existing operating-point and sampled-voltage rules.

The native notification marks circuit-scoped pending startup, preserving the
accepted time, solution, capacitor charge and integral history. Pending
consumption selects order one before ordinary history rotation, reduces the
first proposed step, and retains existing handling for a coincident native
breakpoint. Retry uses the ordinary native convergence path. A missing or
rejected notification makes the adapter terminal and closes it. This mechanism
does not create a new DES event or change exact-time event grouping.

M3.2 acceptance covers a programmatic schema 1.7 event-only fixture, not
source-level bridge compilation, mixed-domain IR/CLI, full CDR execution, or
waveform correlation. Source/configuration compilation and CLI are completed
by M3.3; full CDR and correlation remain v0.4 under ADR-012.

## M3.3 Source and CLI Connection

Explicit bridge configuration and mixed-domain schema 1.8 feed validated domain
projections into the existing coordinator. Exact rational time, inclusive
horizon, active/NBA/delta ordering, ideal D2A batches, and same-time bounds are
unchanged. The production runner loads compiled OSDI before the transient;
the adapter uses the existing shared library's `osdi` command under ADR-013. Small source
examples establish v0.3 acceptance. Complete CDR and correlation remain v0.4
under ADR-012. Sample-based crossing and capacitor-state limitations remain.

## Extended event controls (AMS-IR 1.10)

Project processes carry an explicit immutable list of `posedge`, `negedge`,
or `change` terms. Each term watches a scalar binary integer. Distinct terms
coalesce while an activation is queued. A matching change during execution
marks one subsequent activation; after the current body completes it runs in
the following active delta. A suspended body keeps its captured continuation.
Self changes are permitted in this schema and remain subject to dispatch limits.
Legacy schema 1.7 retains its ignored-while-running rule.

A nonblocking intra-assignment control `target <= #(ticks) value` captures both
the value and integer delay immediately, without suspending the controller.
Each transport update has its own insertion identity, including repeated
execution of the same source statement. Commits run in the nonblocking phase;
input active work at an exact shared time precedes timed reset/output commits.
Subscribers activated by those commits run in the next active delta.

Constant numeric variable declaration initializers run before any process
activation. They may reference immutable parameters only and do not create
another process owner. Externally owned bridge targets cannot be initialized
or written by source processes. Watched state must remain binary.

## Arrival snapshot sampling

Explicit sampled-real bindings configure adapter observation endpoints before
initialization. The adapter returns one finite binary64 value per binding at
initialization and each strictly advanced physical arrival. The coordinator
validates the entire batch, commits it before binary input processing and DES
drain, and holds it through every same-time delta and analog reevaluation.
Duplicate, unknown, missing, integer/bool, or nonfinite samples fail the run.
Sampling commits do not notify event subscribers. The next physical arrival
refreshes the snapshot; no reevaluation can alter an already captured delay.
Empty binding lists require no additional adapter capabilities.

## Explicit source-before-clock tie policy

`CosimCoordinator(..., settle_d2a_before_a2d=True)` first drains DES work
already due at a noninitial arrival, applies resulting D2A updates, and
reevaluates at that exact time. It commits the resulting A2D batch before
edge subscribers execute, so the frozen CDR detector sees the new sliced bit
on both clock polarities. Initialization retains baseline-before-dispatch
ordering. The default preserves the original arrival-first policy. The
explicit bridge configuration records which policy is selected.

## Supervised mixed-project execution

The project CLI captures source, bridge, deck, policy, and solver-profile bytes
before launching an internal worker. The private input descriptor stores SHA-256
identities and original paths. The worker reconstructs the captured project and
owns the complete DES/ngspice execution. Only this worker sets ngspice
`num_threads=1`, requires a native `set` readback of exactly one value `1`, and
calls synchronous `resume` on its calling thread. The ordinary adapter and
legacy single-source mixed command retain their existing thread path.

After serializing the captured or prepared worker bundle, the parent releases
its parsed design and IR before launching the worker. Prepared execution records
are also released once their bundle has been written.

The parent owns one monotonic whole-job deadline, the worker process group,
resource sampling, terminal-result validation, and the final atomic no-replace
directory rename. It reserves `min(5 seconds, 10% of the budget)` for cleanup
and publication. A worker or descendant still active at cancellation cannot
publish. The parent checks the absolute deadline again immediately before
publication. A completed manifest records `ngspice_thread_policy` and
`execution_supervision` schema `1.0` blocks. The combined concurrent parent,
worker, and descendant RSS peak is the nominal CP-PLL memory measurement.
Parent sampling starts before CLI input capture and continues through validation
and the publication decision. `wall_seconds` covers that whole job. Parent CPU
subtracts the initial process counter; worker CPU retains sampled totals for
exited descendants using PID/start-time identities. These are sampled resource
observations, so processes that start and exit between polls can be missed.
The parent requires a nonempty compiled model, compiler logs and captured timing.
Captured solver profiles require matching saved profile, runtime controls and
native readback; CDR observation mode requires its captured inputs and complete
observation digests. Process-group cleanup runs even when the direct worker has
already exited or supervision setup fails. If group termination cannot be
verified, the private directory is retained and publication fails.
Legacy saved runs without these blocks remain verifiable and reports show
`not recorded` for missing evidence.


## Native Model-Output Crossing Refinement

Proven model-output A2D endpoints require the separate verified
`accepted-crossing-refinement-v1` capability. Before each positive advance,
the adapter arms current Schmitt thresholds through circuit-scoped native
monitors (at most 64). Converged unaccepted trials that cross a threshold over
more than 0.1 fs are rejected and bisected through the ordinary native retry
path, including event backup. Only accepted points update the left baseline
or deliver callbacks. The first accepted trip retains its actual native time;
there is no timestamp backdating or event grouping change. After acceptance,
the pre-bracket next-step candidate is restored within the configured maximum
step; ordinary native truncation still applies.

Registration requires a paused, initialized, incomplete transient (including
its time-zero observation), a voltage node and an untripped finite baseline.
Invalid registrations and nonrepresentable refinement fail explicitly. Monitor
state is cleared on restart or circuit replacement. Same-time reevaluation
retains its existing route. Capacitor-state and ideal-source observations do
not acquire these monitors. A pulse missed entirely between native trials is
not covered by this bracket guarantee; native integration error remains a
separate phase-accuracy limit.

Completed runs record `ngspice_crossing_refinement`, exact resolution,
configured endpoint inventory and the verified binary capability. Parent
publication requires that inventory for captured model-output endpoints.
Saved CDR verification validates present blocks offline and reports legacy
absence as not recorded. Capability evidence alone does not establish numerical
correlation. See the [qualification record](acceptance/cdr-clock-crossing.md).

## Source cross arrivals

For schema 1.12 source cross runs, accepted time-zero samples establish baseline
and typed owned-state initialization without firing. Each source monitor retains
its last nonzero sign relative to its constant threshold. Zero touches and
plateaus preserve history; initial-zero departure establishes history; opposite
strict departure fires once. Direction filtering still updates history. Only
accepted observations may change history; trial/rejected solver values do not.
A duplicate observation is idempotent; stale or changed duplicate input fails.

At an arrival, capture held-real snapshots, commit A2D changes, enqueue source
cross bodies in source order, then drain active work with existing queued order
preserved. NBA follows active work. Final same-boundary D2A updates are batched;
reevaluation and further work obey bounded same-time iteration and event limits.
The simulation horizon is inclusive. Only arrival-first with exact zero grouping
is admitted; actual native times and explicit rational endpoints are retained.

The qualified native refinement bracket is 0.1 fs. Tested smooth roots and
paired half-step differences satisfy 1 fs with reltol 1e-9, abstol 1e-15, and
vntol 1e-12; this is not a universal solver accuracy or pulse-detection promise.
Source runs require a finite positive numeric `.tran` stop token (decimal or
SPICE engineering suffix); symbolic stops are refused. The saved native runtime
deck extends stop by max(maximum step, 256 ULP) to avoid ngspice finalization
before a resumable inclusive arrival, while the original stop remains a hard
backend bound. Ordinary non-source runs retain their previous deck behavior.

Successful runs save original inputs, native runtime deck, baseline, accepted
observations, source notifications, original capability bytes, runtime traces,
and hashes. `verify RUN --source-cross --output-dir REPORT` checks captured
compilation, endpoint proof, capability identity, strict-side reconstruction,
and deterministic replay. It audits evidence rather than re-solving analog
physics or providing reference correlation; existing `report` remains CDR-only.

The offline source verifier derives A2D and held-real arrival values from saved
accepted voltage observations and source notifications from strict-side history.
It runs the existing coordinator and requires the complete canonical
synchronization log, event/assignment traces, sampled observations, and final
state to match. Missing D2A applications, deleted analog operations, changed
iteration counts, or reordered operations fail even if file hashes are updated.
Raw source captures live under `inputs/sources/`; original logical source
spellings (including `./`) and captured resolved source identities remain
separate, permitting offline replay after original files or symlinks disappear.

## Rust physical event sessions

Supported project mixed runs accept explicit `--event-engine rust`. The coordinator
keeps the same arrival-first contract for either engine: held-real snapshots,
ordered atomic A2D commits, source-ordered cross activation, active/NBA draining,
batched D2A application and bounded same-time reevaluation. Source cross retains
zero grouping, time-zero baseline behavior and inclusive stop semantics.

Rust stores physical time as a reduced nonnegative arbitrary-precision rational;
private protocol 4 encodes canonical hexadecimal numerator/denominator pairs.
The adapter drains bounded frames before another operation, validates commit and
trace agreement, and preserves callback order and source diagnostics. Invalid
external batches leave state and pending edge work unchanged. This changes event
execution ownership, not solver refinement, tolerances, supported syntax or IR.

Mixed job descriptors now use schema 1.3 and persist the selected engine; older
schemas retain Python semantics. Saved Rust source-cross evidence is independently
replayed with Python, including traces, synchronization and optional recording.
No extension import is required for offline verification. See
[ADR-034](DECISIONS.md).


## Native worker migration boundary

ADR-035 adopts a staged native Rust/ngspice worker architecture with shared
Python preparation, supervision and independent verification. The
[prepared mixed protocol](PREPARED_MIXED_PROTOCOL.md) is a distinct schema from
captured-source jobs. The standalone native executable now runs ordinary
prepared mixed jobs in Python-free Docker and Podman runtime images under an
inherited supervisor pipe. Both launchers have passed installed identity and
runtime dependency checks and byte-for-byte comparisons against the Python
reference for ordinary mixed runs with zero and sixteen probes. The executable
produces its own ngspice-backed event, synchronization, sampled-voltage and
compressed recording artifacts. This evidence does not establish complete
physical CDR/CP-PLL, source-cross, process-mapping or performance qualification.
All existing physical/same-time ordering, capabilities and saved protocol readers
remain authoritative. Mixed defaults remain Python until a separate adoption
decision based on correctness and frozen performance evidence.

## Native worker error mapping

The native worker carries failures in two types. `RuntimeError`
(`native/event-runtime`) holds `category`, `message`, `span_index` and
`has_source_span`. `WorkerError` (`native/cosim-worker`) holds `category`,
`message`, an optional source span, an optional physical time, an optional
iteration and bridge identifiers. Conversion is explicit in both directions and
is not lossless.

- **`RuntimeError` to `WorkerError`.** `From<RuntimeError>` copies only
  `category` and `message`; the remaining fields start empty. Coordinator
  operations convert through `Coordinator::mapped`, which restores the source
  span from `span_index` only when `has_source_span` is true, and stamps the
  session's current physical time. Bundle validation converts errors from
  `create_session` with the same `has_source_span` rule and sets no time because
  no session exists yet.
- **`WorkerError` to `RuntimeError`.** Observer traits (`RuntimeObserver`,
  `PhysicalObserver`) return `RuntimeError`, so output-layer failures are
  converted with `runtime_error` in `output/mod.rs`. The result is built with
  `RuntimeError::context_free` and keeps only `category` and `message`; span,
  time, iteration and bridge identifiers are dropped. When such an error returns
  through `Coordinator::mapped` it has no source span, and only the physical time
  is restored.
- **Context-free errors.** `RuntimeError::context_free` and the physical input
  checks in `create_session` use `span_index` 0 with `has_source_span` false.
  Consumers must test `has_source_span` and must not resolve index 0 to the first
  source span. Bundle validation previously did, which attributed physical
  configuration errors to the first source span; a regression test in
  `native/cosim-worker/tests/bundle_span.rs` covers the corrected behavior.

This section records current behavior. It is not an architecture decision and
does not change any supported construct, schema or protocol.
