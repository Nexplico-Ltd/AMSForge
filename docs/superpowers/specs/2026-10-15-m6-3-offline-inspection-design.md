# M6.3 Offline Waveform and Event Inspection

Status: Specification and native plan approved; implemented and qualified for the documented supported subset on 2026-10-15
Date: 2026-10-15
Milestone: M6.3, v0.6 Signal Probing and Waveform Tooling

## Purpose and accepted intent

Help a model author debug one completed project run without rerunning simulation.
Show selected observations together with corresponding assignment and bridge
evidence, preserving initialization, repeated writes, timing, and available
execution order. Success means an engineer can trace a recorded value back to
its saved evidence and distinguish known order from unavailable information.

The owner selected single-run debugging, CLI text plus JSON output, and a common
timeline with evidence references. The owner approved the input, timing, display,
integrity, bounded processing, and qualification contracts described below.
Two-run comparison, graphical reports, and a public Python API are not required
for this milestone. Internal typed interfaces support the CLI without committing
to a separate public Python API.

Authoritative context: accepted decisions in `docs/DECISIONS.md`, product
contracts in `docs/PRD.md`, M6.3 in `docs/ROADMAP.md`, `docs/PROBES.md`,
`docs/ARCHITECTURE.md`, and the approved M6.1/M6.2 specifications. Inspection
does not extend compiler support or change runtime or numerical semantics.

## Scope

Accept completed M6.2 event-only and mixed project recordings. Require
`probe-recording.json` and `probe-observations.ndjson.gz`. Use saved
`assignments.ndjson`, `synchronization.ndjson`, `model.ir.json`, and
`origin-map.json` when present
for evidence enrichment. Read `manifest.json` when present to check its recording
bindings. The authoritative recording pair remains sufficient for observation
inspection; missing supplemental evidence is reported explicitly.

Only recorded signals enter the timeline. Supplemental traces enrich those
observations; they do not expand selection to unrecorded signals. An event commit
and its matching assignment produce one timeline row with attached evidence,
rather than two apparent changes. Bridge transfers similarly attach their
matching synchronization records. Initial and analog rows remain inspectable
without assignment or bridge matches.

Do not reconstruct recordings from legacy traces or FST/CSV, interpolate, carry
values forward, infer crossings, invent causal edges, replay simulation, load
native libraries, or open original source paths. No HTML, interactive GUI,
waveform plotting, reference comparison, or performance benchmark subsystem is
included. Existing CSV/FST export behavior and recording schemas remain intact.

## Command and selection

```sh
amsforge probe inspect --run RUN
amsforge probe inspect --run RUN --signal top.counter --from-tick 10 --to-tick 20
amsforge probe inspect --run RUN --signal sig_HASH --from 0.000001 --to 0.000002 \
  --format json --output inspection.json --all
```

Register `inspect` alongside existing probe commands. Options:

- `--run DIR`: required completed recording directory.
- `--format text|json`: default `text`; both render the same inspection model.
- Repeatable `--signal ID_OR_PATH`: exact recorded signal ID, canonical path,
  or recorded alias. Match against saved metadata only. Deduplicate matches and
  preserve canonical metadata order. Reject unknown or ambiguous selectors.
  Without selectors, inspect all recorded signals. Path spelling follows the
  existing probe path convention; ambiguous dotted spellings require signal IDs.
- `--from SECONDS` and `--to SECONDS`: inclusive nonnegative finite decimal
  bounds, parsed exactly as rationals. Omitted endpoints are unbounded.
- `--from-tick TICK` and `--to-tick TICK`: inclusive nonnegative integer bounds
  for event-only recordings. Tick bounds and second bounds are mutually exclusive.
  Mixed recordings reject tick bounds because their event arrivals can occur
  between tick-grid points.
- `--tick-period SECONDS`: positive exact decimal period for event-only seconds
  display and filtering. Without it, event-only inspection uses ticks. Mixed
  recordings use their saved period and reject overrides. Seconds bounds on an
  event-only recording require this option.
- `--limit N`: positive maximum displayed rows, default 200; `--all` removes the
  display limit and is mutually exclusive with an explicit limit.
- `--output FILE`: optional new regular output file; otherwise write stdout.
  Refuse existing destinations and symlinks; the parent directory must exist.

Reject reversed bounds and incompatible options. A valid selection with no rows
in range succeeds with an empty timeline and explanatory counts. Unknown signals
remain errors even when the range would be empty. Do not inject an earlier value
at the range start: this is an observation timeline, not a reconstructed state
table. Display limits affect output only, never input validation.

## Timing and ordering

Keep original tick, physical rational time, native hexadecimal time, requested
time, delta, phase, source sequence, and observation sequence as separate fields.
Never replace a native timestamp with a decimal approximation.

The timeline coordinate is:

1. The native tick for an event-only run without a supplied period.
2. Tick multiplied by the explicit period for an event-only seconds view.
3. The recorded physical time for mixed event and bridge records.
4. The exact requested time for requested analog snapshots, with native actual
   time retained separately as recorded acquisition evidence.
5. The exact rational value of the native binary float for accepted analog
   samples, obtained without decimal rounding.

Range filtering uses this coordinate. Requested snapshots represent their
declared request coordinate under the existing endpoint normalization contract;
the output labels that basis and retains the native actual coordinate. No extra
time tolerance, time grouping, rounding, or artificial delta offset is added.

Sort by the exact timeline coordinate, then original observation sequence.
Observation sequence is the recorded capture order for equal coordinates, not
a universal physical or causal ordering. Sorting can differ from capture order
when requested and native coordinates differ; preserve both explicitly.
Event rows retain their recorded delta and phase, without using those fields to
invent phases for analog rows or order independent bridge streams. Ties are
marked as capture order with cross-domain causality unspecified. The inspector
does not infer that all active rows precede all NBA rows across synchronization
iterations. Stable order and every same-time write survive JSON and text output.

## Evidence alignment

Each input NDJSON row receives a zero-based record index and a one-based line
number. These are artifact references, distinct from runtime sequence fields.
Evidence references include the artifact name, its consumed SHA-256, and index.

### Assignments

The current `passive-commit-v1` hook assigns a global commit sequence in assignment
append order, including bridge baselines and sampled-real commits. For an
`event_commit`, use its recorded `source_sequence` as the candidate assignment
record index. Do not index into a signal-filtered trace. Validate process ID,
statement ID, value and type, actual time, and every shared delta/bridge/nominal
time field. Do not require fields absent by design from baseline records.

Resolve the selected signal path through saved `origin-map.json` symbols when
available and check it against the assignment target. With saved IR, the matched
source statement target must agree with that target; bridge-generated assignments
must agree with the saved bridge descriptor's symbol. The saved plan's backend
binding keys describe signal identity and do not themselves record a flattened
event-state slot. Without the required mapping artifacts, label target identity
validation unavailable while retaining checks of all shared recorded fields.
Preserve available
statement source spans and instance origin mappings from saved artifacts;
recorded signal locations remain available independently. Missing source files
do not affect inspection.

The legacy assignment format lacks scheduler phase and insertion sequence.
Keep those observation fields with their own provenance rather than claiming
they were checked against the assignment row. Missing source sequence gives
`unresolved` evidence, never a guessed match by time and value.

### Bridge transfers

Bridge transfer sequence counts transfers globally; it is not the synchronization
row index. Match on bridge ID, direction, exact physical time, iteration and
typed value. Map `a2d` to `a2d-commit`, `d2a` to `d2a-apply`, and `sampled_real`
to `sampled-real-commit`. Check recognized synchronization record schemas.

A unique compatible candidate yields `matched`. Multiple candidates yield
`ambiguous`, retaining bounded indexed candidate references on disk rather than
choosing one. Do not assign a transfer sequence to a synchronization row that
does not record one. Missing supplemental artifacts yield `unavailable`.
With a present relevant trace and an explicit reference contract, zero compatible
candidates or contradictory shared fields are integrity failures.

`initial` and analog rows have `not_applicable` assignment/bridge evidence.
Native observation IDs, acquisition contracts and existing references remain
visible. General synchronization stages and scheduler dispatches are not
presented as extra signal observations. `events.ndjson` is not required or
consumed for this milestone; observations already carry available scheduler
metadata, and no dispatch-to-assignment relation is inferred.

## Integrity and provenance

Reuse the complete `RecordingReader` validation contract. Validate all recording
rows, including unselected signals and rows outside the requested range. Strictly
parse every supplemental artifact actually consumed, reject duplicate JSON keys,
nonfinite values, malformed times, invalid known-schema records, unsafe paths,
symlinks and non-regular files. Use fixed artifact names and existing recording
metadata limits; supplemental NDJSON rows have a 1 MiB limit and consumed JSON
metadata has a 16 MiB limit. Unsupported versions fail explicitly.

When the run manifest is present, verify its recording artifact digests against
the authoritative pair. Check supplemental hashes wherever the saved format
binds them. Existing M6.2 runs do not uniformly bind all supplemental traces to
the recording: compute consumed hashes and label such evidence `content_checked`
with `recording_binding: unavailable`, instead of claiming authenticated or
historically hash-bound evidence. Cross-check matches even when a hash binding
exists. Missing supplemental files are reported; present malformed files fail.

Snapshot consumed inputs into private temporary storage while hashing them and
checking their original file identities/content before completion. All parsing,
alignment and rendering operate on those snapshots. Recheck recording digests
and all consumed original inputs after analysis; detected changes fail without
publishing a successful result. This detects observed modifications; it does not
authenticate coherent replacement of an entire saved bundle.

Record inspector version, query, selected signals, original recording policy,
execution provenance, consumed artifact hashes, evidence availability and time
basis. Absolute temporary paths, current timestamps and process IDs are excluded
from deterministic output. Unsupported source semantics are never approximated.

## Output model

JSON schema version `1.0` is a single document with:

- `status: completed`, inspector version and normalized query;
- signal inventory entries with canonical paths, aliases, types and locations;
- recording policy, original provenance, time basis and consumed input digests;
- evidence availability and hash-binding descriptions;
- `matched_count`, `displayed_count`, and `truncated`;
- a timeline array, ordered as specified above.

Each timeline row contains its coordinate and basis, complete original
observation, signal ID, and assignment/bridge evidence status and references.
Matched evidence includes its validated original row; ambiguous bridge evidence
includes candidate count and indexed references, without duplicating unlimited
candidate payloads in memory. Represent exact times as reduced numerator and
denominator objects; native hex timestamps and integer values remain lossless.
Use canonical JSON conventions already used by recording codecs.

Text output renders the same result with a query/provenance summary and a table
of coordinate, signal path, acquisition, value/initialization, available DES
order, observation sequence and evidence reference/status. Explain time basis,
capture-order ties, absent evidence, and truncation. Keep process/statement and
bridge details on associated continuation lines. Use deterministic escaping
for names and values, including control characters; no terminal-color dependency.
Text decimal approximations, when shown, are labeled and accompany exact times.

## Architecture and bounded processing

Add focused internal modules under `amsforge.probes.inspection`:

- immutable query, row, evidence and summary models;
- strict saved-artifact readers and provenance validation;
- assignment/bridge evidence alignment;
- exact timeline sorting/filtering and bounded storage;
- text/JSON rendering and CLI integration.

Reuse recording readers, decimal-time parsing, saved plan/IR codecs and existing
atomic publication helpers. Keep native vector interpretation in adapters;
inspection depends only on saved backend-neutral records and recorded evidence.

Use a private disk-backed index and sort store, such as standard-library SQLite,
for assignments, synchronization candidates and timeline rows. Exact rational
sorting must use rational comparison (for example, a registered comparator over
canonical rational keys), never floating-point SQLite numeric ordering or
lexicographic numerator ordering. Read and render rows incrementally, with a
fixed database cache budget. Signal metadata stays bounded by existing metadata
limits; memory must not grow with observation count or same-time tie count.
Do not gather all rows or an entire timestamp group into a Python list.

Full input validation and alignment precede successful output. Spool rendered
output privately; publish `--output` atomically without replacement, or copy the
validated spool to stdout. Input failures emit no result bytes. A stdout I/O
failure can leave transport-level partial bytes and returns failure; atomic
stdout delivery is not promised. Disk exhaustion or rendering failures remove
owned temporary files and leave a requested output destination absent. Always
clean private indexes and snapshots on normal exceptions and interruption.

Exit 0 means successful inspection, including empty results, unavailable optional
evidence and explicitly ambiguous matches. Exit 2 means invalid options,
unsupported input, malformed recording or evidence contradictions. Exit 1 means
operational failure such as filesystem, temporary storage or output I/O failure.
Diagnostics go to stderr and name the artifact and record when available.

## Qualification and documentation

Use existing recording fixtures and inspect existing tests before implementation.
Add focused semantic tests for:

1. Event-only ticks, explicit period, mixed physical times, exact requested/native
   time distinction, precision-sensitive rational sorting and inclusive bounds.
2. Initial null state, unchanged writes, same-time active/NBA and multiple deltas,
   stable capture-order ties, and multiple synchronization iterations.
3. Correct global assignment indexing with unselected intervening commits,
   bridge baseline/sample assignments, target validation and absent legacy fields.
4. A2D/D2A/sampled-real bridge matching, unique and ambiguous candidates, transfer
   sequence distinct from sync row index, and contradictory evidence rejection.
5. Saved aliases, ambiguous/unknown selection, duplicate selection, empty ranges,
   default truncation, full output, and equivalent text/JSON semantics.
6. Missing optional evidence and missing mandatory recordings, unsupported
   versions, duplicate keys, symlinks, oversized/truncated rows, digest mismatch,
   invalid references, and corruption beyond the display limit or query range.
7. Concurrent input change, atomic no-replace output, cleanup after injected
   storage/render failures, and unchanged saved run contents.
8. Large recordings, large same-time groups, and large candidate sets with bounded
   memory; incremental output with no full-result materialization.
9. Byte-reproducible output for identical saved bytes/options, installed CLI
   operation without original source paths, and no native tool/library startup.

Run focused inspection/recording/probe-command tests, then the required pinned
regression gate and installed Docker/Podman profile checks when practical.
Preserve ADR-028 exclusions and unchanged numerical policies. Existing qualified
recordings may supply physical evidence; this passive feature requires no new
solver acquisition mechanism. Do not regenerate golden data to satisfy tests.

Update `docs/PROBES.md`, CLI examples in `README.md`, architecture and roadmap
status when implemented. Add `docs/acceptance/m63-offline-inspection.md` with
executed evidence, skipped gates and limitations. Do not claim qualification
until those checks have actually run.

## Review and implementation handoff

This document is the architectural design artifact, not implementation approval.
After owner approval of the written specification, use `superpowers:writing-plans`
to prepare the implementation plan. Present that plan for review and execution
method selection before implementation. No product code, runtime behavior or
recording format is changed by this design commit.
