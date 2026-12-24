# M6.3 Offline Waveform and Event Inspection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Inspect a completed M6.2 run through a reproducible text/JSON CLI timeline with validated assignment and bridge evidence.

**Architecture:** Reuse the authoritative recording reader and snapshot optional saved evidence into private storage. Index and sort with disk-backed SQLite using exact rational comparison; enrich each observation without introducing new signal observations. Fully validate and spool results before atomic file publication or stdout delivery.

**Tech Stack:** Existing Python >=3.11 package, standard-library fractions, sqlite3, tempfile, hashlib and JSON; existing pytest and pinned container profiles. No new product dependencies or native tools.

**Spec:** `docs/superpowers/specs/2026-10-15-m6-3-offline-inspection-design.md` (owner approved on 2026-10-15).

## Global Constraints

- Conversation is Japanese; code, comments, configuration, documentation and commit messages are English.
- Require `probe-recording.json` and `probe-observations.ndjson.gz`; optional saved evidence never authorizes reconstruction of unrecorded signals.
- Preserve M6.1 identities and M6.2 recording/CSV/FST schemas and semantics.
- `--limit N`: positive maximum displayed rows, default 200; `--all` removes the display limit and is mutually exclusive with an explicit limit.
- Supplemental NDJSON rows have a 1 MiB limit and consumed JSON metadata has a 16 MiB limit.
- Sort by the exact timeline coordinate, then original observation sequence.
- No interpolation, carried-forward state, fabricated phases, inferred causal edges, simulator startup, native library loading or reopening original source paths.
- Validate all consumed input even outside filters/limits; publish no successful result from incomplete validation.
- Exit 0: valid inspection, including empty/ambiguous/unavailable evidence; exit 2: invalid/unsupported/malformed/contradictory input; exit 1: operational failures.
- Use atomic no-replace publication; preserve the untracked `docs/ngspice-47-manual.pdf`.
- Use fixed memory budgets; no complete timeline, timestamp group or ambiguous candidate set in Python memory.
- Numerical policies, golden data and ADR-028 exclusions remain unchanged.
- Each implementation task follows test -> observed failure -> minimal implementation -> observed pass -> focused commit. Do not broaden tests after a passing check without a new concern.

## Review Focus

1. A signal name containing a dot or terminal control character must resolve unambiguously or require an ID, and render without terminal injection (Tasks 1 and 6).
2. An optional artifact appearing after initial discovery must not silently change the reported evidence inventory (Task 2).
3. Very large ticks and neighboring native times that map to the same float must retain distinct exact ordering (Tasks 1 and 3).
4. A same-time bridge candidate fanout must stream candidate references rather than create an unlimited row object (Tasks 4 and 6).
5. A concurrent output creator, broken stdout pipe or interruption must preserve existing files and remove private storage (Tasks 2 and 7).

## File map and interface conventions

Create `src/amsforge/probes/inspection/` with `__init__.py`, `model.py`,
`query.py`, `inputs.py`, `store.py`, `alignment.py`, `service.py`, `render.py`,
`publish.py`, and `commands.py`. Keep the initializer internal and minimal.
Modify only `src/amsforge/probes/commands.py` for command registration/dispatch;
the existing top-level CLI already delegates probe commands there.

Tests live in `tests/probes/test_inspection_{query,inputs,store,alignment,service,render,commands,memory}.py`,
with shared `tests/probes/inspection_helpers.py`; integration coverage lives in
`tests/integration/test_project_probe_inspection.py` and
`tests/integration/test_container_probe_inspection.py`. Extend installed-package
coverage in `tests/release/test_package_smoke.py` and
`scripts/release/package_smoke.py` only where needed for the installed workflow.

All types below are internal. `JsonObject` means `dict[str, object]`. Immutable
model fields use tuples, not mutable dictionaries. `ArtifactRef` has `artifact`,
`sha256`, `record_index` (zero based) and `line_number` (one based).
Use stable diagnostic codes `INSPECTION_INPUT`, `INSPECTION_QUERY`,
`INSPECTION_EVIDENCE`, `INSPECTION_INTEGRITY`, `INSPECTION_VERSION`; keep filesystem
and SQLite/storage failures operational rather than disguising them as bad input.

### Task 1: Query, immutable contracts and exact coordinates

**Files:** Create `inspection/__init__.py`, `inspection/model.py`,
`inspection/query.py`, `tests/probes/inspection_helpers.py`, and
`tests/probes/test_inspection_query.py`.

**Interfaces:**
- Produce `InspectionError(ValueError)` with `code`, `artifact: str | None`, and `record_index: int | None`.
- Produce frozen `InspectionQuery(signal_selectors: tuple[str, ...] = (), start_seconds: Fraction | None = None, stop_seconds: Fraction | None = None, start_tick: int | None = None, stop_tick: int | None = None, tick_period: Fraction | None = None, limit: int | None = 200)`.
- Produce frozen `ResolvedQuery(signals: tuple[RecordedSignal, ...], start: Fraction | None, stop: Fraction | None, time_unit: str, tick_period: Fraction | None, limit: int | None)` and `Coordinate(value: Fraction, basis: str)`.
- `time_unit` is `ticks` or `seconds`; coordinate bases are `event_tick`, `event_seconds`, `physical_time`, `requested_time`, and `native_time` in the specification's coordinate order.
- Produce `resolve_query(metadata: RecordingMetadata, query: InspectionQuery) -> ResolvedQuery`, `coordinate(row: Observation, query: ResolvedQuery) -> Coordinate`, and `in_range(value: Fraction, query: ResolvedQuery) -> bool`.
- Produce `ArtifactRef` and `EvidenceMatch(status: str, reference: ArtifactRef | None, checked_fields: tuple[str, ...], unavailable_checks: tuple[str, ...], candidate_key: str | None = None, candidate_count: int = 0)`.
- Helpers reuse `make_recording` from `tests/probes/test_recording_reader.py` for pair-only runs; add controlled metadata/stream rewrite utilities that recompute digests for semantic negative cases. Do not change golden fixtures.

- [x] **Step 1: Write query and coordinate tests.** Include these concrete assertions:

```python
def test_defaults_and_exact_binary_native_coordinate():
    assert InspectionQuery().limit == 200
    row = Observation(0, 'sig_' + 'a'*64, 'voltage', 'accepted_analog',
                      'real', True, 1.0, native_time_hex=(0.1).hex())
    q = ResolvedQuery((), None, None, 'seconds', Fraction(1, 10), 200)
    assert coordinate(row, q).value == Fraction.from_float(0.1)
    assert coordinate(row, q).value != Fraction(1, 10)
```

Also assert requested snapshots use requested time and retain native time;
ticks above `2**64` remain exact; aliases deduplicate into metadata order;
unknown/ambiguous/dotted names fail; controls in exact names do not become glob
syntax; mixed period overrides/tick bounds, missing event period for seconds,
reversed bounds, booleans as ticks, zero limits and mixed bound types fail.
Both range endpoints are included and absent endpoints are unbounded.

- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_query.py -q`. Expect missing inspection modules initially, then assertion failures for unimplemented behavior.
- [x] **Step 3: Implement the declared contracts and functions.** Reuse exact decimal parsing in the recording policy module. Signal selection uses saved IDs and exact saved path spellings, never frontend elaboration. Distinct segmented paths with identical dotted spellings require an ID. Preserve original query selectors for reporting alongside normalized resolved selection.
- [x] **Step 4: Run GREEN:** repeat the Task 1 test command; require all tests passing.
- [x] **Step 5: Commit:** `git add src/amsforge/probes/inspection tests/probes/inspection_helpers.py tests/probes/test_inspection_query.py` then `git commit -m "feat: define exact offline inspection queries"`.

### Task 2: Snapshot saved inputs and verify provenance

**Files:** Create `inspection/inputs.py` and `tests/probes/test_inspection_inputs.py`.

**Interfaces:**
- Consume Task 1 errors and existing `RecordingReader`, `open_regular`, strict JSON/IR codecs.
- Produce `InspectionInputs(run: Path)` as a context manager owning a private directory and immutable artifact inventory; properties `root: Path`, `metadata: RecordingMetadata`, `digests: tuple[tuple[str, str], ...]`, `availability: tuple[tuple[str, str], ...]`.
- Methods `iter_json_rows(name: str) -> Iterator[tuple[ArtifactRef, JsonObject]]`, `read_json(name: str) -> JsonObject`, `recheck() -> None`. Only fixed consumed names are permitted. `root` is the private snapshot root usable by `RecordingReader`.
- Expose `bindings: tuple[tuple[str, str], ...]` for each consumed artifact's `recording_bound` or `unavailable` historical binding, separately from `availability` (`available` or `unavailable`). Computed hashes describe consumed content in either case.

- [x] **Step 1: Write failing snapshot/provenance tests.** With a pair-only fixture assert snapshot reader values equal originals and `assignments.ndjson` availability is `unavailable`. Add a valid recording manifest, then corrupt its recording digest and assert `INSPECTION_INTEGRITY`. Parameterize optional artifacts over duplicate keys, unsupported declared versions, malformed JSON, symlinks, oversized rows and non-regular files; present malformed evidence fails. Assert original file appearance/disappearance/replacement or changed content detected by `recheck()` raises integrity error. Inject snapshot disk failure and `KeyboardInterrupt`; assert private storage cleanup and original bytes unchanged.
- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_inputs.py -q`; require a failure for the missing behavior.
- [x] **Step 3: Implement bounded snapshotting and provenance checks.** Discover the fixed required/optional inventory once; snapshot regular files with no-follow opens and SHA-256. Bind all available saved digests, distinguish unbound `content_checked` evidence, and do not require the embedded execution identity to equal the final augmented manifest. Parse the snapshot only. Recheck file identities, content digests and optional-name presence; absence of mandatory inputs is `INSPECTION_INPUT`, permissions/storage failures remain operational. Preserve existing metadata/row limits.
- [x] **Step 4: Run GREEN:** repeat Task 2 tests plus `tests/probes/test_recording_reader.py`; require all passing.
- [x] **Step 5: Commit:** stage the two Task 2 files and commit `feat: validate private snapshots for offline inspection`.

### Task 3: Disk-backed evidence and exact timeline storage

**Files:** Create `inspection/store.py`, `tests/probes/test_inspection_store.py`, and `tests/probes/test_inspection_memory.py`.

**Interfaces:**
- Consume Task 1 coordinate/error contracts and Task 2 references.
- Produce context-managed `InspectionStore(directory: Path)` with `add_evidence(kind: str, reference: ArtifactRef, row: JsonObject) -> None`, `evidence_at(kind: str, index: int) -> tuple[ArtifactRef, JsonObject] | None`, `bridge_candidates(key: str) -> Iterator[tuple[ArtifactRef, JsonObject]]`, `bridge_candidate_count(key: str) -> int`, `add_observation(row: Observation, coordinate: Coordinate) -> None`, and `iter_observations(query: ResolvedQuery, *, displayed_only: bool = True) -> Iterator[Observation]`.
- `count_matching(query: ResolvedQuery) -> int`; exact bridge key generation belongs to Task 4. `add_evidence` accepts an optional normalized `bridge_key: str | None = None` keyword for sync rows. All iterators keep their cursors scoped; caller owns the store context.
- `coordinate_count(value: Fraction) -> int` counts all observations at the exact coordinate independently of selection or display limits; tie labels must not change when another tied signal is hidden.

- [x] **Step 1: Write failing exact-order and memory tests.** Insert coordinates out of order and assert `Fraction(1, 10) < Fraction.from_float(0.1)`, while neighboring integers above `2**64` remain distinct. Equal coordinates retain observation sequence even when delta/phase would suggest another order. Range filters include endpoints, and `count_matching` ignores display limits. On 10,000 and 100,000 generated observations, all at the same coordinate in one case, require Python traced processing peak below 16 MiB with fixtures built before measurement. Stream candidate lookup and test no list is returned. Record child-process peak RSS separately with a 64 MiB growth ceiling between those dataset sizes to cover SQLite native caches.
- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_store.py tests/probes/test_inspection_memory.py -q`.
- [x] **Step 3: Implement the disk-backed store.** Use SQLite `cache_size=-2048`, `temp_store=FILE`, mmap disabled and bounded batches of at most 256 inserts. Register rational comparison over reduced `n/d` strings for order/filter comparisons; never bind a potentially huge tick to SQLite's signed 64-bit integer column. Store observation sequence and evidence index as canonical decimal text with exact integer comparison where needed. Keep typed JSON payloads and explicit indexes, close cursors/database on every exit, and roll back incomplete writes. Operational SQLite failures propagate for CLI exit 1.
- [x] **Step 4: Run GREEN:** repeat Task 3 commands; require exact order and both memory bounds passing without loosening thresholds merely to hide growth.
- [x] **Step 5: Commit:** stage the three Task 3 files and commit `feat: index inspection evidence with exact bounded timeline sorting`.

### Task 4: Validate and align assignment and bridge evidence

**Files:** Create `inspection/alignment.py` and `tests/probes/test_inspection_alignment.py`.

**Interfaces:**
- Consume Task 2 input iterators, Task 3 store, Task 1 `EvidenceMatch`.
- Produce `index_evidence(inputs: InspectionInputs, store: InspectionStore) -> None`, `bridge_key(row: JsonObject) -> str`, and `AlignmentContext(inputs: InspectionInputs, store: InspectionStore)`.
- `AlignmentContext.assignment(row: Observation) -> EvidenceMatch`, `.bridge(row: Observation) -> EvidenceMatch`, and `.iter_candidates(match: EvidenceMatch) -> Iterator[ArtifactRef]`. A unique reference is resolved through `store.evidence_at`; no matched payload list is stored on the model.
- Expose `.target_checks(row: Observation) -> tuple[tuple[str, ...], tuple[str, ...]]` internally to distinguish checked and unavailable target checks.

- [x] **Step 1: Write failing alignment tests.** Use observation source sequences 0 and 2 with an unselected assignment at index 1; assert the second observation matches index 2. Parameterize altered process, statement, time, type/value, shared delta, nominal time, bridge ID, target and out-of-range source sequence as errors. Baseline/sample records without delta/phase remain valid. Missing assignment file is unavailable; missing sequence is unresolved. Use generated saved IR and origin maps to prove a valid source target and detect a contradictory target; absence reports unavailable target validation.

For each transfer direction assert the exact operation mapping from the spec.
Place unrelated sync records before a candidate; the returned reference uses the
actual sync index, not transfer sequence. Two identical compatible candidates
are ambiguous with count 2 and streamed references. Zero candidates with a
present applicable trace under `passive-transfer-v1` is an evidence error.
Validate all known synchronization operation shapes from the existing
`CosimCoordinator._record` call sites, including source-cross fields; do not
discard non-transfer stages as malformed. Unknown unsupported record contracts
fail explicitly. Missing hook contracts produce unresolved matches rather than
guessing an ordinal relation. Large candidate fanout remains bounded.

- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_alignment.py -q`.
- [x] **Step 3: Implement schema validation and alignment.** Use global assignment ordinal only with `passive-commit-v1`. Compare typed values and all shared evidence. Resolve saved origin-map symbols and IR statement/bridge targets without elaborating or reopening sources. Build canonical bridge keys from ID/direction/time/iteration/typed value; query candidates incrementally. Validate trace schemas across the complete inputs, including unselected records. Match status is one of `matched`, `ambiguous`, `unresolved`, `unavailable`, `not_applicable`; contradictory positive evidence raises rather than returning a success status.
- [x] **Step 4: Run GREEN:** repeat Task 4 command plus Task 2/3 tests; require all passing.
- [x] **Step 5: Commit:** stage the two Task 4 files and commit `feat: align recorded commits and bridge transfers with saved evidence`.

### Task 5: Compose complete inspection before rendering

**Files:** Create `inspection/service.py` and `tests/probes/test_inspection_service.py`; extend `inspection/model.py`.

**Interfaces:**
- Consume Tasks 1-4 contracts.
- Produce frozen `InspectionSummary(schema_version: str, inspector_version: str, query: InspectionQuery, resolved_query: ResolvedQuery, metadata: RecordingMetadata, input_digests: tuple[tuple[str, str], ...], evidence_availability: tuple[tuple[str, str], ...], evidence_bindings: tuple[tuple[str, str], ...], matched_count: int, displayed_count: int, truncated: bool)`.
- Produce frozen `InspectionRow(observation: Observation, coordinate: Coordinate, assignment: EvidenceMatch, bridge: EvidenceMatch, same_coordinate_count: int, order_basis: str)`; `order_basis` is `recorded_capture_order_causality_unspecified` for ties and `exact_coordinate` otherwise.
- `prepare_inspection(run: Path, query: InspectionQuery) -> AbstractContextManager[PreparedInspection]`; returned handle exposes `.summary`, `.iter_rows() -> Iterator[InspectionRow]`, `.iter_candidates(match: EvidenceMatch) -> Iterator[ArtifactRef]`, `.evidence_row(reference: ArtifactRef) -> JsonObject`, `.recheck() -> None`.

- [x] **Step 1: Write failing orchestration tests.** Assert pair-only runs succeed with unavailable evidence; values include null and unchanged writes. Generate 201 matches and assert counts `(201, 200, True)`; unlimited gives `(201, 201, False)`. Corrupt row 201, an unselected signal, and a row outside the range: every case fails before yielding a prepared handle. Attach contradictory evidence outside the selected window and require failure. An empty range returns counts `(0, 0, False)` without carrying in earlier state. Assert source paths can be removed and event/native constructors patched to raise without affecting inspection.
- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_service.py -q`.
- [x] **Step 3: Implement the context-managed pipeline.** Snapshot, resolve query, index all supplemental evidence, exhaust `RecordingReader` into the store, validate alignment for all observations, compute counts, and recheck inputs before exposing the prepared result. The output iterator can recompute bounded alignment from the immutable indexed snapshot. Keep candidates on disk. Mark observation sequence as capture order with causality unspecified for coordinate ties using `coordinate_count`, never group materialization. Initial/analog rows have not-applicable assignment/bridge evidence.
- [x] **Step 4: Run GREEN:** repeat Task 5 tests and `tests/probes/test_recording_export.py`; require passing and unchanged exporter behavior.
- [x] **Step 5: Commit:** stage Task 5 files and commit `feat: prepare fully validated offline inspection results`.

### Task 6: Deterministic streaming text and JSON rendering

**Files:** Create `inspection/render.py` and `tests/probes/test_inspection_render.py`; extend `tests/probes/test_inspection_memory.py`.

**Interfaces:**
- Consume `PreparedInspection`, summary and row contracts.
- Produce `write_inspection(prepared: PreparedInspection, stream: TextIO, *, format: str) -> None`. Internal writers stream a single JSON document or equivalent text; neither returns a full string.

- [x] **Step 1: Write failing output-contract tests.** JSON asserts schema `1.0`, status `completed`, counts, original observation fields, exact rational coordinate and basis, original policy/provenance, artifact digests, unique evidence payload/reference, ambiguous candidate count/references and unavailable-check labels. Ensure both observation and source sequences remain separate from record index. Render twice and assert identical bytes. Text asserts null is explicitly uninitialized, active/NBA/delta information appears, both acquisition kinds and coordinate basis are named, and truncation/evidence/tie explanations appear. Control characters are escaped with no literal terminal escape byte in output. All-results rendering to a counting/discarding stream stays below the Task 3 Python memory ceiling, including a large ambiguous candidate list serialized incrementally.
- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_render.py tests/probes/test_inspection_memory.py -q`.
- [x] **Step 3: Implement incremental renderers.** Encode small scalar/model fragments with existing canonical JSON conventions, writing delimiters and arrays incrementally. Always retain native actual and requested times separately. Stream ambiguous candidate references directly from the prepared handle. Use deterministic text escaping and exact rational formatting; omit optional approximate decimals to avoid another precision policy. No temporary paths, new timestamps, environment discovery or materialized result arrays.
- [x] **Step 4: Run GREEN:** repeat Task 6 command and require complete valid JSON and passing memory checks.
- [x] **Step 5: Commit:** stage Task 6 files and commit `feat: render reproducible inspection timelines as text and JSON`.

### Task 7: CLI integration and safe publication

**Files:** Create `inspection/commands.py`, `inspection/publish.py`,
`tests/probes/test_inspection_commands.py`; modify `src/amsforge/probes/commands.py`.

**Interfaces:**
- Produce `register_inspect_command(subcommands) -> None`, `run_inspect_command(args) -> int` and `publish_inspection(run: Path, query: InspectionQuery, *, format: str, output: Path | None, stdout: TextIO) -> None`.
- Consume `prepare_inspection` and `write_inspection`; route exceptions using the spec's exit contract.

- [x] **Step 1: Write failing CLI and publication tests.** Assert defaults text/200; `--all`, `--limit`, repeated signals, inclusive bounds and period options map to the declared query. Reject `--all --limit 1`, nonpositive period/limit, invalid formats/bounds and mixed seconds/ticks with exit 2. Missing mandatory inputs and evidence contradictions produce exit 2 and empty stdout. Operational permission/disk/SQLite/output errors return 1. Existing file, dangling symlink and concurrent destination creation preserve the destination. Inject final input changes, rendering failure, disk exhaustion, `KeyboardInterrupt` and broken stdout; private files are cleaned, no file output appears for unsuccessful inspection, and the stdout transport exception returns failure. Successful JSON stdout contains only the document; diagnostics are stderr-only.
- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_commands.py -q`.
- [x] **Step 3: Implement CLI and spooled publication.** Register/dispatch before the existing project-loading probe branches, so inspect needs no project. Track whether `--limit` was explicitly supplied to enforce its exclusion with `--all`. Spool to a private file while the prepared context is alive, recheck after rendering, then copy to stdout or publish via same-filesystem temporary file plus atomic hard-link/no-replace technique already used by `publish_probe_artifact`. Do not call that helper with a full result string. Fsync file output before publication; cleanup on interruption without swallowing cancellation. Return 1 for broken pipes without claiming atomic stdout delivery.
- [x] **Step 4: Run GREEN:** `PYTHONPATH=src:. python -m pytest tests/probes/test_inspection_commands.py tests/probes/test_commands.py tests/probes/test_export_commands.py -q`.
- [x] **Step 5: Commit:** stage Task 7 files and commit `feat: expose headless probe inspection with atomic output`.

### Task 8: Installed workflow, regression evidence and documentation

**Files:** Create `tests/integration/test_project_probe_inspection.py`,
`tests/integration/test_container_probe_inspection.py`, and
`docs/acceptance/m63-offline-inspection.md`. Modify
`tests/release/test_package_smoke.py`, `scripts/release/package_smoke.py`,
`docs/PROBES.md`, `README.md`, `docs/ARCHITECTURE.md`, and `docs/ROADMAP.md`.
Update specification/plan completion status only after the corresponding work.

**Interfaces:** Consume the installed `amsforge probe inspect` command. Reuse
`inputs` in `tests/integration/test_project_probe_recording.py` and existing
Docker/Podman launcher/build helpers; do not invent a second container runner.

- [x] **Step 1: Write failing end-to-end and packaging checks.** Generate the existing event project recording, inspect it, and assert values `[None, 0, 0, 1, 0]`, four matched assignment rows, correct source target checks and unchanged saved artifact hashes. Include a real generated mixed fixture using the existing deterministic test adapter for bridge enrichment and requested/native-time distinctions; retain a pinned physical-container smoke only where existing fixtures supply it. Install from a wheel rebuilt from the sdist, run outside the source checkout after deleting original project inputs, and assert text/JSON reproducibility with no native execution. Verify all inspection modules enter wheel/sdist and no temporary SQLite/spool/waveform files enter distributions. Run the installed event inspection workflow in both pinned launchers; JSON outputs from equivalent saved bytes must match.
- [x] **Step 2: Run RED:** `PYTHONPATH=src:. python -m pytest tests/integration/test_project_probe_inspection.py tests/release/test_package_smoke.py -k 'inspection' -q`; expect missing installed workflow assertions to fail before integration is complete.
- [x] **Step 3: Complete workflow glue and write user documentation.** Add command examples, explicit optional-evidence/legacy boundaries, exact-time and capture-order explanations, default limits, output schema/exit codes, bounded-storage requirements and limitations. Update architecture and roadmap for implemented versus qualified status. Keep containers on their existing locked dependency inputs.
- [x] **Step 4: Run focused GREEN:** `PYTHONPATH=src:. python -m pytest tests/probes tests/integration/test_project_probe_recording.py tests/integration/test_project_probe_inspection.py tests/release/test_packages.py tests/release/test_package_smoke.py tests/docs/test_milestone_alignment.py -k 'not cdr' -q`.
- [x] **Step 5: Commit the working implementation and documentation** with `test: qualify installed offline probe inspection workflows`. Start pinned broad/profile qualification from this clean committed revision; preserve the pre-existing untracked PDF.
- [x] **Step 6: Run required pinned gates once after focused checks pass.** Use the pinned Python/dependencies and FST helper environment documented by M6.2; record actual interpreter/image identities. Run these commands, capturing logs and JUnit evidence outside tracked source:

```sh
AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 \
AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1 \
PYTHONPATH=src:. python -m pytest tests -q -r s \
  --ignore=tests/verification -k 'not cdr'
AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_PROFILE_PHYSICAL=0 PYTHONPATH=src:. \
  python -m pytest tests/container/test_container_smoke.py \
  tests/integration/test_container_simulate.py -k 'not cdr' -q
AMSFORGE_REQUIRE_CONTAINER=1 PYTHONPATH=src:. python -m pytest \
  tests/integration/test_container_probe_inspection.py -q
```

Require zero failures/errors and no skips in required M6.3 launcher checks;
record justified existing optional skips and ADR-028 deselections exactly.
Do not mark unexecuted or unavailable gates passed. A failure triggers diagnosis
and the smallest targeted fix/check before rerunning affected gates.

- [x] **Step 7: Record acceptance and review the complete branch.** Acceptance records the tested revision, commands, counts, limits, memory evidence, deterministic output checks, installed/launcher evidence and limitations. Perform one independent whole-branch review for native execution if a reviewer tool is available; fix material findings with focused RED/GREEN tests. If independent review is unavailable, report that limitation explicitly. Update qualification status and run `git diff --check`; commit final acceptance documentation. Do not merge or push M6.3 without authorization applicable to this milestone.

## Self-review coverage and execution handoff

Query/selection and all time modes map to Task 1; immutable snapshots and digest
bindings to Task 2; exact disk-backed sorting to Task 3; assignment/bridge
semantics to Task 4; complete validation despite filters to Task 5; output schema
and bounded candidate serialization to Task 6; CLI/atomic publication and exit
codes to Task 7; installed/container/regression and documentation to Task 8.
All five Review Focus classes have owning tests above. No implementation step
requires a new product dependency, native runtime behavior or golden data change.

Execution was approved with native execution on 2026-10-15. The owner selected native execution in
this conversation; retain that preference for this plan unless corrected.
After owner review of this written plan, invoke `superpowers:executing-plans`,
establish an isolated worktree at execution time, and implement tasks in order.
If a fresh independent reviewer is unavailable, native implementation can still
proceed with that review limitation stated explicitly. Plan approval is required
before implementation by the approved architectural workflow.

Execution completed with native implementation and one independent review. The
qualified code revision is `c263464`; final gate counts and limitations are in
`docs/acceptance/m63-offline-inspection.md`. No minor review findings are deferred.
