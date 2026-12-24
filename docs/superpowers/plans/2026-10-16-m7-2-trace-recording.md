# M7.2 Trace and Recording Implementation Plan

Execution status: **Plan executed; optimization acceptance incomplete.** All six tasks were performed on the approved native worktree. Both full measurement targets were missed in Docker and Podman; preserve that shortfall without changing thresholds. See `docs/acceptance/m72-trace-recording.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce event-probes-16 wall time by at least 10% and mixed-probes-16 by at least 5% in each pinned launcher, preserving output and correctness contracts.

**Architecture:** Retain the production CLI, codecs, locked bounded sinks, and staged publisher. Remove repeated recording encoder/field setup, then evaluate bounded trace batching independently. Compare complete control/candidate workloads using a repository-only report helper.

**Tech Stack:** Python >=3.11; pinned qualification Python 3.12.3; standard-library JSON, gzip, dataclasses and threading; pytest; existing Docker/Podman native toolchain. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-10-16-m7-2-trace-recording-design.md` (owner approved 2026-10-16).

## Global Constraints

- Control revision: `10c2ede10f1e71ff17cdc70afad9f019896a0261`.
- Both primary targets and every regression budget must pass for each launcher.
- The all-scenario time budget is `C <= 1.05 * B`; memory is `C <= B + max(0.05 * B, 4 * 1024 * 1024)` when measured in bytes.
- Preserve `scripts/performance/baseline.json`, its 14 scenarios and measurement boundaries; one excluded warmup, five ordinary repetitions, one instrumented and one profiled trial per scenario.
- Preserve gzip level 6, zero mtime, absent filename, and current chunking.
- Retain the trace sink's 1024-record buffer and recording sink's configured byte limit.
- Require identical trace bytes, uncompressed observation bytes, and compressed recording bytes for the same records and pinned dependencies.
- Preserve every validation, structured error code, source location, timing/order rule, numeric policy, lock, cleanup and atomic no-replace publication contract.
- Mixed RC policy remains `1e-6 + 1e-4 * abs(expected)` with 1 us nominal/maximum step and full horizon coverage.
- No DES, native solver/callback, schema, golden-data, tolerance, dependency, Rust or public CLI changes.
- CDR remains optional local coverage under ADR-028; external CP-PLL retains ADR-027.
- Keep failed trials, raw samples, missing observations and historical provenance; no outlier removal or selective replacement of losing scenarios.
- All project documents, comments, configuration and commit messages use English.

## Review Focus

1. An accepted dataclass subclass of Observation retains its extra fields (Task 3).
2. Concurrent independent sinks never reuse each other's mutable encoder or leak rows (Tasks 3 and 4).
3. A valid row larger than the configured buffer still follows the direct-write path, with identical gzip bytes (Task 3).
4. A write/finalization failure never publishes a partial successful run, including when a destination already exists (Tasks 3 and 4).
5. Missing samples, incompatible environments, incorrect metric units or exact threshold boundaries never produce false performance acceptance (Task 1).

## File map and execution setup

- Modify `src/amsforge/probes/recording/codec.py`: fixed exact-type field metadata and a private validated encoder helper.
- Modify `src/amsforge/probes/recording/sink.py`: per-sink encoder ownership under its existing lock.
- Modify `src/amsforge/runtime/trace_sink.py` only if bounded joined writes are worth evaluating.
- Create `tests/probes/recording_reference.py`: test-only pre-change codec/gzip oracle, independent of optimized encoding helpers.
- Extend `tests/probes/test_recording_codec.py`, `test_recording_sink.py`, `test_recording_memory.py`, `tests/runtime/test_trace_sink.py`, and `tests/backend/test_project_job_publish.py`.
- Create `scripts/performance/compare.py` and `tests/performance/test_compare.py`: fixed M7.2 comparison, not a public benchmarking API.
- Update `docs/PERFORMANCE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`; create `docs/acceptance/m72-trace-recording.md`.
- Store control/candidate runs, execution ledger, logs/XML, hashes, diagnostics and reports under ignored `artifacts/performance/m72-<candidate-revision>/`.

Before code, read README, PRD, architecture, accepted spec, PERFORMANCE and the relevant probe/trace contracts; inspect current tests. Report the AGENTS.md pre-coding fields: Goal, Relevant requirement, Files likely affected, Tests to add/update, Risks/ambiguities.

At execution time use using-git-worktrees. Detect whether already isolated; otherwise create a clean `m72-trace-recording` worktree using the existing repository convention. Create a separate clean control worktree at the full revision above. Do not move, delete, stage or commit the unrelated `docs/ngspice-47-manual.pdf` in the main checkout. Build contexts require clean sources, including untracked files; use isolated worktrees to satisfy this.

Read TDD before production changes. Use the existing pinned environment for tests; ordinary host tests may use the project's existing development install. Never use `PYTHONPATH=src` for installed qualification. Read verification-before-completion and requesting-code-review at their applicable stages.

---

### Task 1: Fixed, tested comparison of complete trial evidence

**Files:** Create `scripts/performance/compare.py`; create `tests/performance/test_compare.py`.

**Interfaces:** Consume M7.1 `summary.json` and its retained trial files, `decode_trial`, `parse_config`, `summarize`, and the unchanged baseline configuration. Produce `compare_runs(control: Path, candidate: Path) -> dict` and `main(argv: list[str] | None = None) -> int` in the new module. Each input path is a runner output directory. The CLI is `python -m scripts.performance.compare --control DIR --candidate DIR --output FILE`; output must be new, published atomically. Exit 0 means all criteria pass, 1 means valid evidence misses criteria, 2 means malformed/incomplete/incompatible evidence.

Read `resolved-config.json`, `environment.json`, and `trials/<id>/trial.json`; retain summary status for cross-checking. The exact metric names are `wall_seconds` and `sampled_tree_rss_bytes`. Require the claimed 112-trial summary to match the original records, not just their cached aggregates. Resolve scenario identities against the frozen baseline configuration rather than a hardcoded second scenario list.

- [x] **Step 1: Add failing tests for threshold arithmetic and grouping.** Build synthetic complete 112-trial bundles using existing TrialRecord factories/encoding conventions. `test_primary_targets_and_regression_boundaries` asserts `90/100` and `95/100` pass their respective primary targets, `105/100` passes the time budget, and any positive excess fails. `test_rss_budget_uses_larger_allowance` asserts 4 MiB is allowed at a 40 MiB control and 5 MiB at a 100 MiB control. Include separate launcher inputs and excluded warmup/diagnostic extremes.
- [x] **Step 2: Run `python -m pytest tests/performance/test_compare.py -q`.** Expect failure because the comparison module/interfaces do not exist.
- [x] **Step 3: Implement the fixed comparison.** Read strict JSON with existing loaders and decode original per-trial records. Require successful complete matrices: 14 warmups, 70 ordinary, 14 instrumented, 14 profiled, unique scenario/mode/repetition identities, success/exit 0 and clean recorded source. Recompute distributions from validated records rather than trusting summary medians. Require baseline scenario/configuration equality and consistent provenance within each side. Compare CPU/OS, affinity, limits, dependency versions, thread settings, metric unit/method/scope and recorded native identities; permit explicitly reported revision, source-dependent image/package and environment-ID differences. Do not require identical environment IDs because they include revision/image identity. Preserve captured input hashes and identify path-dependent differences explicitly; no broad path stripping or hash exclusions. Reject unexplained workload/solver differences. Compute medians only from the five ordinary samples, retaining partial RSS coverage disclosures; reject missing required wall/RSS values. Output raw samples, formulas, thresholds, per-scenario results, provenance differences, input hashes and overall decision under repository report schema `1.0`. Reuse existing no-replace publication utilities; do not alter the performance runner's interchange schema.
- [x] **Step 4: Add rejection tests.** `test_invalid_evidence_never_qualifies` covers a missing repetition, duplicate identity, failed diagnostic, forged summary median, missing RSS, boolean/nonfinite metric, incorrect unit, mixed launchers within a bundle and mismatched solver/thread settings. `test_comparison_output_preserves_existing_file` verifies no replacement. A valid missed target must still save a complete failed comparison. Forged cached summaries must be rejected or demonstrably ignored in favor of validated original records.
- [x] **Step 5: Run `python -m pytest tests/performance/test_compare.py tests/performance/test_report.py tests/performance/test_codec.py -q`.** Expect all selected cases pass without speed assertions.
- [x] **Step 6: Commit** `test: add fixed M7.2 workload comparison and acceptance checks` with the helper and tests only.

### Task 2: Capture the unchanged installed control

**Files:** No production changes. Create ignored execution ledger and control evidence under the M7.2 evidence root.

**Interfaces:** Consume the exact control revision and existing `tests.integration.cp_pll_containers.prepare(launcher, tmp_path)`, `Container.command`, baseline runner and `scripts/performance/baseline.json`. Produce two successful 112-trial control bundles, inspected image identities, environment snapshots, exact launch argv, start/end timestamps and SHA-256 manifests.

- [x] **Step 1: In the clean control worktree, run the existing installed smoke gate.** Set `AMSFORGE_REQUIRE_CONTAINER=1`; run `python -m pytest tests/integration/test_container_performance.py -q --junitxml=<control-evidence>/smoke.xml`. Expect four executed passes. Retain its clean installed images and real image inspection results.
- [x] **Step 2: Run the full control sequentially for Docker, then Podman.** Use the existing Container prefix: network disabled, read-only root/source, writable artifact mount, bounded 256 MiB `/tmp`, and launcher-specific user arguments. Set `AMSFORGE_BENCHMARK_LAUNCHER`, actual `AMSFORGE_BENCHMARK_IMAGE_ID`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`. Invoke `/opt/amsforge/venv/bin/python -m scripts.performance.runner --config scripts/performance/baseline.json --output-dir /artifacts/baseline` with entrypoint `env`. Keep all default repetitions and the configured 300 s outer/90 s native budgets. Record exact commands; do not copy the historical script's hardcoded M7.1 worktree path.
- [x] **Step 3: Verify both complete bundles.** Expect exit 0, 112 successful trials each, independent semantic/RC checks and installed package paths under `/opt/amsforge/venv/`. Hash all artifacts; check hash manifests after capture. Compare descriptively with saved M7.1 at `artifacts/performance/m71-8b6b18da8465/`; disclose drift without pooling samples. Missing required native tools or invalid control evidence blocks optimization qualification.

### Task 3: Reuse recording setup while preserving standalone encoding

**Files:** Modify the two recording production modules; create `tests/probes/recording_reference.py`; extend recording codec/sink/memory tests and `tests/backend/test_project_job_publish.py`.

**Interfaces:** Keep `encode_observation(row: Observation) -> bytes`. Add private `_encode_observation(row: Observation, encoder: json.JSONEncoder) -> bytes` and immutable `_OBSERVATION_FIELDS = fields(Observation)` in `codec.py`. Add `RecordingSink._encoder` owned by each sink. The helper always validates; it selects cached fields only when `type(row) is Observation`, otherwise uses `fields(row)`. Standalone encoding owns its encoder per invocation; it shares no mutable state with sinks. Do not change `json_bytes` callers or schema readers unnecessarily.

- [x] **Step 1: Add independent byte-equivalence coverage.** Freeze the pre-change observation encoding algorithm and gzip buffering behavior in the test-only reference module with its control revision noted; do not import optimized encoding internals. Parameterize all five acquisition kinds, initialization/null, omitted fields, integer limits accepted today, finite reals/negative zero, Unicode/newline/quote escaping in references, Fraction timestamps, native hex time, reference ordering and a dataclass subclass with an extra field. Assert `encode_observation(row) == reference_encode(row)` and appropriate round trips for base Observation; subclass extras must retain their current encoding even though the strict reader rejects unknown extra fields.
- [x] **Step 2: Add `test_recording_sink_reuses_encoder_and_exact_type_fields`.** Spy on construction/field discovery after sink setup: many valid base observations require no per-row JSONEncoder construction or `fields(row)` calls; all bytes must equal the independent reference. Run the new test and watch it fail on the existing code. Equivalence tests should already pass before optimization.
- [x] **Step 3: Implement the private helper and sink encoder ownership.** Use canonical JSON settings exactly as before, retain per-record dict construction, field conversions, validation/size limit and sequence-check ordering. Invoke the helper while holding the existing sink lock; preserve every gzip write boundary, counts update and buffer branch. No validation shortcut, value cache or global mutable encoder.
- [x] **Step 4: Add sink boundary/failure cases.** `test_recording_reference_bytes_across_boundaries` uses small buffer limits, exactly fitting rows, repeated flushes, a valid row larger than the buffer but below 1 MiB, and sizes at/over the 1 MiB record limit; compare gzip and decompressed bytes and rejection codes to the reference. `test_independent_recording_sinks_are_isolated` interleaves independently owned sinks across threads and checks each output's sequence/content. Preserve subclass fallback. Test malformed identity, bool sequence, nonfinite value, conflicting timestamps, duplicate references and sequence gap without silently changing errors.
- [x] **Step 5: Add `test_recording_io_failure_is_not_published`.** Inject write/finish failures through the real staged event project path, using existing publisher/CLI fixtures; assert error propagation, owned-file cleanup and preservation of a pre-existing destination. Cover compression close, raw flush and fsync failures in focused sink tests. If an existing unrelated failure-cleanup defect appears, diagnose and report it before widening scope.
- [x] **Step 6: Run `python -m pytest tests/probes tests/runtime/test_trace_sink.py tests/backend/test_project_job_publish.py -k 'not cdr' -q`.** Include the existing 100,000/1,000,000-observation memory cases unchanged; expect all applicable passes. Run `tests/integration/test_project_probe_inspection.py` to exercise standalone offline encoding. Retain logs and actual skips.
- [x] **Step 7: Commit** `perf: reuse recording encoder setup without changing captured bytes`.

### Task 4: Evaluate bounded trace writes independently

**Files:** Modify `src/amsforge/runtime/trace_sink.py`; extend `tests/runtime/test_trace_sink.py` and applicable staged-publication tests.

**Interfaces:** Preserve `TraceSink.append(record: dict) -> None`, `finish() -> Path`, `abort() -> None`, mapper behavior and `buffered_records`. Only `_flush` changes internally from writelines to one joined batch write, still clearing the buffer only after a successful write.

- [x] **Step 1: Add `test_trace_flush_writes_one_canonical_bounded_batch`.** Use a counting stream wrapper to assert one write per nonempty flush for 1023/1024/1025 records; compare bytes against independent `json.dumps` with the existing canonical options. Verify mapper call order, Unicode/escaping/nested values, retained closed-sink and nonfinite rejection, and 1024-record bound. Run this test and confirm the old writelines path fails the batching assertion.
- [x] **Step 2: Implement the joined write in `_flush`.** Preserve the existing lock, encoder, measurement scopes, newline behavior, fsync, ownership and record buffer limit. Empty flushes need not issue a write. Do not introduce a second buffer that grows with run length.
- [x] **Step 3: Add `test_trace_batch_failure_and_sink_isolation`.** Inject batch write failure, flush and fsync failures; assert propagation and abort cleanup. Concurrent independent sinks must produce their own exact rows. Extend real staged-event publication failure tests to assert no partial success or replacement. A large individual record can duplicate only its current bounded batch, never accumulated run history; exercise existing memory regression and measure RSS in qualification.
- [x] **Step 4: Run `python -m pytest tests/runtime tests/probes/test_recording_sink.py tests/backend/test_project_job_publish.py -k 'not cdr' -q`.** Expect passing semantic/byte/failure cases. Gather separate diagnostic evidence against Task 3; if batching has no useful effect or raises material memory/compatibility concerns, omit this candidate using a new explicit revert commit rather than rewriting evidence. Do not claim speed based solely on write-call count.
- [x] **Step 5: Commit** `perf: batch canonical trace output within the existing record bound`, or record why the candidate was not retained.

### Task 5: Qualify full production behavior and measured improvement

**Files:** No new production optimization scope; update ignored qualification evidence and use the Task 1 comparison module.

**Interfaces:** Consume clean candidate commits, Task 2 controls, existing runner/semantic checks and `compare_runs`. Produce two candidate matrices, per-launcher comparison JSON, JUnit evidence, stable-artifact comparison results and evidence hashes.

- [x] **Step 1: Run focused regression on the final committed candidate.** `python -m pytest tests/performance tests/runtime tests/probes tests/backend/test_project_job_protocol.py tests/backend/test_project_job_worker.py tests/backend/test_project_job_publish.py tests/integration/test_project_probe_inspection.py -k 'not cdr' -q --junitxml=<evidence>/focused.xml`. Expect all required passes; disclose optional skips.
- [x] **Step 2: Run installed smoke, broad and profile gates sequentially.** Installed smoke uses Task 2's command with candidate evidence. Broad: `python -m pytest tests -q --ignore=tests/verification -k 'not cdr' --junitxml=<evidence>/broad.xml` with `AMSFORGE_REQUIRE_CONTAINER=1`, `AMSFORGE_REQUIRE_COSIM_CONTAINERS=1`, `AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1`, `AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1`. Profiles: `python -m pytest tests/container/test_container_smoke.py tests/integration/test_container_simulate.py -k 'not cdr' -q --basetemp=<evidence>/profile-pytest --junitxml=<evidence>/profiles.xml` with `AMSFORGE_REQUIRE_CONTAINER=1`, `AMSFORGE_PROFILE_PHYSICAL=0`. Use pinned dependencies, save logs, build/capability evidence and explicit optional skip reasons. Required native checks must execute; do not treat missing native prerequisites as qualified skips.
- [x] **Step 3: Execute full candidate matrices using Task 2's protocol and fresh candidate images.** No overlapping qualification load. Expect 112 successful trials for each launcher, all five ordinary samples per scenario, unchanged workloads/RC policy and complete provenance. Save exact argv and timestamps. Retain failed attempts; rerun only as separately labeled complete comparisons for a documented operational invalidity.
- [x] **Step 4: Compare stable artifacts and numerical evidence.** For corresponding control/candidate event runs compare traces/state/recordings and source identities; enumerate any path/provenance differences rather than scrubbing them generically. Mixed runs retain independent waveform/horizon/synchronization validation and unchanged numerical tolerance. Within-process reference encoders and unchanged instrumentation-toggle checks require literal bytes. Check output sizes and recording digests. Do not demand invented native-run waveform byte equivalence.
- [x] **Step 5: Run the Task 1 CLI separately for Docker and Podman.** Each report must include both primary targets and all 14 time/RSS budgets. Exit 0 establishes only these criteria; missing correctness/provenance gates still prevent acceptance. Retain exit 1 reports as actual missed targets. Generate SHA-256 evidence manifests and recheck every listed file.
- [x] **Step 6: Review the whole branch once with a fresh reviewer under requesting-code-review.** Supply spec, plan, exact diff, final measurements and failures; account for parent cProfile uncertainty. Resolve findings with focused regression before any new required qualification. Reuse the review thread for corrections; avoid duplicate whole-branch reviews. If independent review becomes unavailable, disclose author-only review instead of claiming independence.

### Task 6: Record adoption or an explicit target shortfall

**Files:** Modify `docs/PERFORMANCE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`; create `docs/acceptance/m72-trace-recording.md`. Update spec/plan status truthfully. README only if user guidance needs correction.

**Interfaces:** Consume Task 5 reports and verification evidence; produce a concise reproducible acceptance or incomplete-investigation record, with exact revisions, commands, artifact locations/digests and limitations.

- [x] **Step 1: Write the record from actual results.** Report per-launcher before/after medians and quartiles, improvement ratios, every regression budget, sampled resource limitations, failed attempts, unchanged artifact/numerical gates, adopted/rejected candidates and independent review status. Keep M7.1 history unchanged. If any target fails, mark this optimization unit incomplete, retain evidence, and do not widen scope or relax targets. Propose the next investigation explicitly.
- [x] **Step 2: Update engineering/architecture/roadmap wording only to the demonstrated extent.** Document codec ownership and bounded writes actually retained. Do not mark M7.3 complete or claim faster solver CPU/general analog simulation.
- [x] **Step 3: Run `git diff --check` and inspect `git status --short`/staged diff.** Expect documentation consistent with comparison artifacts, no placeholders or generated outputs in the commit. Read verification-before-completion before asserting results; no blanket rerun after documentation-only changes unless commands/behavior claims expose a new concern.
- [x] **Step 4: Commit** `docs: record M7.2 trace and recording qualification` (or `docs: record M7.2 optimization target shortfall` as applicable). Force-add only the approved spec/plan files because `docs/superpowers/` is ignored; never force-add generated evidence.
- [x] **Step 5: Report AGENTS.md post-coding fields in Japanese conversation:** Implemented, Tests executed, Results, Known limitations, Documentation changed, Suggested next task. Use finishing-a-development-branch for integration after verification; preserve the user's execution method and existing authorizations.

## Plan review and handoff

The plan was approved for native execution. Execution and final evidence collection are complete; the frozen improvement targets were missed, so this plan does not claim M7.2 adoption or authorize threshold changes.

Self-review covers all spec sections, exact interface/type names, five Review
Focus cases, frozen formulas, complete failure evidence, and the 448 full-matrix
trials across two revisions and two launchers (smoke/regression runs are extra).
The owner approved native execution after plan review. The completed execution used one whole-branch reviewer and the final evidence follow-up in the same review thread. See the acceptance record for measured outcomes and the composite test-coverage lineage.
