# M6.2 Recorded Observations and CSV/FST Export

Status: Specification and plan approved; implemented and qualified for the documented supported subset on 2026-10-15
Date: 2026-10-14
Milestone: M6.2, v0.6 Signal Probing and Waveform Tooling

## Purpose and accepted intent

Enable project CLI users, Python API consumers, and automation authors to record
signals selected by M6.1 and export them reproducibly for numerical analysis and
waveform viewing. Preserve source identity, initialization, available timing,
ordering, observation policy, and provenance in an authoritative recording.

The owner selected recording inside the existing project simulation flow followed
by offline export. Requested-time sampling is included, with qualification of
the numerical effects of additional solver stops. The owner requested FST instead
of VCD to reduce waveform file size and selected direct writing through libfst.
Compressed authoritative records and CSV export are also approved.

Success requires bounded streaming, unchanged event semantics, analog differences
within existing numerical policies, explicit unsupported-case diagnostics, and
atomic publication. Measure file-size reduction on representative recordings;
do not promise a universal compression ratio.

Source-of-truth references, in priority order: `docs/DECISIONS.md`, `docs/PRD.md`,
`docs/ROADMAP.md`, `docs/PROBES.md`, `docs/ARCHITECTURE.md`, and the approved M6.1
specification. The accepted CSV/FST decision supersedes the planned CSV/VCD
wording for M6.2; update those public documents during implementation.

## Scope and boundaries

Support the existing event-only and mixed project execution paths. Recording
does not introduce analog-only project simulation or single-source probing.
Reuse M6.1 signal identities, aliases, source spans, validated plans, adapter
bindings, and explicit material-change approval.

Capture supported scalar event commits, bridge transfers, supported accepted
analog observations, and explicitly requested analog observation times. Provide
CSV for supported scalar observations and FST for binary event signals.

Exclude interpolation, FST real/integer-vector expansion, VCD export, branch
currents, arbitrary expressions, new internal-node capabilities, GUI tooling,
and M6.3 offline alignment/inspection. FST support must not expand source-language
support. Recording a static-capability-approved signal still requires a supported
runtime capture binding.

## Architecture and ownership

```text
Captured project inputs + M6.1 plan + RecordingPolicy
                         |
              Current plan revalidation
              Runtime capture capability checks
                         |
               Existing project simulation
                 /          |          \
          Event commits  Bridge transfers  Analog adapter observations
                 \          |          /
                 Backend-neutral recorder
                         |
           Metadata JSON + compressed observation NDJSON
                         |
                  Offline export reader
                    /             \
                 CSV          libfst writer -> FST
```

Selection remains in `amsforge.probes`. Add focused recording model, policy,
codec, sink, export, and FST-adapter modules rather than placing all behavior in
project orchestration. The recorder consumes typed observations and has no
authority to mutate state, schedule source events, or reinterpret bridge behavior.
Native vector names, accepted-sample interpretation, and solver commands remain
inside the ngspice adapter.

Reuse EventSession commit boundaries, CosimCoordinator synchronization and
requested-observation support, and the privately staged TraceSink pattern.
Compose sinks/observers so existing event, assignment, synchronization, and
voltage artifacts retain their contracts. Bounded storage must include source
hooks and native callback queues, not only the final recording sink.

Mixed execution retains the existing supervised worker architecture. Capture
probe plan and recording-policy bytes, hashes, and diagnostic paths in the job
bundle; extend its strict versioned reader and result validation deliberately.
The worker validates against the captured inputs and never reopens mutable user
files. Parent publication checks the recording metadata and artifact digests.
Preserve execution deadlines, resource accounting, and worker cleanup.

## Recording policy and plan validation

Keep RecordingPolicy separate from the M6.1 selection configuration and saved
plan schema. Provide a frozen Python model and equivalent strict YAML/JSON
schema version 1.0. Reject unknown fields, duplicate keys, unsafe YAML, recursive
aliases, wrong types, unsupported versions, and nonfinite inputs.

Policy declares accepted analog samples and/or requested analog times. Event
commits and bridge transfers are captured at their own semantic boundaries, not
resampled onto an analog grid. Requested times use finite nonnegative decimal
strings interpreted as exact rational seconds, never JSON floating-point numbers.
An explicit time list must be strictly increasing and within the inclusive run
horizon. A regular grid has exact start, positive step, and inclusive stop; generate
it lazily instead of expanding a horizon-sized tuple. Validate the complete policy
before execution. Reject requests with no selected supported voltage probe.

Event-only recording preserves native ticks without assigning a physical unit.
FST export requires an explicit positive rational tick period supplied through
an exact decimal string. Mixed recordings use the existing captured tick period;
an export option cannot override it.

Check the saved plan against the current captured project, registry, bridges,
deck, and adapter environment. Invalid and pending plans cannot execute. Material
changes follow existing content-bound approval; do not silently approve them.
Store the actual revalidated plan and policy used, with semantic fingerprints
and captured-input hashes. An additional runtime check rejects operations or
bindings with no qualified recording implementation before simulation starts.

## Capture semantics

### Event values

Record each selected state slot's initial state before time-zero processes run.
An uninitialized slot has `initialized=false` and a null value, never an invented
zero. A valid initialized slot retains its scalar integer/real type.

Record every committed write, including equal-value reassignment, at the commit
boundary. Preserve tick, delta, scheduler phase, and stable commit ordering when
the source hook provides them. External writes use their actual provenance;
do not manufacture a DES phase for a boundary that has none. Initial records
are distinguishable from committed writes and do not trigger execution.

### Bridge values

Record actual transfers at the bridge's declared commit/drive boundary with
bridge identity, direction, value type, and transfer ordering. Preserve available
synchronization iteration and timing. A bridge transfer is not a continuous
voltage sample. Do not reconstruct transfers from the final event state or
infer missing transfer values from endpoint names.

### Analog observations

Capture accepted solver samples only through supported adapter bindings and
callbacks that establish accepted-observation evidence. Exclude rejected trial
points and crossing-refinement candidates. Do not assume every native callback
is an accepted sample; qualify the capture path, including resume and same-time
discontinuities. Unsupported capture paths fail clearly.

At each requested time, use the existing synchronization flow and obtain the
observation after that time's event/bridge settling completes. At time zero,
requested observations follow time-zero settling. Record the exact requested
time separately from the actual native observation time and endpoint evidence.
Existing numerical policy governs endpoint validation; a requested exact time
does not turn native solver time into exact source-event timing.

Requested observations and accepted samples remain separate records even if
their times coincide. Record acquisition kind explicitly. No interpolation or
artificial source triggers are introduced. Additional solver stops are an
explicit policy effect and require physical qualification.

## Authoritative artifacts and schema

Add a versioned metadata JSON file and gzip-compressed UTF-8 NDJSON observations
to the existing run directory. Use fixed gzip metadata, including no wall-clock
timestamp or temporary filename, to support reproducible bytes under pinned
versions. Existing run artifacts remain available.

Metadata binds schema version, completed capture status, selected signal IDs,
operations, scalar types, aliases, original source spans, revalidated plan,
recording policy, input/tool/backend identity, artifact digests, record counts,
and timing interpretation. Plan fingerprints alone are not a substitute for
source and execution provenance. Include per-stream counts so legitimate empty
streams are distinguishable from missing recording artifacts.

Observation records contain a recording sequence, signal ID, operation,
acquisition kind, scalar value type, initialization flag, nullable value,
available native tick/physical time, requested time where applicable, available
delta/phase/commit sequence, and source event/bridge/native-observation references.
Optional fields are absent when unavailable. Rational times use numerator and
denominator integers; native float times retain an exact hexadecimal encoding
of the captured float. Nonfinite values fail rather than entering successful
artifacts. Recording sequence means capture order, not invented cross-domain
causality; explicit source order fields remain authoritative for their domains.

Use strict versioned readers. Validate references, types, initialization/value
consistency, available ordering, counts, and integrity. Unsupported schema
versions, truncated compression streams, and inconsistent metadata fail.
Stream reads and writes with bounded buffers; metadata storage is proportional
to the selected signal set, not the number of observations.

## CSV export

Export a long-form table with one row per selected observation in stored order.
Include signal identity/path, operation, value type, initialization, value,
acquisition kind, exact time components or native float representation, requested
time, and available event ordering fields. Empty optional cells mean unavailable
metadata; initialization is explicit. Use deterministic headers, UTF-8, defined
newlines, round-trip-safe finite real formatting, and proper CSV quoting.

Do not align signals, fill missing values, interpolate, or discard equal-value
commits during CSV export. Those operations belong to separately designed
inspection/analysis functionality.

## FST export

Write directly using the GTKWave libfst C API behind a narrow adapter. Do not
generate an intermediate VCD. Pin the source revision and checksum, retain its
MIT and included dependency notices, and build the writer and an independent
reader tool in the headless toolchain. Record writer identity and compression
settings. CSV and capture do not require an installed FST writer; an unavailable
writer makes an explicitly requested FST export fail with an actionable diagnostic.

FST export targets selected event-value signals whose initialized values are
binary 0/1. Export uninitialized values as `x`; this display encoding does not
add four-state compiler semantics. Reject nonbinary initialized values rather
than coercing them. Allow explicit signal selection for export; incompatible
explicit selections fail instead of being silently omitted.

Declare hierarchy, deterministic aliases, and handles from saved signal metadata.
Use each physical time's final committed value for the waveform. Retain every
commit in the authoritative recording and state this projection in export
metadata. Never add fake time increments to represent delta cycles.

Choose a supported decimal FST timescale that represents every selected event
time exactly with an unsigned 64-bit timestamp. Check range and exact conversion
for the whole selected stream. Fail on unrepresentable times or overflow without
publishing output. Event-only recordings require the explicit tick period;
mixed runs derive physical times from their recorded contract. Do not use native
analog float timestamps for binary-event export.

Canonicalize hierarchy order, date/header metadata, compression settings, and
writing mode. Require repeatable FST bytes under fixed inputs and pinned tools,
and independently verify decoded waveform semantics. No cross-version byte
identity promise is made.

## Interfaces, publication, and compatibility

Extend `simulate --project` with explicit probe-plan and recording-policy inputs;
require the pair together. Preserve existing simulation behavior and artifacts
when neither is supplied. Expose the same operations through the Python core.

Add `amsforge probe export` with saved run, format (`csv` or `fst`), optional
signal selection, event-only tick period when required, and a new output directory.
Publish the exported file and export metadata as one atomic directory. The export
metadata identifies input recording digests, selection, time/projection policy,
writer identity, and output digest. Export never reruns simulation.

Retain probe command exit codes: 0 success, 1 execution/I/O/internal failure,
2 invalid input or unsupported export, and 3 plan approval required. Existing
simulate command exit conventions remain unchanged; recording diagnostics carry
structured causes without changing unrelated simulation errors.

Capture and compression occur in private staging. Publish a run only after all
required capture artifacts finish and validate. A capture failure prevents a
successful run publication. Offline export failure preserves the original run
and any pre-existing output. Refuse existing destinations and symlinks; concurrent
winners remain untouched. Clean up only invocation-owned resources, including
writer temporary files and supervised subprocesses.

Legacy saved runs remain valid for their existing consumers. Probe export
reports that recording was not performed rather than reconstructing observations
from legacy traces. This milestone introduces new artifacts, not a rewrite of
historical accepted results.

## Verification and acceptance

Inspect existing probe, EventSession, trace sink, synchronization, project CLI,
supervised worker, adapter, and container tests before changing behavior. Add:

- Policy strictness, exact decimals, list/grid boundaries, lazy grids, and
  recording-capability rejection beyond static selection validation.
- Initialization, equal-value commits, blocking/NBA/delta order, external writes,
  bridge transfer boundaries, and coincident observations.
- Accepted-sample qualification, rejected-point exclusion, requested-time
  post-settle capture, resume/discontinuity behavior, and honest native timing.
- Recording round trips, deterministic gzip bytes, bounded memory/queues,
  digest/count validation, truncation, and unsupported schema diagnostics.
- CSV round trips and FST independent-reader verification of hierarchy, aliases,
  initialization, values, exact times, final-value projection, nonbinary rejection,
  missing tick period, range failure, and unavailable writer.
- Repeated export bytes under pinned tools; representative FST/VCD size comparison
  using a test-only VCD reference, including observed compression ratio.
- Captured job inputs, worker/result validation, deadline handling, writer/capture
  I/O failure, atomic publication, concurrent destinations, and legacy-run refusal.

Compare probe-enabled and disabled runs for identical event order, assignments,
and final event state. For requested sampling, compare analog observations against
the baseline using each fixture's existing unchanged numerical policy, and check
event equivalence as well. Capture actual differences and solver/callback policy
in qualification evidence. Unsupported assumptions, skipped native tests, and
unqualified observation bindings must be reported explicitly.

Run focused suites, applicable broad regressions, and pinned Docker/Podman
headless acceptance. ADR-028 continues to exclude CDR from CI qualification;
use appropriate non-CDR physical fixtures. Do not change golden data or numeric
tolerances to obtain acceptance. Update README, PROBES, ARCHITECTURE, PRD/ROADMAP
CSV/FST wording, container dependency documentation, and M6.2 acceptance evidence.

## Self-review and handoff

This is one recording/export contract with staged implementation: typed policy
and artifacts, capture hooks, project/worker integration, CSV, libfst packaging
and FST export, physical/regression qualification, and public documentation.
The implementation plan must preserve those boundaries and select an immutable
libfst revision after checking its build and reader compatibility.

Self-review checks: no placeholders; accepted decisions are reflected consistently;
capture and export responsibilities are separate; initialization and timing loss
are explicit; unsupported assumptions have clear failure behavior; storage is
bounded throughout; existing execution supervision and compatibility are retained.
The next stage requires owner review of this written specification before invoking
writing-plans. Product implementation is not authorized by this document alone.

## External implementation references

- GTKWave format overview: https://gtkwave.github.io/gtkwave/intro/formats.html
- Official libfst source and license: https://github.com/gtkwave/libfst
- libfst writer API: https://github.com/gtkwave/libfst/blob/main/src/fstapi.h

These references inform the adapter design; pinned source and executable
qualification, rather than mutable upstream documentation, govern implementation.
