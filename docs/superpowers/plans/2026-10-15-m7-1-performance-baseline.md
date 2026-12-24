# M7.1 Performance Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Produce reproducible event-only and small mixed-feedback performance baselines that identify costs without changing simulation semantics.

**Architecture:** A repository runner invokes fresh production CLI processes sequentially and collects whole-trial resources. Optional bounded internal collectors propagate explicitly into supervised workers; separate reporting validates and aggregates ordinary, instrumented, and profiled trials.

**Tech Stack:** Python >=3.11, standard-library subprocess, Linux procfs, contextvars, cProfile/pstats, pytest, existing pinned OpenVAF/ngspice runtime and Docker/Podman launchers. No new runtime dependency.

**Spec:** `docs/superpowers/specs/2026-10-15-m7-1-performance-baseline-design.md`

## Global Constraints

- "Ordinary project simulation remains the execution path; benchmarks do not bypass compilation, subset validation, supervision, or result verification."
- "Use one excluded warmup and five ordinary measured repetitions per scenario by default; configuration may override these explicitly."
- "Native compilation runs freshly in every end-to-end trial."
- "Use a strict schema `1.0` for configuration and results."
- "Failed trials remain visible and do not enter successful-sample distributions."
- "Performance values do not become host-dependent CI thresholds."
- "No required physical check may silently skip during qualification."
- Preserve exact timing, source mappings, initialization, trace ordering, numerical tolerances and bounded storage; never alter reference data to pass tests.
- Write code, comments, documentation and commits in English. Keep generated profiles, runs and XML outside tracked source.
- M7.2 optimization, Rust work, simulator upgrades and CDR CI are excluded.

## Review Focus

- A compiler may start and exit between procfs samples: preserve observed accounting and label incomplete coverage, never claim exact CPU totals. Test in Task 3.
- A worker starts its own session: include it and its descendants rather than measuring only the CLI process group. Test in Tasks 3 and 5.
- Reusing a PID must not merge different processes; shared RSS must not become a claimed unique-memory peak. Test in Task 3.
- A completed simulation with corrupt or missing telemetry is not a successful instrumented trial; reject forged paths/digests without changing simulation artifacts. Test in Tasks 5 and 7.
- A failed repetition, missing native tool or cleanup failure must remain visible and prevent baseline success, even if other repetitions succeed. Test in Tasks 7 and 8.

## Before implementation

- [x] Read the approved spec, README, PRD, architecture, relevant probe/runtime specifications, and AGENTS.md. Use `using-git-worktrees` at execution time; do not create a worktree merely to review this plan.
- [x] Record the pre-change revision/status and inspect existing tests named below. Announce Goal, Relevant requirement, Files likely affected, Tests to add/update, and Risks/ambiguities before coding.
- [x] Use focused red/green tests for each deliverable. Commit only task files and update plan checkboxes; do not stage the untracked ngspice manual.

## File structure

Create `src/amsforge/performance/` with `model.py` (typed contracts), `codec.py` (strict JSON), `collect.py` (optional aggregate measurement), `resources.py` (process identities/accounting), `worker.py` (telemetry transport), and `report.py` (validation/aggregation). These are private engineering interfaces, not a public API.

Create `scripts/performance/` with `__init__.py`, `workloads.py` (deterministic inputs), `trial.py` (CLI wrapper), `runner.py` (sequential execution), and `baseline.json` / `smoke.json` (resolved scenario definitions). Create `benchmarks/performance/` for English source/deck templates, independent of `tests` imports.

Modify existing project job protocol/worker/publisher and `project_commands.py` only where measurement propagation, stage boundaries and telemetry transfer require it. Add small hooks in DES, coordinator, native callback/adapter, TraceSink and recording sink. Keep unrelated refactors out of scope.

Create tests in `tests/performance/` and `tests/integration/test_container_performance.py`. Add `docs/PERFORMANCE.md`, `docs/acceptance/m71-performance-baseline.md`, and short README/architecture/roadmap updates.

## Task 1: Strict workload and result contracts

**Files:** Create `src/amsforge/performance/{__init__,model,codec}.py`; create `tests/performance/{__init__,test_codec}.py`.

**Interfaces:** Define immutable `Scenario`, `BenchmarkConfig`, `MeasurementRequest`, `Metric`, and `TrialRecord` dataclasses. `Metric` has `value: int | float | None`, `unit: str`, `method: str`, `scope: str`, `availability: str`, and `reason: str | None`. A trial records scenario ID, mode, repetition, warmup flag, status, exit code, metrics, provenance and artifact references. Requests contain mode, trial ID, telemetry-relative namespace and schema version; no arbitrary output path or command.

Produce `parse_config(content: bytes) -> BenchmarkConfig`, `parse_request(content: bytes) -> MeasurementRequest`, `encode_trial(trial: TrialRecord) -> bytes`, and `decode_trial(content: bytes) -> TrialRecord`.

- [x] Write `test_config_defaults` asserting warmups=1, repetitions=5; `test_strict_json` rejecting duplicate/unknown keys, booleans as counts, nonfinite values, invalid modes and incompatible null/availability pairs; `test_trial_roundtrip` preserving measured zero versus missing; `test_request_namespace` rejecting traversal, absolute paths and NUL. Config requires positive horizons, repetitions, deadlines and sampling intervals, with nonnegative warmups.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_codec.py -q`; confirm failure because the contracts do not exist.
- [x] Implement the typed contracts and strict parsers using standard-library JSON with canonical newline-terminated encoding and no NaN. Use status values `success`, `execution_failure`, `timeout`, `measurement_failure`, `semantic_failure`, and `cancelled`; modes are `ordinary`, `instrumented`, `profiled`. Availability follows the spec verbatim.
- [x] Run the same tests; require all pass.
- [x] Commit: `feat: define strict performance workload and trial contracts`.

## Task 2: Deterministic balanced workloads and correctness oracles

**Files:** Create `scripts/performance/{__init__,workloads}.py`, `scripts/performance/{baseline,smoke}.json`, `benchmarks/performance/{event.vams.in,feedback.vams.in,feedback.cir.in,feedback.bridges.json}` and `tests/performance/test_workloads.py`.

**Interfaces:** `materialize(scenario: Scenario, destination: Path) -> dict[str, str]` writes a new input directory and returns relative file hashes. `prepare_probes(scenario: Scenario, inputs: Path) -> tuple[Path, Path] | None` uses production probe validation outside the timed region. `check_semantics(scenario: Scenario, run: Path) -> dict[str, object]` validates expected execution, using streaming readers.

Lock these full-matrix values before measuring: event source has 32 fixed integer probe candidates, tick period for interpretation 1 ns, center horizon 20,000 ticks, delay 10 ticks, selected count 1; vary delay over 1/10/100, horizon over 2,000/20,000/200,000, selected count over 0/1/16, deduplicating the center. Each recurrence has a blocking update, NBA update and `#0` continuation before its next positive delay. Density is scheduled recurring activations per tick, not a claim about total DES event count.

Mixed source has a derivative-backed RC output state, A2D sense and D2A feedback plus the same 32 fixed scalar candidates updated by a delayed source process. Use the existing feedback threshold 0.9 V, hysteresis 0.04 V, D2A mapping 0 -> 0 V and 1 -> -1.8 V, tick period 1 ns, native max step 1 us (qualification correction; see ledger and acceptance) and a pulsed external stimulus as in the RC fixture. Center horizon is 4,000,000 ticks and process delay 10,000 ticks. Vary delay over 1,000/10,000/100,000, horizon over 2,000,000/4,000,000/8,000,000 and selected scalar count over 0/1/16. Nonzero mixed selections additionally record the RC output voltage using accepted samples; requested sampling is disabled. Declare this extra voltage selection in the resolved manifest. The analog horizon covers each trial; do not terminate native analysis early.

Both families have seven unique full scenarios; each has one warmup, five ordinary trials, one instrumented trial and one profiled trial. Sampling interval is 0.01 s, outer trial timeout 300 s for the full baseline (qualification correction after an observed dense-profile timeout), mixed production budget 90 s. The default and smoke outer timeout remain 120 s. Smoke uses one scenario per family, horizon 100 event ticks / 2,000,000 mixed ticks, zero warmups and one repetition in each mode; it is not baseline evidence.

- [x] Write `test_materialization_is_deterministic`, `test_independent_axes` (14 full scenarios, 32 declarations unchanged by selection), `test_event_oracle` (repeated writes, NBA and delta ordering), `test_mixed_has_feedback` (both A2D and D2A changes required), and `test_unsupported_selection_fails`.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_workloads.py -q`; require expected missing implementation failures.
- [x] Implement templates with the existing supported subset, explicit project/backend endpoint configurations, hashes and resolved scenario metadata. Adapt semantics from `tests/integration/fixtures/mixed_rc_feedback.vams`, `tests/backend/run_ngspice_cosim.py` and physical RC tests; do not import test helpers in the runner. Use the existing RC analytic response policy `1e-6 + 1e-4 * abs(expected)` where applicable and existing fixture crossing criteria. If exact analog event counts are not guaranteed, validate direction, ordering and analytic crossing bounds rather than inventing a golden sequence. Unsupported template assumptions require a spec/plan correction before proceeding.
- [x] Run the workload tests and an event smoke through production CLI. Require successful compile, expected state/trace counts and canonical input hashes.
- [x] Commit: `feat: add balanced deterministic performance workloads`.

## Task 3: Whole-trial Linux resource collection

**Files:** Create `src/amsforge/performance/resources.py`; create `tests/performance/{test_resources,resource_child}.py`.

**Interfaces:** `ProcessIdentity(pid: int, start_ticks: int)`, `ProcessSample(identity, ppid, user_ticks, system_ticks, rss_bytes, voluntary_switches, involuntary_switches)`, `ResourceTracker(root: ProcessIdentity)`, `ResourceTracker.observe(samples: tuple[ProcessSample, ...]) -> None`, `ResourceTracker.finish() -> dict[str, Metric]`. `sample_procfs() -> tuple[ProcessSample, ...]` returns namespace-local snapshots; `ResourceTracker` follows ancestry and retains known descendants across reparenting.

- [x] Write `test_separate_session_descendant_is_included`; `test_pid_reuse_is_separate`; `test_concurrent_rss_peak` with samples (parent=10, child=30) then (parent=20, child=0), expecting 40 rather than 50; `test_cpu_not_double_counted` retaining exited-child own CPU and excluding parent child totals; `test_disappearing_child_marks_partial`; `test_unreadable_proc_is_missing`; and a real short-lived child integration check that does not assert timing or RSS magnitudes.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_resources.py -q`; require expected failures.
- [x] Implement PID/start-time tracking, concurrent RSS sums and cumulative own-CPU maxima. Use a child-launch handshake in the trial wrapper to capture the root identity before production work. Track escaped descendants after discovery and disclose children never observed. CPU/context-switch counts from samples are `partial` unless terminal accounting establishes complete disjoint coverage. Procfs absence gives explicit missing resources; mandatory wall time is collected separately. Bound logs/samples on disk; do not retain full snapshots per interval in memory.
- [x] Run resource tests; require pass, including timeout-bound completion of the real subprocess fixture.
- [x] Commit: `feat: collect process-tree performance resources with explicit coverage`.

## Task 4: Bounded optional timers and counters

**Files:** Create `src/amsforge/performance/collect.py`; modify `src/amsforge/runtime/{event_session,cosim,trace_sink}.py`, `src/amsforge/backends/ngspice/{shared,cosim_adapter}.py`, `src/amsforge/probes/recording/sink.py`; create `tests/performance/test_collect.py`.

**Interfaces:** `Collector(clock_ns: Callable[[], int])`, `Collector.scope(name: str) -> ContextManager[None]`, `Collector.count(name: str, amount: int = 1) -> None`, `Collector.snapshot() -> dict[str, object]`; `activate(request: MeasurementRequest, collector: Collector) -> ContextManager[None]`, `current_collector() -> Collector | None`. Use a context-local collector and fixed registered operation names. Native callbacks must resolve the owning collector captured during library construction, including background callback threads.

- [x] Write `test_nested_inclusive_exclusive` using an injected clock: parent=100 ns, child=30 ns, parent exclusive=70 ns; `test_exception_closes_scope`; `test_callback_thread_uses_owner`; `test_disabled_does_not_read_clock`; `test_counter_definitions`; and `test_aggregate_storage_is_bounded` comparing 100 versus 100,000 scope entries with a fixed key set.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_collect.py -q`; require expected failures.
- [x] Implement fixed-key aggregate counters/timers, a per-thread nesting stack, and locking for cross-thread aggregates. Count dispatch at `EventSession._dispatch`, native callback entries by entry-point name, native adapter advance calls, and coordinator `_cycle` / `_apply_a2d` / `_d2a_updates` separately. Record trace encoding/write and gzip append/finalization scopes. Capture inclusive native-call duration without labeling it pure solver time. Reject unknown names instead of accumulating arbitrary event IDs. No per-event telemetry history.
- [x] Run collector tests plus `PYTHONPATH=src:. python -m pytest tests/runtime tests/probes/test_recording_memory.py -q -k 'not cdr'`; preserve existing behavior and memory limits.
- [x] Commit: `feat: add bounded opt-in runtime performance collection`.

## Task 5: Explicit worker transport, stage timers and profiling

**Files:** Create `src/amsforge/performance/worker.py`; modify `src/amsforge/{project_commands,project_job_protocol,project_job_worker,project_job_publish}.py`; create `tests/performance/test_worker_measurement.py`; extend `tests/backend/{test_project_job_protocol,test_project_job_worker,test_project_job_publish}.py`.

**Interfaces:** Add optional `measurement_request: MeasurementRequest | None = None` to `CapturedProjectJob` and `capture_job`. An active root collector passes its request explicitly when capturing the job. Preserve job descriptor 1.0/1.1 bytes when disabled; measurement-enabled descriptors use 1.2, a strict `measurement` object and optional paired recording roles. `run_measured_worker(request: MeasurementRequest, directory: Path, operation: Callable[[], int]) -> int` writes telemetry/profile outside the simulation result. `validate_worker_measurement(job: CapturedProjectJob, private: Path) -> tuple[Path, ...]` checks trial ID, schema, fixed names and digests before transfer.

- [x] Write `test_old_job_bytes_unchanged`, `test_measurement_bundle_roundtrip_with_and_without_recording`, `test_reject_unknown_mode_path_and_digest`, `test_worker_profile_contains_dispatch`, `test_missing_telemetry_fails_measurement`, `test_tampered_trial_id_rejected`, and `test_profile_failure_preserves_runtime_failure`. Disabled and instrumented calls must produce identical IR, traces and state.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_worker_measurement.py tests/backend/test_project_job_protocol.py tests/backend/test_project_job_worker.py tests/backend/test_project_job_publish.py -q`; confirm new cases fail for the intended missing transport.
- [x] Implement worker-private `measurement/` sibling artifacts and a digest-bound index; keep the existing simulation terminal record/schema intact. Bind the request digest in the enabled job and validate its telemetry separately. Transfer validated measurement files to the root collector's private telemetry namespace before deleting the worker directory. Do not add telemetry inside the published simulation result or leak destination paths into source traces.
- [x] Add stage scopes for input capture, parent preparation, worker preparation/lowering, native compile, setup, execution, finalization, worker verification and publication. Preserve repeated work as separate process-scoped records. In profiled mode run cProfile separately in parent and worker, emitting `.pstats` and deterministic sorted summaries; identify native callback thread coverage limits. Ordinary mode installs neither collector nor profiler. Validate enabled telemetry after successful execution; missing telemetry is a measurement failure, not simulation success evidence.
- [x] Run the focused tests and `tests/integration/test_project_supervised_route.py`; require all pass with old descriptor compatibility intact.
- [x] Commit: `feat: propagate validated performance measurement into project workers`.

## Task 6: Summary validation and reproducible reporting

**Files:** Create `src/amsforge/performance/report.py`, `scripts/performance/provenance.py`; create `tests/performance/test_report.py`.

**Interfaces:** `summarize(trials: tuple[TrialRecord, ...]) -> dict[str, object]`, `render_markdown(summary: dict[str, object]) -> str`, `collect_provenance(inputs: Path) -> dict[str, object]`, `simulation_size(run: Path) -> int`. Return schema 1.0 summaries with separate scenario/mode/environment/launcher groups and all trial references.

- [x] Write `test_distribution_values`: values 1/2/3/4/5 give median=3, min=1, max=5, Q1=2, Q3=4 using `statistics.quantiles(method='inclusive')`; singleton quartiles equal the only value. Add `test_failure_and_warmup_excluded`, `test_partial_metrics_not_zero_filled`, `test_launchers_not_pooled`, `test_size_excludes_telemetry`, `test_nonfinite_rejected`, `test_report_reproducible`, and `test_provenance_does_not_dump_secrets`.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_report.py -q`; require expected failures.
- [x] Implement summaries retaining every trial, per-metric availability counts and full successful raw sample arrays. Missing mandatory repetitions prevent overall success. Output unmeasured pure solver time as unavailable, preserve inclusive timer labels and cross-process overlap, and show unaccounted time without fabricated attribution. Collect only whitelisted thread settings, identities and resource limits; record dirty source state and content hashes for local changes.
- [x] Run tests; require pass without depending on a native simulator or host performance.
- [x] Commit: `feat: report validated performance distributions and provenance`.

## Task 7: Sequential runner, production CLI wrapper and atomic reports

**Files:** Create `scripts/performance/{trial,runner}.py`; create `tests/performance/test_runner.py`; reuse atomic no-replace directory publication.

**Interfaces:** `trial.main(argv: list[str] | None = None) -> int` loads a strict trial descriptor, performs the root identity handshake, activates optional collection and calls `amsforge.cli.main(simulation_argv)`. `run_trial(scenario: Scenario, mode: str, repetition: int, warmup: bool, directory: Path) -> TrialRecord`; `runner.main(argv: list[str] | None = None) -> int`. Runner command: `python -m scripts.performance.runner --config scripts/performance/baseline.json --output-dir DIR`.

- [x] Write `test_fresh_process_per_trial`, `test_profiled_trials_not_in_ordinary_distribution`, `test_preparation_excluded_from_clock`, `test_nonzero_trial_retained_without_retry`, `test_missing_tool_fails_required_case`, `test_telemetry_corruption_is_failure`, `test_timeout_cleans_separate_sessions`, `test_cancel_no_orphans`, `test_cleanup_failure_retains_private_diagnostics`, `test_destination_race_preserves_other_writer`, and `test_empty_or_invalid_config_runs_nothing`.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/performance/test_runner.py -q`; require expected failures.
- [x] Implement sequential scenario scheduling with warmup -> ordinary repetitions -> instrumented -> profiled ordering. Use argument arrays, no shell commands or arbitrary command configuration. Capture whole-trial wall time around launch/exit; prepare inputs/probe plans and run postchecks outside it. Stream logs/resource records to disk with bounded buffers. Start a new trial session and track workers across their separate groups; termination sends signals to all observed owned descendants and verifies cleanup, retaining uncertainty as failure.
- [x] Save `resolved-config.json`, `environment.json`, `trials/<id>/trial.json`, logs, `simulation/`, `telemetry/`, `summary.json`, and `report.md` in a private staging directory. Publish complete success or failed reports only after cleanup; exit 0 only for full success, 2 for invalid input, 1 for execution/measurement/semantic/report failure, 130 for cancellation. A failed required repetition cannot be repaired by silently taking another sample.
- [x] Run all `tests/performance` and the event smoke runner in `/tmp`; inspect saved ordinary/profiled separation and semantic checks.
- [x] Commit: `feat: run reproducible sequential performance trials`.

## Task 8: Installed qualification, recorded baseline and documentation

**Files:** Create `tests/integration/test_container_performance.py`, `docs/PERFORMANCE.md`, `docs/acceptance/m71-performance-baseline.md`; modify `README.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`.

**Interfaces:** Reuse `tests/integration/cp_pll_containers.py:prepare` and installed Python `/opt/amsforge/venv/bin/python`. Mount the repository runner read-only, invoke it with installed `amsforge`, and ensure source-tree `src/amsforge` is not imported. Required test nodes are `test_installed_performance_smoke[family-launcher]` for two families and two launchers.

- [x] Write the four installed cases asserting successful semantic checks, ordinary/instrumented/profiled separation, worker telemetry and dispatch profile presence for mixed runs, complete required repetitions, and declared native identity. Add `test_measurement_toggle_preserves_artifacts` covering event and mixed traces, source mapping, state, recording metadata/content and analog numerical checks under unchanged policies. Tests must not compare raw gzip bytes when the existing contract only guarantees decoded content.
- [x] Run targeted host tests first; then run `AMSFORGE_REQUIRE_CONTAINER=1 PYTHONPATH=src:. python -m pytest tests/integration/test_container_performance.py -q --junitxml=/tmp/m71-containers.xml`. Confirm required cases cannot skip. Report native/environment blockers rather than replacing real execution with a stub.
- [x] Execute the full 14-scenario baseline in each pinned launcher, sequentially, using a clean committed execution worktree and installed package. Store bundles in `/tmp/m71-baseline-docker` and `/tmp/m71-baseline-podman` (or a user-provided artifact root); record image ID, tool/library hashes, revision, commands and bundle hashes. Keep launcher distributions separate. Persist evidence in an agreed durable artifact location if `/tmp` will not survive handoff; never call ephemeral evidence durable.
- [x] Inspect all repeated samples and profiles. Identify dominant measured costs, native-inclusive ambiguity and resource coverage limits. Write proposed M7.2 candidates without claiming speedup or inventing improvement budgets; baseline review precedes freezing those targets.
- [x] Run the broad gate with the pinned Python/dependencies/FST tools as documented in M6.3 acceptance: `AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1 PYTHONPATH=src:. python -m pytest tests -q -r s --ignore=tests/verification -k 'not cdr' -p no:cacheprovider --junitxml=/tmp/m71-broad.xml`. Run the separate profile smoke gate from `docs/acceptance/m63-offline-inspection.md`. Investigate new failures/skips; do not weaken tolerances or CI exclusions.
- [x] Document reproduction, schema/metrics, timing exclusions, resource limits, defaults, failure statuses and measured evidence. Mark M7.1 qualified only when mandatory gates and baseline pass; M7.2/M7.3 remain planned. Run `git diff --check` and inspect staged files for generated artifacts.
- [x] Commit: `docs: qualify M7.1 performance baseline and profiling` (include its integration tests with the implementation if needed for a coherent earlier qualification commit).

## Self-review and execution handoff

Spec coverage: workload/axes/defaults -> Task 2; optional bounded instrumentation -> Task 4; stages/worker profiles -> Task 5; resources/coverage -> Task 3; provenance/distributions -> Task 6; cleanup/publication/status -> Task 7; physical correctness/evidence/documentation -> Task 8. Task 1 supplies the shared strict contracts. All five Review Focus cases have named tests above.

Review interfaces before changing them; if production behavior or measurement claims need a different contract, update the spec/plan and explain the difference. Do not treat evidence of a bottleneck as authorization to implement M7.2 optimization in this plan.

The owner approved Native execution. Native execution is used because the eight tasks share strict result, collector and worker-transport interfaces, and no subagent tool is available in the current session. After owner review, use `superpowers:executing-plans` and keep focused task verification plus whole-change review explicit. Do not promise an independent reviewer unless the execution environment provides one.
