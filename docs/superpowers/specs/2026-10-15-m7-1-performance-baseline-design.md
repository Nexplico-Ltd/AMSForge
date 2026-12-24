# M7.1 Performance Baseline and Profiling

Date: 2026-10-15
Status: Approved and implemented; balanced M7.1 qualification complete. See the acceptance record for evidence and limitations.
Milestone: M7.1, v0.7 Performance Engineering

## Purpose and accepted intent

Give AMSForge developers reproducible evidence for choosing M7.2 optimizations.
The owner selected balanced coverage of event-only execution and small analog /
event feedback workloads, without a preselected performance bottleneck. Success
means that repeated measurements identify dominant costs and disclose what the
measurement cannot establish. No speedup is presumed.

The owner approved a dedicated benchmark runner with minimal optional internal
measurement, separate ordinary and profiled trials, independent workload axes,
resource and provenance reporting, explicit failure handling, and semantic
qualification. This specification makes those contracts concrete. Implementation
and benchmark execution follow written-specification and plan review.

Authoritative context is `docs/DECISIONS.md`, `docs/PRD.md` Sections 4 and 10,
`docs/ROADMAP.md` v0.7, `docs/ARCHITECTURE.md`, `docs/PROBES.md`, and
`docs/superpowers/specs/2026-10-13-post-v05-roadmap-design.md`.

## Scope and boundaries

Deliver a repository engineering tool, versioned workload definitions, optional
internal measurement, validated JSON results, a readable Markdown report, and a
recorded baseline in the pinned native environment. A public installed benchmark
CLI or public profiling API is not required. Ordinary project simulation remains
the execution path; benchmarks do not bypass compilation, subset validation,
supervision, or result verification.

M7.2 optimization, a Rust prototype, new compiler constructs, simulator upgrades,
new numerical tolerances, and changes to golden data are outside this milestone.
Existing bounded streaming and callback caches are baseline behavior. CDR remains
optional local investigation under ADR-028; it is not added to CI. External
CP-PLL inputs remain optional under ADR-027.

## Existing foundations

- `project_commands.py` performs preparation, lowering, compilation, execution,
  result serialization, validation, and publication.
- Mixed projects run through `project_job_worker.py` and the existing supervisor.
  The native compiler is another process; profiling only the CLI parent misses
  the runtime hot paths.
- `runtime/event_session.py` and `runtime/cosim.py` own DES and synchronization
  semantics. `backends/ngspice/shared.py` owns native callback entry points.
- The project supervisor already samples process-group resources. Its recorded
  values are not automatically complete measurements of an entire CLI trial.
- `scripts/release/runner_measure.py` monitors host capacity and storage. Host
  available memory is not process-tree memory usage.
- Existing probe equivalence, RC physical checks, and bounded-memory tests supply
  correctness gates, rather than performance baselines.

## Approach and component boundaries

Choose a dedicated runner plus small explicit measurement hooks. An external-only
runner cannot explain DES, synchronization, and recording costs. Comprehensive
always-on instrumentation adds unnecessary scope and changes measurement costs.

Separate responsibilities:

1. Workload definitions provide captured inputs, independent scenario parameters,
   expected behavior, and unchanged numerical policies.
2. The runner validates configuration, schedules sequential fresh-process trials,
   manages deadlines and cleanup, and records external measurements.
3. An internal collector records bounded aggregate timers and counters when
   explicitly enabled. It does not control scheduling or model state.
4. Resource collectors identify their scope, method, resolution, and availability.
5. Validation and reporting consume trial records and produce distributions and
   an overall qualification result.

Reuse existing supervision and publication helpers where their contracts fit.
Avoid a second simulator execution path or a general refactor. Worker measurement
configuration must be explicit in captured job data and validated at both ends;
do not rely on an unrecorded environment switch or runtime monkeypatching.

## Workload contract

Provide two required families:

- Event-only projects exercise recurring delayed processes, blocking and
  nonblocking assignments, same-time delta activity, and multiple scalar probe
  candidates using supported deterministic source.
- Small mixed projects exercise real ngspice execution, retained analog state,
  A2D / D2A feedback, DES dispatch, and voltage / event recording. Reuse the
  existing RC feedback and physical recording contracts as foundations. A
  constant analog observation alone does not qualify feedback coverage.

Each family has a fixed center scenario and one-axis-at-a-time variations in
event density, simulation duration, and selected probe count. Include recording
disabled, a small selection, and a larger selection. Keep available declarations
fixed when varying selected probe count. Record any unavoidable coupling, such
as denser feedback increasing analog work. Do not describe coupled work as an
isolated solver experiment.

Store exact scenario values in a strict versioned manifest before running the
baseline. It includes source/configuration/deck hashes, finite horizon, event
density definition, probe request and recording policy, solver settings, timeout,
warmups, repetitions, sampling interval, and expected checks. No implicit random
inputs or adaptive scenario changes are allowed.

Use one excluded warmup and five ordinary measured repetitions per scenario by
default; configuration may override these explicitly. Run internal timing and
detailed profiling as separate trials, excluded from ordinary distributions.
Native compilation runs freshly in every end-to-end trial. Warmup does not mean
an OS cold-cache guarantee; do not attempt system-wide cache flushing. Prepare
saved probe plans before the timed simulation and record that exclusion.

Choose numerical scenario sizes in the implementation plan, before measured
baseline execution, using existing supported fixture limits. A quick smoke
matrix is distinct from the full baseline and cannot satisfy baseline acceptance.

## Measurement modes and timing boundaries

Every trial declares `ordinary`, `instrumented`, or `profiled` mode. Ordinary
trials disable internal hooks. All modes record external wall time and available
resources. Internal instrumentation and detailed profiler runs are diagnostic
evidence, not substitutes for ordinary benchmark timings.

End-to-end wall time runs from child launch through exit, including production
compilation, supervision, validation, and publication. Report container launch
time separately if measured externally; never mix host launcher time with
in-container CLI time. Exclude image build, benchmark input generation, probe
plan preparation, post-run semantic checks, and report generation, and disclose
these boundaries in the report.

Instrumented trials cover frontend/elaboration/IR and lowering, native
compilation, adapter initialization, transient execution, finalization, and
parent-side validation/publication. Preserve process identity and timer scope.
Repeated preparation in the parent and worker counts as actual work.

Within execution, collect DES dispatch, native callback handling, coordinator
processing, and trace serialization/write costs. Timers use monotonic clocks,
record call counts, and distinguish inclusive from exclusive time. A nested
collector subtracts measured children for exclusive values; overlapping scopes
across processes are not added into a claimed wall-time partition. Uncovered
time remains explicit, rather than being attributed to the solver.

Native advance calls include callback activity. Label their duration as native
call inclusive time, not pure solver time. Even subtracting measured Python
callbacks does not independently establish pure analog solving cost. Python
profiling covers both event execution and the supervised mixed worker; parent
profiling alone is insufficient. Detailed profiles identify their process,
profiler, and mode and may have costs that overlap aggregate timers.

## Metrics and resource fidelity

Record per trial:

- end-to-end wall time and available process-tree user/system CPU time;
- sampled concurrent process-tree RSS maximum and sampling interval;
- simulation output bytes, excluding benchmark telemetry and duplicated reports;
- dispatched event count, committed assignment count, and event throughput;
- callbacks by defined native callback entry point, analog `advance` calls, and
  logical synchronization counts by named coordinator operation;
- actual OS voluntary/involuntary context switches when observable, separately
  from logical synchronization counts.

Event throughput is dispatched DES events divided by end-to-end wall time and
is labeled accordingly. Instrumented execution-only throughput, if present,
uses a separate metric name and denominator. A count derived from saved traces
identifies its artifact and derivation; unavailable counters are not inferred
from a different kind of record. Counter definitions exclude or include startup
explicitly and remain stable across trial modes.

Run the collector inside the same PID namespace as the measured CLI. Include
the CLI, its supervised worker, and compiler descendants, including separate
process groups. A process group alone is not the complete tree. Identify Linux
processes by PID and start time to avoid PID reuse. Keep observed cumulative CPU
values for exited descendants without counting a parent's child totals again.
Short-lived unobserved children and inaccessible records limit completeness;
record this as partial measurement. Use terminal accounting where available,
with a documented non-overlapping scope. No sampled CPU value is claimed exact
when coverage cannot be established.

Concurrent RSS is the sum at each sample, then the maximum of those sums; never
sum independent per-process maxima. Shared pages can be counted repeatedly and
short peaks can be missed. Report this as sampled RSS, not exact unique memory
or an exact peak. Existing supervisor metrics may supplement, but cannot
silently replace, whole-trial metrics. The initial implementation does not
require privileged cgroups or a new resource-service dependency.

Each resource metric carries value, unit, method, scope, and availability
(`available`, `partial`, `unavailable`, or `not_applicable`) plus a reason when
coverage is incomplete. Zero is a measured value, not a missing-value sentinel.

## Provenance and result artifacts

Use a strict schema `1.0` for configuration and results. Reject unknown
configuration keys and invalid numeric values. Results contain no NaN or
infinities. Save a resolved configuration, environment record, per-trial records,
logs, internal telemetry and profiles, a summary JSON, and a Markdown report in
one new output directory. Preserve simulation artifacts in per-trial directories
so semantic checks and size accounting can be reproduced.

Record source revision and dirty state, workload/input hashes, benchmark tool
identity, Python and dependency versions, native tool and library identities,
container profile/image identity when applicable, CPU/OS identity, CPU limits
and affinity, thread settings, and relevant effective environment settings.
Unavailable provenance is explicit; do not dump unrelated environment variables.
Hash the resolved configuration and retain effective values alongside hashes.

The summary includes all measured trial values, successful sample count,
minimum, maximum, median, and first/third quartiles using a named fixed
quantile method. Keep separate distributions per scenario, mode, environment,
and launcher. Never pool Docker and Podman results or remove outliers silently.
Warmups remain recorded and excluded. Missing metrics do not become numeric
observations in aggregation.

Timing/resource values are naturally variable. Determinism applies to workload
generation, semantic artifacts, ordering and report computations for the same
trial inputs, not to identical measured timing bytes across executions.

## Failure handling and publication

Each trial records success, execution failure, timeout, measurement failure, or
semantic validation failure, with exit status and bounded diagnostic references.
Stop and confirm cleanup of owned subprocesses on timeout or cancellation using
the production supervision contracts. If cleanup cannot be confirmed, retain
private diagnostics and report failure; do not claim successful publication.

Failed trials remain visible and do not enter successful-sample distributions.
Do not replace them silently with retries. A missing native tool cannot silently
substitute a fake adapter. Partial optional resources permit a qualified result
with limitations; missing required wall-time or semantic evidence fails a trial.

Stage reports privately and publish the complete bundle atomically without
replacing an existing destination, including a complete failed report when
cleanup succeeded. An overall successful baseline requires every configured
required repetition and semantic check to pass. Operational failure before a
complete report is available leaves no successful bundle. Distinguish failure
diagnostics from successful simulation artifacts.

## Verification and acceptance

Tests cover workload determinism and unsupported requests, strict result schemas,
timer nesting, counters, stable aggregation, missing values, and size accounting.
Controlled subprocess fixtures cover worker descendants in separate sessions,
PID reuse records, disappearing processes, non-overlapping CPU accounting,
concurrent RSS maxima, timeout, failure, cleanup, and destination races. Inject
clocks and resource snapshots for numeric assertions; do not assert host speed.

Compare instrumentation disabled/enabled event traces, assignments, state,
synchronization, source mapping, and recording content under existing contracts.
Check analog values against the existing scenario-specific numerical policy.
Requested sampling that changes solver stops is a separately identified policy;
it is not a transparent instrumentation toggle. Verify optional collectors keep
bounded aggregate state rather than retaining per-event timing records.

Run focused tests, practical broad regressions, and required installed small
event/mixed checks under both Docker and Podman with pinned dependencies. No
required physical check may silently skip during qualification. Execute and save
the full baseline separately from CI smoke checks. Performance values do not
become host-dependent CI thresholds.

Publish `docs/PERFORMANCE.md` describing reproduction, metric definitions,
measurement limits and exclusions, plus an M7.1 acceptance record linking the
executed evidence. Update architecture and roadmap status only to the extent
proved. README gains a short pointer to the engineering workflow.

M7.1 is complete when balanced workloads have validated repeated ordinary
measurements, worker-aware diagnostic profiles, complete provenance or explicit
resource limitations, and unchanged correctness evidence. The acceptance report
identifies dominant measured costs and proposes M7.2 candidates. Freeze numeric
improvement targets and regression budgets after baseline review and before
evaluating optimizations; this specification deliberately presumes none.
