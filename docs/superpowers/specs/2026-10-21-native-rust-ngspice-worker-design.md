# Native Rust/ngspice Worker Migration

Date: 2026-10-21

Status: Design approved by the owner on 2026-10-21. This document is a migration
design and roadmap, not an implementation plan or a production adoption record.
The owner selected the complete execution-worker scope. Implementation-plan
review is the next gate. No runtime implementation or new performance result is
included in this document.

## Intent and scope

Replace Python helpers throughout the Rust/ngspice execution worker, then compare
the complete native worker with Python/ngspice under equivalent semantics and
measurement boundaries. Success means a Python-independent worker with qualified
behavior and an auditable comparison; a speedup is a hypothesis, not a promised
outcome.

The shared CLI, deterministic frontend, elaboration, lowering, independent offline
verification, and parent supervision/publication may remain Python. The Rust worker
must not embed Python, load libpython, import Python modules, spawn Python helper
processes, or call back into Python. OpenVAF and ngspice remain external native
dependencies. A parent-managed execution process is not a standalone replacement
for the entire AMSForge product.

The migration covers the existing project mixed-execution surface, including
A2D/D2A, held-real sampling, source cross, same-time synchronization, passive probe
recording, native capability evidence, solver-profile readback, and applicable
CDR/CP-PLL observation and provenance generation. An incremental stage may support
less, but must reject the remainder explicitly and must not claim full migration.
Legacy single-source mixed commands, the event-only default, and a Rust frontend
are outside this proposal.

Authoritative contracts: [PRD](../../PRD.md),
[architecture](../../ARCHITECTURE.md), [AMS-IR](../../AMS_IR_SPEC.md),
[co-simulation](../../COSIM_PROTOCOL.md), [probes](../../PROBES.md), and accepted
[decisions](../../DECISIONS.md), especially ADR-010/011 and ADR-034. An accepted
follow-up ADR is required before changing production execution ownership or
default selection.

## Current evidence and alternatives

At `42d892b`, Docker dense medians are 24.578 seconds for Python and 30.092 seconds
for Rust; Podman medians are 24.680 and 29.893 seconds. The standard-density,
16-probe condition has about a 5% Rust overhead. These are three-repeat exploratory
CLI measurements, not pure solver or event-core measurements. See the
[header-bound investigation](../../performance/rust-mixed-header-bound-20261020.md).

Current Rust execution still uses the Python coordinator, ctypes ngspice adapter,
physical-frame consumer, recording helpers, and project worker. Prior diagnostics
found substantial framing and consuming costs. Their removal motivates this
design, but their historical timings do not quantify the remaining opportunity.

Two practical integration approaches are:

1. **Recommended: a native executable worker.** Reuse the Rust event core, connect
   ngspice directly, and communicate with the shared parent only through a captured
   input bundle, supervision pipe, terminal record, and result files. This provides
   a testable Python-independent execution boundary and retains crash isolation.
2. **A single long-running PyO3 entry point.** Move the same work behind one native
   call without Python callbacks. This can reduce transfer overhead, but retains a
   Python-hosted worker and does not meet the selected independence requirement.

The Python implementation remains the reference and a selectable production path.
Retain the current hybrid Rust path during migration for differential diagnosis;
retire its live mixed execution only after native qualification and compatibility
review. Saved protocol-2/3/4 inspection must remain usable.

## Ownership and execution boundary

The shared preparation phase captures original inputs and builds a versioned,
immutable execution bundle. It contains validated event IR, analog lowering
artifacts and runtime deck inputs, resolved bridges/monitors, numerical policy,
solver profile, prepared probe bindings/policy, source maps, original captured
inputs, hashes, and logical/resolved path identities.

Move the preparation currently repeated inside the Python worker to this shared
phase. Both comparison workers must consume the same prepared semantics. Do not
introduce a second Rust source translator. Rust validates bundle shape, versions,
hashes, supported capabilities, source references, and execution invariants before
loading native code; frontend validation does not replace this boundary check.

Do not silently reinterpret the current schema-1.3 captured-source job descriptor
as a prepared bundle. Define a separately versioned prepared execution payload and
an explicit worker-backend identity. Continue recording the event-engine identity;
it alone cannot distinguish the hybrid and native Rust paths. Reject unknown
versions or missing native workers without fallback. Preserve old job readers.
Exact schema fields and public selector spelling belong in the reviewed
implementation plan and protocol update before code is written.

| Responsibility | Target owner |
| --- | --- |
| Source analysis, elaboration, lowering, bundle preparation | Shared Python preparation |
| Event execution and exact physical time | Existing Rust core through typed APIs |
| Earliest-boundary selection and same-time convergence | Backend-neutral Rust coordinator |
| ngspice ABI, callbacks, source values, pause/resume, native monitors | Rust ngspice adapter |
| Traces, passive recording, bounded buffers, runtime evidence | Rust worker |
| OpenVAF invocation, logs, private result assembly, terminal record | Rust worker |
| Deadline, process-group cleanup, independent result validation, atomic publication | Shared Python parent |
| Offline replay and independent analytic/reference checks | Existing independent Python tools |

Separate Python bindings from reusable native logic so the worker links the event
core without a Python dependency. Keep solver-specific work out of the event core
and generic coordinator. Use typed commit/observation interfaces internally;
protocol-4 JSON frames are unnecessary between Rust components in one process.
Serialization remains at input/output boundaries. Preserve the semantic checks
currently enforced by the frame consumer as typed invariants and boundary tests,
rather than serializing internally solely to run the old parser.

## Semantic and operational invariants

- Preserve exact rational physical time, nominal/effective coordinates, insertion
  order, active/NBA ordering, zero-delay deltas, positive-delay scheduling, inclusive
  horizon, and separate dispatch/same-time iteration limits. Do not substitute
  floating-point coordinator time or enlarge event grouping.
- Preserve held-real arrival snapshots, ordered atomic A2D batches, source-ordered
  cross activation, final-value D2A batches, reevaluation, and bounded same-time
  convergence. Invalid input batches leave state and pending work unchanged.
- Preserve source-cross time-zero baselines, strict-side history, direction filters,
  duplicate/stale observation rules, owned-state initialization, and accepted-only
  sampling. Rejected native trials must not publish observations or update history.
- Use the same qualified patched ngspice binary, monitor capabilities, 0.1 fs
  refinement contract, D2A discontinuity handling, storage policy, solver options,
  maximum step, native-time normalization, and runtime-deck stop extension.
- Keep one circuit/library owner in one worker process. Verify ABI declarations
  against the pinned native headers and patches. Copy borrowed callback data before
  its lifetime ends; prevent reentrant mutable access and callback lifetime leaks.
  Catch Rust panics at C callback boundaries, latch failures, stop execution, and
  report failure after control returns; never unwind across C.
- Keep supervised foreground resume and verified native `num_threads=1` policy.
  Preserve source-located diagnostics, bounded logs/recording, finite numeric
  checks, signed-zero behavior, source identity, and deterministic trace encoding.
- The parent retains the absolute deadline, cleanup reserve, cancellation behavior,
  descendant cleanup, result inventory/hash/nonce validation, and final no-replace
  publication. A worker terminal record never authorizes publication on its own.
  Preserve supervisor-pipe ownership and refusal of unsupervised worker startup.
- Keep recording signal IDs, acquisition ordering, limits, canonical observation
  encoding, metadata, provenance, final integrity scans, and durability behavior.
  No speed claim may come from omitting probes, checks, compression, or fsync.

## Migration roadmap and exit evidence

Each stage is a separate reviewable delivery. Dependency order is intentional.
Do not change the mixed default during intermediate stages.

| Stage | Deliverable | Exit evidence |
| --- | --- | --- |
| M0: Freeze contracts | Responsibility inventory; prepared bundle and worker identity design; requirement-to-test map; frozen comparison protocol | Approved design/ADR and implementation plan; every existing worker responsibility has a target owner |
| M1: Native foundation | Python-independent core linkage, executable entry, strict bundle reader, terminal/error protocol; both workers consume common prepared inputs | Standalone native unit/integration tests; malformed bundle rejection; shared-preparation regression checks |
| M2: Direct ngspice adapter | Rust ABI/callback ownership, model loading, OpenVAF invocation, foreground resume, external sources, native capability/readback evidence | Mock ABI failure tests and installed analog/RC physical tests with the pinned library; no Python callbacks |
| M3: Native coordination | Typed event commits; exact-time coordinator; A2D/D2A, held-real, source cross, active/NBA and same-time handling | Differential deterministic-adapter tests; real feedback/crossing/synchronization gates on both launchers |
| M4: Complete worker output | Streaming traces, probes/compressed recording, state, native/solver evidence, CDR observations, private artifacts and integrity checks | Existing readers/verifiers accept outputs; parity/corruption/resource-limit tests; no Python executable or libpython available to the worker |
| M5: Production qualification | Parent integration, failure cleanup, installation/provenance, full claimed mixed subset | Required Docker/Podman gates run without optional skips; publication/cancellation/deadline tests; physical and offline replay acceptance |
| M6: Performance decision | Frozen Python/hybrid/native comparison; retained raw evidence and independent audit | Per-workload wall/CPU/RSS/output results, all failures disclosed; separate adoption decision |

Tests to preserve/extend include `tests/runtime/rust_core/test_cosim_parity.py`,
`test_error_parity.py`, physical-frame corruption tests, `tests/runtime/test_cosim*`,
`test_cross_cosim.py`, `tests/backend/test_ngspice_shared.py`,
`test_ngspice_supervised_adapter.py`, `test_project_job_*`, physical crossing and
source-cross tests, probe recording/compatibility/memory tests, source-cross
evidence replay, and required installed Rust mixed container acceptance. New Rust
tests must assert the same semantics independently of implementation structure.

The no-Python gate launches the native executable with a prepared bundle and the
required supervisor pipe in a worker environment without Python/libpython or the
AMSForge Python package. Observe loaded libraries and child executions; OpenVAF
is allowed. Merely removing `python` from PATH is insufficient. The supervising
test process may be Python outside that isolated worker environment.

Existing native CDR VCO capability failures must be reproduced on the reference
and resolved or explicitly scoped before claiming complete CDR qualification.
They must not be hidden by deselection, changed tolerances, or new golden data.
Partial non-CDR results remain useful but cannot establish full worker migration.

## Fair performance comparison

Retain three clearly labeled arms where practical: Python/ngspice reference,
current hybrid Rust/Python/ngspice control, and native Rust/ngspice candidate. The
primary migration comparison is native versus Python; the hybrid arm diagnoses
the effect of removing the language boundary. Freeze exact revisions, artifacts,
toolchains, release-build flags, image/library hashes, configuration, workload
list, repetition policy, metrics, and thresholds before official measurements.

Measure two boundaries, both explicitly named:

1. **Execution worker:** process launch with a prepared bundle through completed
   private output, including model compilation, execution, recording, runtime
   checks, finalization, and terminal record. Both workers use identical immutable
   prepared inputs and output/check obligations. An optional simulation-only timer
   is a separate diagnostic, not the worker result.
2. **User-visible CLI:** launch through input preparation, supervision, production
   validation, durable output, atomic publication, and exit. Count the common
   Python parent and its independent checks equally for both engines. Report
   original shipping Python separately if shared preparation changes its code;
   run a before/after Python regression comparison to expose that effect.

Keep the same native library, OpenVAF, tolerances, solver profile, maximum step,
horizon, thread count, source/deck/bridge inputs, probes, output semantics,
deadlines, and durable storage. Never pool the two timing boundaries. Runtime
backend identities may differ in manifests; scientific traces/state and required
recordings must retain their existing canonical comparisons. Do not silently
relax compressed-byte equivalence if a Rust codec emits different bytes: qualify
and approve any format/codec compatibility change separately before freezing the
official comparison.

The proposed official sampling policy is one explicitly excluded warmup followed
by five ordinary observations per arm/workload/launcher, using a predetermined
balanced arm order. Keep all failed, timed-out and cancelled attempts in the
record; do not retry them into successful distributions. Run Docker and Podman
sequentially without concurrent builds/tests/profilers. Record cache policy; do not
mix warm and cold-cache claims. Preserve raw observations and report medians,
ranges, paired ratios and completion rates; five observations are descriptive,
not a universal statistical performance guarantee.

Use standard mixed RC, event-density sweeps with fixed probe counts, probe sweeps
with fixed density, combined dense/probe stress, longer horizons, source-cross
feedback, analog-dominated control, and qualified CDR/CP-PLL workloads. Freeze the
exact parameter values and caps in M0. Capture process-tree CPU and concurrent
RSS, record/output counts and bytes, failures, and observed backend identity.
Separate instrumented profiles from ordinary results and identify inclusive
scope overlap. Sampled resource observations retain their documented limitations.

Every successful ordinary trial must pass independent event/synchronization and
analytic/reference checks. Run external benchmark-only checks after the timing
boundary for both arms; keep existing production checks within it. No same-time
boundary batching across causal feedback is permitted merely to improve timing.

Proposed adoption targets, requiring explicit acceptance before the freeze:
correctness and completion for every claimed workload; no per-workload ordinary
median wall ratio above 1.05; at most 0.80 on designated dense primary workloads;
RSS no more than Python plus max(5%, 4 MiB), per launcher. These borrow the prior
event-runtime policy as a starting point, not an already accepted mixed policy.
Report worker and CLI ratios separately and require the CLI nonregression gate
as well as the worker gate. Architecture completion and performance adoption are
separate outcomes. Publish measured slowdowns if targets are missed; do not
change targets after seeing results. No default change follows automatically.

## Review and next artifact

Review the native-executable boundary, retained Python parent/frontend, complete
worker responsibility list, stage exits, and proposed measurement policy first.
After written-design approval, produce a separate implementation plan with exact
crate/module boundaries, protocol fields, test commands, dependencies, individual
commit-sized tasks, and execution method. This roadmap does not authorize product
implementation or claim accepted performance thresholds.
