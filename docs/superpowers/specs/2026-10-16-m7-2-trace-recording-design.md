# M7.2 Trace and Recording Improvements

Date: 2026-10-16
Status: Written specification and native implementation plan approved by the owner on 2026-10-16. Execution completed; this optimization unit remains unaccepted because the frozen improvement targets were missed in both launchers. See `docs/acceptance/m72-trace-recording.md`.
Milestone: M7.2, first optimization unit of v0.7 Performance Engineering

## Purpose and accepted intent

Reduce end-to-end execution time by reducing measured Python trace and probe
recording overhead, while retaining existing deterministic artifacts, validation,
event ordering, numerical policies, and bounded storage. The owner selected
approach A: investigate trace and recording work before DES queue or dispatch
changes. The owner approved the workload targets and regression budgets below.
Those approvals permit this written design; they do not approve implementation.

Authoritative context is `docs/DECISIONS.md`, `docs/PRD.md` Section 4 and the
post-MVP delivery sequence, `docs/ROADMAP.md` v0.7, `docs/ARCHITECTURE.md`,
`docs/PROBES.md`, `docs/PERFORMANCE.md`, and
`docs/acceptance/m71-performance-baseline.md`.

## Evidence and scope

M7.1 qualified all 112 trials per launcher in the fixed 14-scenario event/mixed
matrix. Instrumented observations identify trace encoding and recording append
as candidates, rather than proving the benefit of a particular optimization.
For example, event-probes-16 recording append took 2.592 s under Docker and
2.485 s under Podman in diagnostic runs. These are not ordinary timings or
disjoint wall-time partitions. Parent cProfile thread attribution is uncertain;
use aggregate scopes and worker call structure as corroboration only.

Primary production scope:

- `runtime/trace_sink.py`: bounded ordered NDJSON serialization and writing.
- `probes/recording/codec.py`: typed observation validation and canonical encoding.
- `probes/recording/sink.py`: ordered encoding, deterministic gzip, byte buffering,
  counts, finalization, and cleanup.

The recording encoder also serves offline inspection. Its standalone callers
retain the same behavior. Existing trace encoder reuse, callback caches, and
streaming are baseline features and cannot be counted as new improvements.

DES dispatch, queues, assignment semantics, synchronization, native callbacks,
solver settings, native tools, language support, IR and artifact schemas, public
CLI options, new dependencies, and Rust are outside this optimization unit.
CDR remains optional local coverage under ADR-028. External CP-PLL inputs retain
ADR-027's boundary. Do not change reference data or numeric tolerances.

## Approach and responsibilities

Keep the current execution path and component boundaries:

1. Producers construct trace records or immutable `Observation` instances.
2. Codecs validate and encode owned per-record values without retaining history.
3. Sinks serialize access, buffer bounded output, and preserve append order.
4. Existing staged publication verifies and publishes complete run artifacts.
5. Repository performance tooling measures full production CLI invocations and
   independently validates their outputs.

First remove repeated setup from observation encoding. For exact `Observation`
instances, derive immutable field metadata once instead of calling `fields(row)`
for every record. Reuse a sink-owned canonical JSON encoder within the existing
sink lock. Keep `encode_observation(row)` callable independently with equivalent
validation, errors, and output. A private helper may accept preconstructed encoder
state; it must not expose a trusted mode that skips validation. Preserve existing
subclass behavior by retaining dynamic field discovery for subclasses rather
than silently dropping extra dataclass fields. Do not add an unbounded type cache.

Then evaluate avoidable allocation and output overhead within the trace sink,
such as writing a joined bounded batch instead of repeated text writes. Adopt a
candidate only with byte equivalence and full-workload evidence. The trace sink
already owns an encoder; reusing it again is not an optimization. Keep the generic
mapping interface, mapper invocation order, and canonical JSON rules. Handwritten
JSON serializers and schema-specific producer rewrites are outside this unit.

Compression level, gzip metadata, byte-buffer limit, and gzip write boundaries
remain unchanged. Investigating recording cost does not require changing the
compression algorithm or trading larger artifacts for faster output. No retained
cache may contain observations, numeric values, timestamps, native pointers, or
source-dependent history.

Each candidate is a separate reviewable change. Use local diagnostics to select
work; do not retain a candidate solely because its microbenchmark improves.
If these bounded changes cannot meet the targets, record the shortfall without
expanding into DES or relaxing the targets silently.

## Compatibility and failure behavior

Preserve canonical sorted JSON keys, compact separators, UTF-8 without ASCII
escaping, finite numeric values, newline termination, optional-field omission,
explicit null initialization, negative zero, exact rational coordinates, native
time hex strings, reference order, source locations, and record sequence.

For the same records and pinned dependencies, require identical trace bytes,
identical uncompressed observation bytes, and identical compressed recording
bytes. Preserve gzip level 6, zero mtime, absent filename, and current chunking.
Metadata hashes and counts must describe the actual unchanged recording bytes.
Whole manifests can differ in recorded revision, environment, and captured path;
those provenance differences are not erased to obtain equality.

Retain validation on every append, including type/initialization consistency,
finite values, operation/acquisition compatibility, timing constraints, reference
uniqueness, record size, and contiguous recording sequence. Preserve existing
exception classes and structured error codes for invalid observations. Do not
broaden the accepted input set or move errors to an offline reader.

Retain the trace sink's 1024-record buffer and recording sink's configured byte
limit. Oversized individual recording rows retain the existing direct-write path
after successful size validation. A joined trace batch can temporarily duplicate
the buffered text, but must remain bounded by the current batch, not run length;
its RSS effect is subject to the budget below.

Locks continue to cover validation, mapper/encoding work, ordering and writes.
Do not share mutable encoder state across independent sinks. Finish remains
idempotent, append after finish fails, and abort removes the owned staged file.
Encoding, write, flush, compression, close, and fsync failures must propagate to
existing cleanup/publication handling. No failed run becomes a successful result,
and no existing destination is replaced.

## Frozen performance targets

Use ordinary full-CLI wall-time medians, separately for Docker and Podman:

| Workload or metric | Required outcome |
| --- | --- |
| event-probes-16 wall time | At least 10% reduction |
| mixed-probes-16 wall time | At least 5% reduction |
| Each of all 14 scenarios, wall time | At most 5% increase |
| Each scenario, sampled process-tree RSS median | Increase at most the larger of 5% of the control median or 4 MiB |

For control median B and candidate median C, speedup acceptance is
`C <= 0.90 * B` for event-probes-16 and `C <= 0.95 * B` for mixed-probes-16.
The all-scenario time budget is `C <= 1.05 * B`; memory is
`C <= B + max(0.05 * B, 4 * 1024 * 1024)` when measured in bytes.
Both primary targets and every regression budget must pass for each launcher.
Missing required memory evidence cannot establish that its budget passed.

These are adoption criteria, not predicted improvements. No speed threshold is
added to host-dependent CI tests. A missed criterion is reported as a missed
criterion; do not revise it after observing a candidate to qualify that candidate.

## Comparison protocol and provenance

Preserve `scripts/performance/baseline.json`, generated workload contents,
recording policy, 32 scalar candidates, 1 us mixed nominal/maximum step, RC
tolerances, deadlines, resource interval, thread settings, and measurement
boundaries. Use the pinned Python/native dependencies. Install each measured
revision normally; do not use `PYTHONPATH=src` for qualification.

Use `10c2ede` (resolved to its full commit identity in execution evidence) as
the pre-optimization control. It contains the qualified M7.1 implementation and
its metadata correction. The design-only commit can be included in control
provenance without claiming a production behavior change.

Execute a fresh full control matrix and a full candidate matrix in the same
host/resource configuration, separately under each launcher. Each matrix retains
one excluded warmup, five ordinary repetitions, one instrumented and one profiled
trial per scenario. Launch matrices sequentially without other qualification
loads; record their order and timestamps. Native compilation remains inside CLI
wall time; builds, container startup, generation and postchecks remain outside.
This yields 112 trials per revision per launcher. Keep launcher and mode groups
separate, including when reporting total qualification effort.

The same-session control is the denominator for the frozen criteria. Also report
its comparison with the saved M7.1 baseline at `8b6b18d`, with environment and
measurement limitations. Historical results are not pooled with fresh samples.
Record changes in host conditions explicitly; an unrepresentative or mismatched
comparison cannot establish adoption.

Retain all raw samples, inclusive quartiles, minima/maxima, sampled resource
coverage, output sizes, event/assignment counts, workload hashes, source/package
identity, container identity, native binary digest, dependency versions, affinity,
cgroup limits, and thread settings. Compare compatible environment settings;
source-dependent package and image digests are expected to differ and must be
recorded. Diagnostic aggregates explain changes, but do not replace ordinary
timings or establish pure solver speed.

No outlier removal, failed-trial replacement, or selective rerunning of losing
scenarios is permitted. An operationally invalid comparison stays in the evidence;
any replacement is a separately labeled complete comparison with its reason.
Comparison calculations and explicit per-criterion pass/fail values belong in a
repository-local report artifact, with focused tests if new calculation code is
introduced. No general public benchmark API is needed.

## Verification

Inspect and extend existing codec, sink, memory, recording/export/inspection,
runtime trace, and installed performance tests before modifying behavior.

- Differential encoding tests use the pre-change algorithm as an independent
  test oracle. Cover every acquisition kind, omitted/null fields, integer and
  real values, negative zero, Unicode and escaping, exact rational/native time,
  source references, and accepted dataclass subclass behavior.
- Invalid-input cases cover malformed identities, booleans masquerading as
  integers, nonfinite values, contradictory timing/state, duplicate references,
  sequence gaps, and record-size limits, retaining failure codes and cleanup.
- Compare full trace bytes, decompressed recording bytes and gzip bytes across
  buffer boundaries, direct-write rows, finish, and repeated runs. Exercise
  mapper behavior, multiple independent sinks, and existing lock guarantees.
- Inject output/finalization failures to verify error propagation and owned-file
  cleanup through the existing publisher. Do not claim rollback of arbitrary
  partial writes inside a private stage; publication is the external boundary.
- Retain the existing 100,000/1,000,000-observation bounded-memory checks. Test
  the meaning of any new batch allocation, without timing assertions in unit tests.
- Run existing event/NBA/delta, physical-time, synchronization, source-mapping,
  probe/export/inspection and recording-toggle regressions. Independent mixed
  RC checks retain `1e-6 + 1e-4 * abs(expected)` and full horizon coverage.
- Run installed event/mixed checks under both pinned launchers and the practical
  broad non-CDR regression/profile gates. Required native qualification must
  execute rather than pass through optional skips.

Across revisions, compare stable event, assignment, state, synchronization and
recording content after accounting only for explicitly identified provenance
path differences. For new-versus-old encoder checks within one execution, require
literal bytes. Analog acceptance continues to use the existing numerical policy;
do not replace it with an invented byte-equality requirement across native runs.

## Documentation and completion

Likely changed files are the three production modules above, focused tests under
`tests/runtime`, `tests/probes`, and `tests/performance`, a repository-local
comparison helper if needed, `docs/PERFORMANCE.md`, `docs/ARCHITECTURE.md`,
`docs/ROADMAP.md`, and a new `docs/acceptance/m72-trace-recording.md`.
Update README only if its user-facing guidance needs correction.

The acceptance record identifies exact adopted changes, control/candidate
revisions, full comparison results, failed attempts, semantic and numerical
gates, evidence locations and hashes, and limitations. Keep generated measurements
under ignored artifacts rather than committing build output or full traces.
Preserve the original M7.1 acceptance record as historical evidence.

This unit qualifies only when all frozen targets, regression budgets, artifact
compatibility and correctness gates pass. If they do not, preserve useful findings
and explicitly leave optimization acceptance incomplete. Completion does not
claim universal simulation acceleration or completion of the M7.3 investigation.

## Risks and limitations

Per-record validation, compression, frontend startup or publication may dominate
enough that setup/allocation reductions miss the end-to-end targets. Joined trace
writes can exchange Python overhead for temporary batch memory. Shared encoding
code affects offline inspection as well as live capture. Existing subclass
acceptance requires care when specializing fixed field metadata.

Five samples provide descriptive medians, not proof of a population-wide speedup.
Host drift and shared filesystem/cache conditions remain possible without an
exclusive-host or cold-cache guarantee. RSS is a sampled concurrent sum, may
double-count shared pages, and can miss peaks. CPU and OS context-switch sampling
remain partial. Report these limits without inventing missing zero values.

## Next review stage

The owner approved this specification, the implementation plan and native
execution on 2026-10-16. Full measurements and correctness gates are complete.
Both primary end-to-end improvement targets were missed in Docker and Podman,
while all regression, RSS and artifact gates passed. Preserve this optimization
unit as incomplete; do not relax targets or expand its scope silently. The next
M7.2 work requires a separately reviewed design. M7.3 remains conditional.
