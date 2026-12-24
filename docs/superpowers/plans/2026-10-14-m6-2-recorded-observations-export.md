# M6.2 Recorded Observations and CSV/FST Export Implementation Plan

Status: All ten tasks implemented; final verification is recorded in
[the acceptance report](../../acceptance/m62-recording-export.md). Native inline
execution and one independent whole-branch review were completed. Execution
rulings and supported-subset limitations are disclosed in that report.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record selected supported project observations with bounded storage and honest timing, then export deterministic CSV and directly generated FST.

**Architecture:** Revalidate M6.1 plans against captured inputs and combine them with a separate recording policy. Neutral runtime hooks and adapter-owned analog capture feed compressed authoritative records inside existing project supervision. Offline exporters read those records; a process-isolated libfst helper writes binary-event FST without an intermediate VCD.

**Tech Stack:** Python >=3.11, frozen dataclasses, Fraction, gzip, JSON/CSV, PyYAML, pytest, a C libfst helper, pinned headless Docker/Podman toolchain.

**Spec:** `docs/superpowers/specs/2026-10-14-m6-2-recorded-observations-export-design.md`

## Global Constraints

- "Support the existing event-only and mixed project execution paths."
- "Keep RecordingPolicy separate from the M6.1 selection configuration and saved plan schema."
- "Provide a frozen Python model and equivalent strict YAML/JSON schema version 1.0."
- "Requested times use finite nonnegative decimal strings interpreted as exact rational seconds, never JSON floating-point numbers."
- "Record every committed write, including equal-value reassignment, at the commit boundary."
- "At each requested time, use the existing synchronization flow and obtain the observation after that time's event/bridge settling completes."
- "Use each physical time's final committed value for the waveform."
- "Never add fake time increments to represent delta cycles."
- "Choose a supported decimal FST timescale that represents every selected event time exactly with an unsigned 64-bit timestamp."
- "CSV and capture do not require an installed FST writer."
- "ADR-028 continues to exclude CDR from CI qualification; use appropriate non-CDR physical fixtures."
- All project documents, comments, configuration, and commit messages are English; do not alter golden data or tolerances.

## Review Focus

- A metadata-controlled artifact path must not escape the saved run or follow a symlink; Task 2 rejects unsafe references.
- FST failure after a late nonbinary value or overflow must leave no published output; Tasks 7 and 8 preflight and clean up.
- A user file changed after job capture must not change worker selection or policy; Task 5 uses captured bytes exclusively.
- Coincident requested sampling and a D2A/NBA change must show the settled state while retaining all event commits; Tasks 3, 4, and 9 test the tie.
- Adding a recorded voltage must not remove vectors required for bridge/cross behavior or grow native history with run length; Tasks 4 and 9 test vector selection and storage.

## File map and shared decisions

Create focused modules under `src/amsforge/probes/recording/`:
`model.py` (immutable records), `policy.py` (strict input and lazy times),
`codec.py` (schema), `sink.py` (gzip staging), `reader.py` (stream integrity),
`prepare.py` (plan/capture binding), `recorder.py` (runtime conversion),
`csv_export.py`, `fst_export.py`, `export.py` (atomic orchestration),
`commands.py` (export CLI), and `__init__.py` (public API).

Create neutral hooks in `src/amsforge/runtime/observation.py` and native capture
binding in `src/amsforge/backends/ngspice/probe_recording.py`. Keep native names
out of public plan/recording models. Modify existing runtime/session/coordinator
and adapter classes only at the relevant commit/observation boundaries.

New run artifacts: `probe-recording.json`, `probe-observations.ndjson.gz`.
`manifest.json` gains an optional `probe_recording` block identifying them and
their digests. No existing trace schema changes. Export directories contain
`observations.csv` or `waveforms.fst`, plus `export.json`.

Policy JSON fields: `schema_version`, `accepted_analog_samples` (required bool),
and optional `requested_times` (array of exact decimal strings) or
`requested_grid` (`start`, `step`, `stop` exact decimal strings), mutually
exclusive. An event/bridge-only policy uses false and neither request field.
Reject analog sampling policy without a selected supported voltage.

Frozen shared types in `model.py`:
- `RequestedGrid(start: Fraction, step: Fraction, stop: Fraction)`.
- `RecordingPolicy(accepted_analog_samples: bool, requested_times: tuple[Fraction, ...] = (), requested_grid: RequestedGrid | None = None, schema_version: str = '1.0')`.
- `RecordedSignal(signal_id: str, operation: str, kind: str, value_type: str, canonical_path: tuple[str, ...], aliases: tuple[tuple[str, ...], ...], source_locations: tuple[SourceSpan, ...])`.
- `Observation(sequence: int, signal_id: str, operation: str, acquisition: str, value_type: str, initialized: bool, value: int | float | None, tick: int | None = None, physical_time: Fraction | None = None, native_time_hex: str | None = None, requested_time: Fraction | None = None, delta: int | None = None, phase: str | None = None, source_sequence: int | None = None, references: tuple[tuple[str, str | int], ...] = ())`.
- `RecordingMetadata`: schema/status, signals, plan, policy, provenance, timing,
  relative stream path, digest, total/per-stream counts, and capture evidence;
  immutable tuples for public collections, explicit codec field validation.
- `PreparedRecording(plan: ValidatedProbePlan, policy: RecordingPolicy, signals: tuple[RecordedSignal, ...], event_bindings: tuple, bridge_bindings: tuple, analog_bindings: tuple, fingerprint: str)`; bindings are immutable adapter-private records.

Use acquisition values `initial`, `event_commit`, `bridge_transfer`,
`accepted_analog`, and `requested_analog`. Rational JSON is numerator/denominator;
native float timestamps are hexadecimal strings. Codec validation distinguishes
int from bool and validates finite float values. Record sequence is capture order;
do not globally sort analog and DES records to invent causal ordering.

Run commands with the documented existing environment; examples below use
`PYTHONPATH=src:. python -m pytest`. Product dependency installation and worktree
creation occur only after plan approval and execution-method selection.

## Task 1: Strict recording policy and capture preparation

**Files:** Create `recording/{model,policy,prepare,__init__}.py`; create
`tests/probes/test_recording_policy.py` and `test_recording_prepare.py`.

**Interfaces:** `parse_recording_policy(content: bytes, *, format: str, source_path: str) -> RecordingPolicy`;
`iter_requested_times(policy: RecordingPolicy, *, horizon: Fraction) -> Iterator[Fraction]`;
`prepare_recording(context: ProbeContext, plan: ValidatedProbePlan, policy: RecordingPolicy, *, environment: ProbeEnvironment, horizon: Fraction | None) -> PreparedRecording`.
Use existing `check_probe_plan` and `standard_operations`; structured failures
use `RecordingError(code: str, message: str, *, span: SourceSpan | None = None)`.

- [x] Write `test_decimal_grid_is_exact_and_lazy`: grid 0/0.1/0.3 yields
  `(Fraction(0), Fraction(1,10), Fraction(1,5), Fraction(3,10))`; a huge grid
  consumes constant iterator storage. Non-aligned stop is an inclusive upper
  bound, not an extra sample. Explicit lists must be strictly increasing.

  ```python
  policy = RecordingPolicy(False, requested_grid=RequestedGrid(Fraction(0), Fraction(1, 10), Fraction(3, 10)))
  assert tuple(iter_requested_times(policy, horizon=Fraction(1))) == (Fraction(0), Fraction(1, 10), Fraction(1, 5), Fraction(3, 10))
  ```
- [x] Write strict-schema tests for duplicate keys, unsafe/cyclic YAML, nesting,
  booleans as numbers, invalid UTF-8, unknown fields/versions, negative/zero step,
  float-valued times, both request forms, and requests beyond the horizon.
- [x] Write `test_static_plan_does_not_imply_capture_support`: reject custom
  registered operations with no capture adapter, pending/tampered plans, stale
  material bindings, and sampling without voltage. Equivalent revalidation yields
  the actual current plan; there is no implicit acceptance of a pending diff.
- [x] Run `PYTHONPATH=src:. python -m pytest -q tests/probes/test_recording_policy.py tests/probes/test_recording_prepare.py`; expect missing API/assertion failures.
- [x] Implement models, parser, horizon/grid validation, and preparation. Reuse
  strict parsing utilities where suitable without relaxing M6.1 schemas. Bind
  event slots and bridge roles from validated IR; defer native access to Task 4.
- [x] Rerun focused tests plus `tests/probes`; expect passing. Commit
  `feat: validate recording policies and runtime capture bindings`.

## Task 2: Deterministic compressed recording and strict streaming reader

**Files:** Create `recording/{codec,sink,reader}.py`,
`tests/probes/test_recording_codec.py`, `test_recording_sink.py`,
`test_recording_reader.py`.

**Interfaces:** `RecordingSink(directory: Path, *, max_buffer_bytes: int = 1048576)`
has `append(observation: Observation) -> None`, `finish() -> Path`, `abort() -> None`;
`render_recording_metadata(metadata: RecordingMetadata) -> bytes`;
`read_recording_metadata(content: bytes) -> RecordingMetadata`;
`RecordingReader(run: Path)` has `metadata` and `iter_observations() -> Iterator[Observation]`.
Full iteration validates digest, gzip trailer, counts, identities, and ordering.

- [x] Write `test_gzip_is_reproducible_and_byte_bounded`: repeated records produce
  identical compressed bytes with mtime=0 and no filename; flush before buffered
  bytes exceed 1 MiB; reject an encoded record larger than 1 MiB. Capture
  does not retain prior observations. Finish closes before final digesting.
- [x] Write round-trip tests for uninitialized null, int/real distinction,
  exact rational times, signed zero values, native float hex, absent phase, and
  same-time records with distinct delta. Nonfinite values and contradictions fail.
- [x] Write `test_reader_rejects_path_escape_symlink_and_truncation`: refuse
  absolute/parent-traversal artifact paths, symlinks, duplicate fields, invalid
  versions, broken IDs, edited counts/digests, trailing malformed rows, and
  truncated gzip. No full-file `read_bytes` on observation data.
- [x] Run the three focused files; expect failures. Implement canonical codec,
  private staging, stream hashing, count validation, bounded line decoding, and
  deterministic gzip. Enforce a documented record-size limit of 1 MiB in reader
  and writer; oversized records fail explicitly rather than allocating unbounded
  input. Use selected-set metadata only, not an observation-sized index.
- [x] Rerun tests plus `tests/runtime/test_trace_sink.py`; expect passing. Commit
  `feat: stream deterministic compressed probe recordings`.

## Task 3: Neutral event and bridge observation hooks

**Files:** Create `runtime/observation.py`, `recording/recorder.py`;
modify `runtime/event_session.py`, `runtime/cosim.py`;
create `tests/runtime/test_event_observations.py`,
`tests/runtime/test_bridge_observations.py`, `tests/probes/test_recorder.py`.

**Interfaces:** Neutral frozen `EventCommit` carries target, value, native time,
delta, phase when available, commit sequence, process/statement/bridge references;
`BridgeTransfer` carries bridge ID, direction, value, time, iteration, transfer
sequence. Optional session `on_commit: Callable[[EventCommit], None] | None`
and coordinator `on_bridge_transfer: Callable[[BridgeTransfer], None] | None`.
`ProbeRecorder(prepared: PreparedRecording, sink: RecordingSink)` exposes
`record_initial(state: Mapping[str, int | float | None], *, time: int | Fraction) -> None`,
`on_commit(commit: EventCommit) -> None`, `on_bridge_transfer(transfer: BridgeTransfer) -> None`,
and `on_analog(observation: AnalogObservation) -> None` (Task 4).

- [x] Write `test_observer_preserves_commit_order_and_existing_traces` using
  uninitialized state, blocking writes, equal-value writes, NBA, delayed NBA,
  `#0`, edges, external initialization and sampled-real commits. Assert byte-equal
  old traces/state with and without observers, and phase comes from ScheduledEvent
  rather than being guessed from old assignment dictionaries.
- [x] Write `test_bridge_observer_reports_only_actual_transfer_boundaries`:
  A2D initialization/transfer including equal-value notifications follows its
  actual boundary; D2A is emitted after successful adapter apply, not merely
  from computed candidates. Preserve sampled-real semantics and iteration.
- [x] Write recorder tests for deterministic initial selected-slot ordering,
  null uninitialized values, alias deduplication, and no new triggers. An observer
  failure aborts the owning run rather than reporting successful partial capture.
- [x] Run the three new files; expect failures. Implement observer emission at
  every actual commit path, preserving old trace bytes. Keep neutral hook types
  independent of probes/ngspice and do not add phase to existing trace schemas.
- [x] Rerun new files plus `tests/runtime tests/probes -k 'not cdr'`; expect passing.
  Commit `feat: observe event commits and bridge transfers without changing semantics`.

## Task 4: Qualified analog capture and lazy post-settle sampling

**Files:** Create `backends/ngspice/probe_recording.py`; modify
`backends/ngspice/{cosim_adapter,shared}.py`, `runtime/cosim.py`,
`recording/{prepare,recorder}.py`; create
`tests/backend/test_ngspice_probe_recording.py`,
`tests/runtime/test_requested_observations.py`.

**Interfaces:** Adapter-private binding resolution
`resolve_recording_voltages(context: ProbeContext, prepared: PreparedRecording, *, deck_bytes: bytes) -> tuple`;
neutral `AnalogObservation` carries binding key, finite voltage, native timestamp,
acquisition, optional requested Fraction and accepted/endpoint evidence.
Adapter accepts optional `on_probe_observation: Callable[[AnalogObservation], None]`.
Coordinator adds lazy `requested_observation_times: Iterable[Fraction] | None`
while preserving existing `observation_times` tuple callers. Reject simultaneous
use; retain only the next requested time and reject invalid progression.

- [x] Write `test_requested_sample_follows_nba_and_d2a_settling`, including zero,
  horizon, coincident crossing, and requested-only no-event intervals. Assert all
  deltas drain before capture, with separate requested/native timestamps.
- [x] Write `test_accepted_capture_excludes_trials_and_preserves_required_vectors`:
  fake callback/replay/refinement scenarios emit only qualified observations;
  vector selections union recording nodes with bridge/cross needs. Reject missing
  callback vectors and unqualified capture paths before successful publication.
- [x] Run new tests; expect failures. Inspect `_on_data`, resume/refinement,
  native storage callbacks and existing physical evidence. Add explicit acceptance
  evidence at the proven boundary; do not equate every `_on_data` callback with an
  accepted sample. Preserve bounded history and existing observation sink output.
- [x] Implement iterator advancement at post-settle `_capture_observation`.
  Merge explicit CDR observation times lazily only when both facilities are enabled;
  invoke each callback at its own requested times, once after settling. Do not add
  CDR qualification to CI. Request-endpoint evidence uses existing numeric policy.
- [x] Rerun new files plus `tests/backend/test_ngspice_cosim_adapter.py tests/runtime/test_cosim.py tests/runtime/test_sampled_voltage.py tests/backend/test_ngspice_source_cross.py`; expect passing.
  Commit `feat: capture qualified analog samples and lazy requested observations`.

## Task 5: Project CLI and captured supervised-worker integration

**Files:** Modify `cli.py`, `project_commands.py`,
`project_job_{protocol,worker,publish}.py`, `probes/commands.py`;
create `tests/integration/test_project_probe_recording.py`; extend
`tests/backend/test_project_job_{protocol,worker,publish}.py` and
`tests/probes/test_public_api.py`.

**Interfaces:** Simulation adds `--probe-plan FILE --recording-policy FILE`,
requiring both, project mode only. Extend project API with optional
`probe_plan_bytes: bytes | None`, `recording_policy_bytes: bytes | None`, and
their diagnostic paths. Expose preparation/reader/recorder types publicly.
Job bundle writer emits schema 1.1 for recording inputs; reader supports strict
legacy 1.0 and new 1.1, with optional roles `probe-plan` and `recording-policy`
required together. Extend terminal input-hash validation accordingly.

- [x] Write event-only CLI tests proving recorded initialization/commits, plan
  integrity checks, paired-option errors, no native tooling requirement, and
  identical legacy artifacts when options are absent. Single-source mode rejects
  recording options rather than silently ignoring them.
- [x] Write `test_worker_uses_captured_probe_inputs_after_source_files_change`:
  edit/delete user plan/policy after capture; worker uses bundled bytes. Reject
  tampered bundle/hash/role pairs; old descriptor without recording still works.
- [x] Write parent validation tests requiring recording metadata, stream hashes,
  completed status and captured plan/policy provenance when requested. Reject
  forged/missing records, symlinks, observer/compression failure, and late worker
  completion; pre-existing/concurrent outputs survive unchanged.
- [x] Run focused new/modified tests; expect failures. Wire preparation before
  session/native execution, initial capture before time-zero work, sink lifecycle,
  metadata finish, optional manifest block, worker capture and parent validation.
  Hash large recording files incrementally within existing deadline accounting.
- [x] Rerun focused files plus `tests/integration/test_project_cli.py tests/integration/test_project_supervised_route.py tests/backend/test_project_job_supervisor.py -k 'not cdr'`;
  expect passing. Commit `feat: record probes through supervised project simulation`.

## Task 6: CSV export and atomic export orchestration

**Files:** Create `recording/{csv_export,export,commands}.py`; modify
`probes/commands.py`; create `tests/probes/test_csv_export.py`,
`test_recording_export.py`, `test_export_commands.py`.

**Interfaces:** `write_csv(reader: RecordingReader, stream: TextIO, *, signal_ids: tuple[str, ...] | None = None) -> int`;
`export_recording(run: Path, output: Path, *, format: str, signal_ids: tuple[str, ...] | None = None, tick_period: Fraction | None = None, writer_path: Path | None = None) -> Path`.
CLI: `probe export --run DIR --format csv|fst --output-dir DIR`
with repeatable `--signal ID` and optional `--tick-period SECONDS`.
Use `--format` as artifact format on export only; keep other probe commands intact.

- [x] Write `test_csv_preserves_every_record_and_round_trip_value` for real/int,
  null initialization, quoted paths, exact/native/requested time fields, same-time
  repeated writes and unavailable cells. Define ordered headers from Observation
  plus canonical path; UTF-8 with LF and csv.writer quoting, round-trip repr reals.
- [x] Write atomic-export tests for corrupted late rows, absent recording in a
  legacy run, unknown/duplicate selections (duplicates deduplicate), output symlink,
  concurrent winner, and I/O failure. Input run and existing output remain unchanged.
- [x] Run new files; expect failures. Implement streamed filtering/CSV, export.json
  provenance/digests, private sibling staging and no-replace directory publication.
  Validate every input row even when filtered out. FST routing is completed in
  Tasks 7/8; do not publish placeholder FST files.
- [x] Rerun tests plus `tests/probes/test_commands.py`; expect passing. Commit
  `feat: export authoritative probe recordings to deterministic CSV`.

## Task 7: Pinned libfst helper and headless reader tooling

**Files:** Create `native/fst/{writer.c,reader.c,README.md}`,
`docker/toolchain/build-libfst.sh`; modify `docker/toolchain.lock.json`,
`docker/toolchain/Dockerfile`, `docker/toolchain.py`, `docker/tool-manifest.yml`,
`docker/README.md`, `docker/prepare-context.sh`, `docker/context-digest.py`;
create `tests/container/test_fst_toolchain.py`.

**Interfaces:** Native writer `amsforge-fst-writer OUTPUT` consumes strict NDJSON
commands on stdin: header(timescale exponent, fixed date/version, compression),
scope/upscope, var(handle, name, aliases), time(uint64), value(handle, 0|1|x),
close. Direct libfst calls write OUTPUT; nonzero status/stderr signals failure.
Reader `amsforge-fst-read FILE` emits decoded hierarchy/times/values JSON using
libfst reader API independently of writer command parsing. No Python dependency
on a native module. Toolchain records executable/library/input hashes and notices.

- [x] Write lock/build tests requiring immutable libfst commit/archive SHA-256,
  license notices, helper inputs in toolchain digest, and actual executable/library
  hashes in the installed record. Mock changes to any input invalidate identity.
- [x] Run unit contract tests; expect failures. During this task, retrieve the
  official `gtkwave/libfst` source, select one immutable revision with successful
  writer/reader smoke tests, hash its archive, and store those exact values in the
  lock before finalizing build code. Never use a floating branch in Docker ADD.
- [x] Implement C helper protocol, allocation/input/range checks, fixed headers,
  single-thread writing and fixed LZ4 compression. Contain native fatal errors in
  the helper process. Build against pinned libfst with existing snapshot packages;
  preserve all bundled compression-library notices. Install under
  `/opt/amsforge/tools/fst/bin`; record identity through existing environment tooling.
  Copy helper sources into the prepared native build context and hash them as
  build inputs; source edits must invalidate cached toolchain identity.
- [x] Build the documented toolchain/profile images; execute binary/unknown/time-zero
  smoke fixtures and independent readback in both Docker and Podman. Deliberate
  malformed input and unwritable output must fail without a successful artifact.
- [x] Run container contract tests and native smoke/readback; expect passing.
  Commit `build: pin libfst and headless FST writer and reader tools`.

## Task 8: Exact binary-event FST export

**Files:** Create `recording/fst_export.py`; modify `recording/export.py`;
create `tests/probes/test_fst_export.py`, `tests/integration/test_container_fst_export.py`.

**Interfaces:** `FstLayout` carries timescale exponent, deterministic scope/handle
table, selected event signals and projection policy.
`prepare_fst(reader: RecordingReader, *, signal_ids: tuple[str, ...] | None, tick_period: Fraction | None) -> FstLayout`;
`write_fst(reader: RecordingReader, output: Path, layout: FstLayout, *, writer_path: Path) -> None`.
Default selection is all recorded `event_value` signals; an explicit selection
of non-event/nonbinary signals fails. Resolve writer through the toolchain record
or explicit Python writer_path, validate actual identity, record it in export.json.

- [x] Write tests for initial `x`, time-zero final value, aliases, empty initialized
  histories, a late value 2, missing/invalid event-only period, forbidden mixed-period
  override, same-time NBA/delta final projection, unknown selection, and no signals.
- [x] Write exact-time tests: event-only ticks 0/1 with period `0.1` produce exact
  times; a rational time with denominator 3 fails. Overflow at `2**64` fails;
  `2**64-1` remains representable when the selected timescale permits it.
- [x] Run focused unit tests; expect failures. Preflight all selected values and
  times in one streaming pass. Choose the coarsest exact legal libfst decimal
  exponent, checked against the pinned API's supported range, with uint64 bounds.
  Record chosen exponent; never round or synthesize delta-time increments.
- [x] Implement a second verified streaming pass to feed the helper. Buffer only
  one physical-time group with at most one final value per selected signal.
  Detect decreasing selected effective event times; never sort a full run in memory.
  Check stream digest on both passes; changed inputs abort publication. Retain
  aliases as shared handles and write deterministic scope/handle order.
- [x] Add tests for missing/crashing writer, broken pipe, late invalid rows,
  modified input between passes, and output failure. Terminate/wait the owned
  helper on exceptions; no orphan process or published partial directory.
- [x] Run unit tests and pinned Docker/Podman integration, using native reader
  readback and repeated byte comparison. Generate test-only VCD with equivalent
  values to measure actual size ratio; no production VCD path. Commit
  `feat: export exact binary-event waveforms directly to FST`.

## Task 9: Physical equivalence and bounded-storage acceptance

**Files:** Create `tests/integration/test_container_probe_recording.py`,
`tests/backend/test_probe_recording_physical.py`,
`tests/probes/test_recording_memory.py`; reuse existing non-CDR RC, sampled-real,
model-output, discontinuity and source-cross fixtures without editing references.

**Interfaces:** Acceptance evidence reports matched fixture input/tool identities,
recording policy, solver options, baseline/probed differences, tolerance policy,
event-equivalence hashes, peak buffer/native history and export sizes.

- [x] Write baseline/probed tests for accepted-only recording and requested-time
  recording. Assert equal events.ndjson, assignments.ndjson and final event state;
  compare analog data under each fixture's existing policy. Include coincident
  time-zero/horizon sampling, D2A changes/NBA, repeated resume, crossing refinement
  and sampled-real transfer. New requested stops may not silently change bridges.
- [x] Write memory tests with 100,000 and 1,000,000 observations and large lazy
  grids: internal buffer/queue maxima stay fixed and event/adapter histories do
  not grow; export groups remain O(selected signals). Inspect tracemalloc and
  native vector length rather than using fragile absolute RSS timing assertions.
- [x] Run focused deterministic tests first; expect missing qualification assertions
  or actual failures. Resolve semantic/capture failures at their owning boundaries,
  never by changing golden data or relaxing tolerances.
- [x] Run physical fixtures inside both pinned Docker/Podman profiles with required
  container flags, inspect skip/failure output, and record exact commands/results.
  A skipped physical test is unqualified; do not mark analog acceptance complete.
- [x] Rerun affected focused tests after fixes. Commit
  `test: qualify probe recording equivalence and bounded storage`.

## Task 10: Public contracts and final regression evidence

**Files:** Modify `README.md`, `docs/{PROBES,ARCHITECTURE,PRD,ROADMAP,CONTAINER_RUNTIME}.md`,
`recording/__init__.py`; create `docs/acceptance/m62-recording-export.md`;
extend `tests/docs/test_milestone_alignment.py`, `tests/probes/test_public_api.py`.

**Interfaces:** Final public exports are RecordingPolicy, RequestedGrid,
RecordingReader, prepare_recording and export_recording as defined above;
documentation consumes the installed CLI rather than defining a separate API.

- [x] Add public API/CLI installed-package tests for capture, metadata reader,
  CSV, and native FST export. Documentation examples must use actual accepted
  option/schema names and explicit event-only tick period. Validate package
  contents contain new Python modules and no generated waveforms/native binaries.
- [x] Run focused docs/public API/package tests; expect failures until contracts
  and exports are finalized. Update M6.2 CSV/VCD wording to CSV/FST, document
  compressed authoritative-record semantics, unsupported cases, initialization,
  final-value projection, exact-time restrictions, native dependency, and legacy
  absence. Mark status only from executed evidence; M6.3 remains planned.
- [x] Run `PYTHONPATH=src:. python -m pytest tests -q --ignore=tests/verification -k 'not cdr'`
  in the documented pinned test environment. Use required container settings from
  `scripts/release/gates.json` for release-grade qualification; do not reintroduce
  CDR CI jobs. Inspect failures and skips, and report unavailable gates explicitly.
- [x] Write acceptance evidence with commands/counts, native writer/source identity,
  reader readback, repeatability, measured FST/VCD ratios, event equality, analog
  differences, memory bounds, limitations and unsupported paths.
- [x] Run `git diff --check`; inspect staged files, package inventory and repository
  status for generated artifacts. Commit `docs: document M6.2 recording and FST qualification`.

## Original self-review and execution handoff (completed)

Coverage: policy/preparation (1), artifacts/integrity (2), initial/commit/bridge
semantics (3), accepted/requested analog timing (4), supervision/CLI (5), CSV and
atomic export (6), dependency/reader packaging (7), exact FST projection (8),
physical equivalence/storage/size evidence (9), compatibility/docs/regression (10).
Review Focus conditions have owning tests. Task interfaces use the shared types;
native hooks do not depend on compiler/probe semantics. No product implementation
or dependency installation occurs before the owner reviews this plan.

Recommend native execution: the ten tasks share capture/schema/worker interfaces
and the current session has no subagent dispatch tool. After plan approval and
method selection, use `using-git-worktrees` for isolation and `executing-plans`
for task-by-task execution. If fresh independent reviewer tooling remains
unavailable, disclose that limitation and perform a whole-branch self-review
without describing it as independent review. Update checkboxes and evidence
throughout execution; every task retains its own red/green and commit gate.
