# Native Co-Simulation Comparison Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Status:** Approved for Native execution. Tasks 1-8 are implemented and reviewed. Task 9 code and documentation are implemented. Matching images and development freezes have now been prepared, but the required physical smoke remains open after a CP-PLL numerical repeatability failure. See `docs/handoffs/2026-10-23-cp-pll-repeatability.md`. Official timing has not started.

**Goal:** Build a fresh, independently auditable full comparison harness without executing official performance trials.

**Architecture:** A new `scripts.performance.native_comparison` package captures inputs, freezes identities and schedules, executes supervised trials sequentially, and independently audits retained evidence. It reuses production entry points and scientific validators while leaving historical RC comparison modules unchanged. Development smoke execution cannot qualify official performance.

**Tech Stack:** Existing Python development environment, standard-library JSON/hashlib/subprocess/filesystem facilities, pytest, existing prepared mixed-job APIs, pinned Rust/OpenVAF/ngspice runtime, Docker and Podman.

**Spec:** [Owner-approved comparison design](../specs/2026-10-22-native-cosim-comparison-design.md), refining Task 15 of the [migration plan](2026-10-21-native-rust-ngspice-worker.md).

## Global Constraints

- Fresh implementation: do not cherry-pick `7ab3f70` or import old comparison orchestration/qualification modules.
- Reuse production CLI/workers, `scripts.performance.runner.execute`, resource monitoring and existing scientific validators.
- Preserve historical `trial.py`, RC readers, quarantine behavior, production defaults, goldens and numerical policies.
- All documents, code comments, configuration and commit messages use English.
- Keep external CP-PLL inputs and raw/build artifacts ignored under ADR-027.
- Exactly 16 workloads, two boundaries, five arms and six attempts per cell: 960 attempts per launcher; 1,920 total.
- P/H/N ordinary orders: PHN, HNP, NPH, NHP, PNH, with scenario-index rotation; one excluded warmup and five ordinary observations.
- Shipping controls: one warmup per revision, then five alternating before/after pairs rotated by scenario index.
- Worker and CLI are separate process invocations and distributions. Docker and Podman execute sequentially.
- RC: absolute/relative analytic limits `1e-6`/`1e-4`, 32 scalar candidates, 1 ns tick, maximum step 1 us, 90-second production budget.
- Full CDR 4096 UI and CP-PLL 40 us nominal profiles retain 1800-second production budgets; CP-PLL retains 512 MiB and existing resource scopes.
- `OMP_NUM_THREADS=1`; no concurrent tests/builds/profilers during ordinary timing.
- Native/Python median wall <=1.05 per cell; delay-1000 RC worker cells <=0.80; dense CLI <=1.05.
- Tree RSS <=Python + max(5% of Python, 4 MiB), plus existing absolute caps. No new CPU or shipping-control acceptance threshold.
- No retries, resumed experiments, replacement samples, partial-cell qualification or ordinary/diagnostic pooling.
- No official freeze/run until identity-bound implementation/review/test/build/physical evidence is complete. Official timing and completing Task 14 are outside this plan.

## Review Focus

1. A rehashed manifest must not relabel a short job, deadline or different source tree as an approved case: decode and compare actual bundle content (Tasks 2, 4).
2. An oracle that writes its view and then throws must never modify or qualify original evidence; test real exceptions and finally-path inventory checking (Tasks 3, 6).
3. Invalid/nonfinite metrics and cleanup exceptions must retain attempts and observed failure RSS instead of losing evidence during serialization (Task 6).
4. Journal truncation, crashes between result and journal publication, and extra/duplicate rows must not permit retries or a successful subset verdict (Tasks 7, 8).
5. Ambient Python/tool paths or development evidence must not silently substitute shipping controls or authorize official execution (Tasks 2, 4, 5, 9).

## Execution setup and file map

Before coding, read root `AGENTS.md`, `README.md`, `docs/PRD.md`,
`docs/ARCHITECTURE.md`, the spec, approved migration policy, ADR-027/035 and the
latest native handoff. Use using-git-worktrees at execution time to create a fresh
isolated branch from main; do not disturb the source-PC evidence worktrees.
Preserve and inspect draft `7ab3f70` read-only as a requirements checklist.

Inspect existing tests before changes: `tests/performance/test_native_cosim_comparison.py`,
`test_timing_boundary.py`, `test_runner.py`, `test_resources.py`,
`tests/backend/test_prepared_mixed_protocol.py`, `test_prepared_mixed_execution.py`,
`test_project_job_supervisor.py`, `test_native_cp_pll_acceptance.py`, and
`tests/integration/test_cosim_backend_selection.py`.

Create the package below, with each file owned by the named task. No product
`src/amsforge` change is planned; if a production defect blocks integration,
record it and scope its correction separately before changing runtime behavior.

| File under `scripts/performance/native_comparison/` | Responsibility |
| --- | --- |
| `__init__.py`, `contracts.py` | Versioned validated records and fixed policy |
| `storage.py` | Strict JSON, hashes, inventories, private copies, durable publication |
| `capture.py`, `controls.py` | Sixteen input cases and exact shipping snapshots |
| `oracles.py` | Independent scientific verification on private copies |
| `freeze.py` | Identity-bound manifest and complete schedule |
| `commands.py` | Production commands and observed backend validation |
| `trial.py` | One timed invocation and retained evidence |
| `run.py` | Exclusive sequential schedule journal |
| `audit.py` | Independent reconstruction and cell reports |

Create tests in `tests/performance/native_comparison/` with `__init__.py`,
`conftest.py` for explicit synthetic evidence fixtures and one test file per
component. Add `tests/integration/test_container_native_comparison_v2.py` and
`tests/integration/native_comparison_v2_containers.py` for physical smoke coverage.
Update `docs/PERFORMANCE.md` and the current continuation handoff in Task 9.

## Shared record and command contracts

All new records use `format="amsforge-native-comparison"`, `schema_version="2.0"`
and a `kind` discriminator. Strict readers reject duplicate keys, nonfinite
numbers, wrong primitive types (including bool-as-int), unknown versions and
unknown fields. JSON objects below are validated dictionaries, not unchecked
user data. Serialize canonical digests with sorted keys, compact separators and
UTF-8; SHA-256 hashes identify content, not authenticate it.

- **Inventory:** relative POSIX file names to SHA-256, rooted at a separately recorded absolute mount path. Reject symlinks, traversal, special files and duplicate paths; complete inventories detect additions/removals. Verification copies must have different inodes from originals.
- **Case:** `id`, `index`, `family`, `fixture_id`, `inputs`, `raw_bundle`, `prepared_bundle`, `cli_args`, `inventory`, `fixture_inventory`, `until_tick`, rational `tick_period_seconds`, `max_step_seconds`, `event_time_tolerance_seconds`, `production_seconds`, `cli_seconds`, `validation_seconds`, `rss_cap_bytes`, `scientific_files`, `provenance_files`, `parameters`. Scientific/provenance filenames are explicit, family-specific lists.
- **Capture:** `cases` in fixed order, `controls` keyed by `shipping-before`/`shipping-after`, `inventory`, `dependencies`. Control records contain full commit ID, package path, complete tracked package inventory and dependency/environment identities.
- **Trial key:** launcher, boundary, case ID/index, arm, warmup flag, repeat. Arms are `P`, `H`, `N`, `shipping-before`, `shipping-after`; repeat 0 is warmup, 1..5 ordinary. A stable `trial_id` is the SHA-256 of the canonical key.
- **Execution:** Python/native executable and build identities, resolved OpenVAF/ngspice/zlib identities and dynamic closure evidence, optional extension identity for H, exact package/dependency inventories, immutable image identity per launcher, explicit environment and cache policy. Bind command templates using only `{result}`, `{terminal}`, `{supervisor_fd}` and `{parent_memory}` substitutions; resolve these from the owned attempt directory/pipe and journal the exact actual argv.
- **Prerequisite:** `stage`, `status="passed"`, measured source/build/image/fixture identities, and evidence file inventory. Required stages are implementation, review, tests, release-build, installed-mixed, installed-source-cross, installed-cdr, installed-cp-pll. Require both launcher environments for installed stages. Bind stage evidence to the selected release identities; old unrelated passes do not suffice.
- **Frozen:** mode `development|official`, capture, policy, execution, prerequisites, full schedule, all bound inventories, and a canonical `manifest_sha256` over all fields except itself. A full freeze always contains both launchers; one run selects exactly one launcher slice.
- **Trial:** frozen digest/key, exact argv/environment identity, status, process outcome, raw resources, finite wall/RSS or null, metric diagnostics, result/log/terminal inventories, observed backend identity, oracle report references and error details. Statuses: success, execution_failure, timeout, cancelled, supervision_failure, identity_failure, metric_failure, validation_failure, interrupted.
- **Journal:** one durable start and one durable finish per attempted key. Start precedes launch; finish binds sealed trial-record digest. A start without finish is interrupted, a never-started key is missing. No retry is legal for either.
- **Audit:** per-launcher/boundary/case/arm counts and distributions, comparisons N/P and H/P, shipping-after/before controls, failures and resource uncertainty. `performance_accepted` is false for development, incomplete, invalid-protocol or failed scientific evidence. Separate prerequisite correctness and architecture verdicts are referenced, not inferred from medians.

New CLI entry points use `python3 -m scripts.performance.native_comparison.<module>`:
`capture --output DIR --cp-pll-sources DIR --shipping-before COMMIT --shipping-after COMMIT`,
`freeze --capture PATH --execution PATH --prerequisites PATH --mode development|official --output PATH`,
`run --frozen PATH --launcher docker|podman --artifacts DIR`,
`audit --frozen PATH --artifacts DIR --output NEW_PATH`.
Capture CLI records the current repository root internally, not from ambient imports.
Exit 0 means successful command completion, 1 a failed attempt or incomplete/failed
audit, and 2 invalid inputs, blocked prerequisites or invalid protocol. Development
audit can return 0 for complete valid smoke evidence while retaining acceptance=false.
No standalone trial CLI or workload-subset option is needed; integration tests
call `run_trial` directly with a development manifest for selected full-size cases.

### Task 1: Strict records and durable artifact storage

**Files:** Create package initializers, `contracts.py`, `storage.py`, test `conftest.py`, `test_contracts.py`, `test_storage.py`.

**Interfaces:** `contracts.validate(kind: str, record: dict) -> dict`, `case_definitions() -> list[dict]`, `schedule() -> list[dict]`; `storage.read_json(path: Path) -> dict`, `write_new(path: Path, record: dict) -> None`, `inventory(root: Path) -> dict[str,str]`, `verify_inventory(root: Path, expected: dict) -> None`, `copy_view(source: Path, destination: Path) -> dict`.

- [x] Write `test_schedule_matches_complete_policy`: assert 1,920 unique IDs, 960 per launcher, 30 attempts per case/boundary/launcher, correct five ordinary orders and alternating shipping pairs. Assert exact RC triples and source-cross plain/recorded order from the spec.
- [x] Write strict-record/storage tests: reject duplicate keys, NaN, bool repeat, extra fields, old RC format, traversal, symlinks and added files; `write_new` refuses overwrite and synchronizes file and parent directory; copies have different inodes.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_contracts.py tests/performance/native_comparison/test_storage.py`; expect RED from missing new APIs.
- [x] Implement the shared contracts, canonical hashing and durable exclusive publication. Use a private sibling and atomic no-replace publication; never delete a pre-existing destination after failure. Keep schedule/policy definitions independent of observed results and old comparison modules.
- [x] Rerun the same command; require all assertions pass.
- [x] Commit only Task 1 files as `Define strict full comparison records and storage`.

### Task 2: Capture complete inputs and shipping controls without simulation

**Files:** Create `capture.py`, `controls.py`, `test_capture.py`, `test_controls.py`.

**Interfaces:** `capture.capture(destination: Path, *, repo: Path, cp_pll_sources: Path, before: str, after: str) -> Path`; `capture.validate_case(case: dict) -> None`; `controls.capture(repo: Path, before: str, after: str, destination: Path) -> dict`; `controls.verify(control: dict) -> None`. Returns a capture manifest path; consumes Task 1 records/storage.

- [x] Write `test_capture_has_all_16_exact_cases`: decode every prepared/raw bundle and compare sources, horizon, policy, solver, recording and physical times. Assert CDR horizon 4096000000, CP-PLL horizon 40000000000, nominal 10 ps CP-PLL, 1800 s deadlines and 512 MiB CP cap. Patch only simulator execution to raise, proving capture invokes no solver.
- [x] Write `test_capture_rejects_changed_external_inputs_before_publication`, `test_deadline_metadata_cannot_override_decoded_job`, `test_controls_capture_grammar_data_and_exact_commit`, and `test_controls_reject_symlink_or_ambient_package`. Use temporary Git repositories for snapshot tests; reject branch names and unavailable commits. Explicitly configured real CP sources use `tests.cp_pll_workspace`; never synthesize their bytes.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_capture.py tests/performance/native_comparison/test_controls.py`; require RED.
- [x] Implement capture with `capture_job`, `prepare_mixed`, `write_job_bundle`, `write_prepared_bundle`, RC materialization/probe APIs, and existing source-cross fixture definitions. Read Git tracked blobs rather than checking out revisions. Capture dependencies and all validator/fixture bytes. Set outer CLI envelopes to existing 120 s RC, 900 s source-cross, 2400 s CDR/CP-PLL; validation budget 600 s, explicitly separate from production time.
- [x] Rerun focused tests with exact CP inputs when available; record external-input skips, which cannot satisfy full capture qualification.
- [x] Commit as `Capture complete comparison cases and shipping controls`.

### Task 3: Scientific verification with isolated copies

**Files:** Create `oracles.py`, `test_oracles.py`.

**Interfaces:** `oracles.verify(case: dict, result: Path, output: Path, *, seconds: float) -> dict`; consumes validated cases and complete inventory/copy helpers. Returns scientific-file hashes and independent family report; failures raise after retaining diagnostics and checking original integrity.

- [x] Write tests asserting existing RC analytic checks, source-cross saved replay/recording plus fixed roots/feedback, CDR six reference families, and CP-PLL normalized closed-loop checks are dispatched with frozen inputs. Test actual altered scientific records, not just a false return from a mock.
- [x] Write `test_oracle_writes_copy_then_raises`, `test_original_mutation_is_detected_even_on_exception`, and `test_validation_timeout_preserves_sealed_output`: compare complete original inventories in every exit path and assert no inode is shared with the view.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_oracles.py`; require RED.
- [x] Implement private views with Task 1 storage. Reuse `workloads.check_semantics`, `run_source_cross_verify`, `run_verify`, and `cp_pll_closed_loop_checks.normalize/correlate`. Enforce bounded validation including exceptions, and finally-path original inventory checks; never modify reference files or gzip bytes.
- [x] Rerun focused tests; require unchanged tolerances and retained failure reports.
- [x] Commit as `Verify comparison outputs through isolated scientific views`.

### Task 4: Identity-bound freeze and prerequisite gates

**Files:** Create `freeze.py`, `test_freeze.py`.

**Interfaces:** `freeze.freeze(capture: Path, execution: Path, prerequisites: Path, output: Path, *, mode: str) -> Path`; `freeze.load(path: Path) -> dict`; consumes Tasks 1/2. Module `main(argv=None) -> int` implements the specified CLI.

- [x] Write tests proving identical schedules, refused overwrite, digest verification, exact bundle/case agreement, and rejection of changed fixtures/tools/compiler PATH/package dependencies even after a manifest is rehashed.
- [x] Write `test_official_freeze_requires_both_launcher_physical_gates`, `test_unrelated_revision_pass_cannot_authorize_freeze`, and `test_development_manifest_never_becomes_official`: omit each required stage and alter source/build/image identity independently. Assert failure occurs before publishing an official manifest.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_freeze.py`; require RED.
- [x] Implement frozen policy/schedule generation, bound inventories, strict case validation and prerequisite evidence joins. Resolve real tool identities before freezing. `load` revalidates schema, digest, generated schedule and policy rather than trusting supplied counts. Do not automatically build, install, run tests or qualify physical gates.
- [x] Rerun focused tests; official fixtures in tests are synthetic and never published as real qualification.
- [x] Commit as `Freeze complete comparison identities and prerequisite evidence`.

### Task 5: Exact production invocations and observed identities

**Files:** Create `commands.py`, `test_commands.py`.

**Interfaces:** `commands.build(trial: dict, frozen: dict, directory: Path, *, supervisor_fd: int | None) -> tuple[list[str], dict]`; `commands.validate_output(trial: dict, frozen: dict, directory: Path, measured: dict, *, deadline: float) -> dict`. Consumes Tasks 1/2/4; returns exact argv/environment and validated observed backend provenance respectively.

- [x] Write exact-command tests for all five arms and both boundaries. P/H prepared workers use `amsforge.prepared_mixed.python_worker --backend python|rust-hybrid`; N uses native `run`; shipping workers use original `amsforge.project_job_worker` positional raw-job route. CLI P/H/N uses explicit `--cosim-backend`; shipping CLI uses explicit `--event-engine python` from captured packages.
- [x] Test a real small child process reporting imported package/data locations under the frozen shipping environment. Assert ambient checkout/PYTHONPATH cannot substitute it; assert changed native/extension identities, terminal nonce and observed backend are rejected.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_commands.py`; require RED.
- [x] Implement command assembly without shell strings. Keep supervisor pipe ownership outside measured workers. Bind Python safe-path mode, executable paths and the full effective environment, including inherited variables: `runner.execute` merges `os.environ`, so freeze and check that merged environment before launch, rejecting added/changed ambient variables. Production supervisor and runtime evidence remain authoritative. Use `validate_worker_result` with captured native/prepared identity expectations and a `WorkerOutcome` whose independent validation deadline does not reuse expired execution time. Preserve original measured deadlines and process outcomes. Validate CLI source/policy/build/supervision evidence and final CP parent HWM using the existing CP acceptance conventions; the same wrapper applies to every capped CLI arm.
- [x] Rerun focused tests plus `tests/backend/test_prepared_worker_identity.py` and `tests/integration/test_cosim_backend_selection.py`; report optional-runtime limitations explicitly.
- [x] Commit as `Bind comparison commands to production execution identities`.

### Task 6: One measured attempt with durable failure evidence

**Files:** Create `trial.py`, `test_trial.py`.

**Interfaces:** `trial.run_trial(trial: dict, frozen: dict, directory: Path) -> dict`; consumes `commands.build/validate_output`, `oracles.verify`, and storage. The directory must be new; output record is sealed once. Uses existing `runner.execute(argv, directory, timeout=..., interval=.01, env=..., pass_fds=...)`.

- [x] Write synthetic-clock tests placing compilation/execution/recording/finalization inside worker time, production validation/publication inside CLI time, and oracle/hashing outside both; assert separate invocations and no subtraction-derived times.
- [x] Write tests for each process failure, cancellation, cleanup exception, identity change, actual oracle exception, NaN/Infinity wall/CPU, invalid RSS, failure with valid observed RSS, missing samples, cap exceedance and malformed terminal evidence. Assert every launched attempt has a retained finite-JSON record, logs and raw diagnostics; unsuccessful observed RSS is preserved.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_trial.py`; require RED.
- [x] Implement preflight, pipe lifetime, process call, immediate raw measurement capture, metric normalization/diagnostics, output sealing, postchecks and bounded oracle verification. Preserve production limits decoded from the bundle and CLI outer envelopes separately. Record exceptions without hiding cleanup or output mutation; always close owned descriptors. A nonzero execution cannot be rescued by an oracle result.
- [x] Rerun focused tests plus existing timing-boundary/resource tests; require evidence retention on all failure paths.
- [x] Commit as `Retain complete measured attempts and validation failures`.

### Task 7: Exclusive sequential runner and interruption accounting

**Files:** Create `run.py`, `test_run.py`.

**Interfaces:** `run.run(frozen: Path, artifacts: Path, *, launcher: str) -> int`; consumes Task 4 loader and Task 6 trial function. Implement CLI `main(argv=None) -> int`. Writes exclusive experiment identity, append-only durable start/finish journal and a stop record when needed.

- [x] Write `test_runner_uses_exact_960_launcher_rows`, `test_second_invocation_cannot_resume`, `test_cancel_stops_before_next_launch`, and `test_crash_after_result_before_finish_does_not_retry`. Assert launch order and single active invocation, start-before-launch, finish fsync-before-next, and complete inventories bound to finish records.
- [x] Test identity drift, unsafe cleanup, protocol deviation and launcher-lock conflicts stop launches; ordinary execution failures are retained and later scheduled attempts remain eligible. Verify simultaneous Docker/Podman runs sharing the experiment lock are refused.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_run.py`; require RED.
- [x] Implement schedule slicing by launcher without workload/arm filtering, exclusive run claim, shared launcher lock and durable journal protocol. A new launcher gets its own immutable run identity under the experiment root; existing run claims cannot be overwritten. Record the limits of lock-based isolation and preserve protocol-deviation files.
- [x] Rerun focused tests using synthetic trials; no official measurements occur.
- [x] Commit as `Execute frozen schedules with exclusive durable journals`.

### Task 8: Independent audit and separate comparison reports

**Files:** Create `audit.py`, `test_audit.py`.

**Interfaces:** `audit.audit(frozen: Path, artifacts: Path, output: Path) -> dict`; consumes frozen loader, record validation, original inventories and independent oracles. CLI maps invalid input/protocol to 2 and valid incomplete/failed evidence to 1. Write a new report without modifying prior audit or trial files.

- [x] Write corruption tests for rehashed changed result, forged success/oracle verdict, swapped engine/source/codec, modified gzip, journal truncation, unmatched start/finish, extra/duplicate trials and missing warmup. Assert independent oracle execution and that incomplete cells have no qualifying median.
- [x] Write exact-threshold tests: N/P 1.05 passes, above fails; dense worker 0.80 passes, dense CLI uses 1.05; RSS bound is P + max(.05*P,4194304). Shipping ratios use before, without an invented shipping gate. CPU and sampling availability remain explicit. Development and protocol-deviation reports never accept performance.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison/test_audit.py`; require RED.
- [x] Implement schedule reconstruction and independent evidence checks. Count each scheduled key once; classify unmatched starts as interrupted and absent starts as missing. Gate each cell on all six valid required attempts, then exclude its warmup from five-observation statistics. Require per-repeat scientific equivalence to P or shipping-before as appropriate. Distinguish structural invalidity from incomplete evidence, and report separate architecture/correctness prerequisite status and performance verdicts.
- [x] Rerun focused tests and existing `test_native_cosim_comparison.py`; old quarantine behavior must remain unchanged.
- [x] Commit as `Audit complete comparisons independently of trial verdicts`.

### Task 9: Physical smoke integration and documented continuation

**Files:** Create `tests/integration/native_comparison_v2_containers.py`, `test_container_native_comparison_v2.py`; modify `docs/PERFORMANCE.md`, `docs/handoffs/2026-10-22-native-cosim.md`, and the new spec/plan status as warranted. No edits to historical evidence or golden outputs.

**Interfaces:** Container helper `run_smoke(launcher: str, artifacts: Path) -> dict` builds no products and consumes explicitly supplied pinned images, exact CP inputs, matching extension/native builds and control commits. Environment `AMSFORGE_REQUIRE_NATIVE_COMPARISON_V2=1` makes absent prerequisites fail instead of skip. Reuse existing container launch helpers where their mount/identity contracts fit; do not reuse the unrelated XSPICE no-go comparison tests.

- [x] Add mandatory smoke tests launching full-size RC plain/16-probe and all six source-cross cases through P/H/N and shipping controls at both boundaries on Docker and Podman. Full nominal CDR/CP-PLL runs exercise at least one real path per arm/boundary per launcher through the new harness; required runs cannot pass by skip. All use development manifests and call single trials directly, outside an official schedule; report each physically exercised combination and any remaining gap.
- [x] Run the mandatory tests before wiring the helper; require RED for missing helper/routing, preserving missing-environment failures as explicit prerequisites rather than semantic failures.
- [x] Implement the container helper and document capture/freeze/run/audit commands, evidence prerequisites, explicit control commits, resource/timing boundaries, new format isolation, nonqualifying smoke scope and the unchanged quarantine. Keep both-launcher trials sequential. Synthetic official-gate tests are never installation evidence.
- [x] Run focused new tests: `PYTHONPATH=src:. python3 -m pytest -q tests/performance/native_comparison`; require pass, listing external prerequisites/skips explicitly.
- [x] Run required physical smoke: `PYTHONPATH=src:. AMSFORGE_REQUIRE_NATIVE_COMPARISON_V2=1 python3 -m pytest -q tests/integration/test_container_native_comparison_v2.py`; supply documented exact images/builds/control commits and external source environment. If unavailable, preserve the block and do not claim physical integration complete.
- [x] Run practical regressions: `PYTHONPATH=src:. python3 -m pytest -q tests/performance tests/backend/test_prepared_mixed_protocol.py tests/backend/test_prepared_mixed_execution.py tests/backend/test_prepared_worker_identity.py tests/backend/test_project_job_supervisor.py tests/backend/test_native_cp_pll_acceptance.py tests/integration/test_project_supervised_route.py tests/integration/test_cosim_backend_selection.py tests/docs tests/release/test_release_docs.py`; record actual totals/failures and optional-runtime prerequisites. Run `git diff --check` and ensure no external/generated data is staged.
- [x] Commit as `Validate and document the new full comparison harness`.

## Self-review and execution handoff

Coverage: fresh isolated implementation and historical compatibility -> 1, 8, 9;
full input/control capture -> 2; immutable exception-safe verification -> 3, 6;
official prerequisites and freeze -> 4; production routes/identity -> 5;
measurement/failure retention -> 6; sequential journal/no-retry -> 7;
complete independent scientific/resource/performance audit -> 8;
real integration, regressions and documentation -> 9. All five Review Focus
conditions have named tests in their owning tasks.

Recommended execution: Native, implementing tasks in this session sequentially,
then one independent whole-branch review. The tasks share record contracts,
inventory rules and production validation interfaces; early per-task subagent
handoffs add repeated context without enabling safe concurrent implementation.
Subagent-driven execution is available if the owner prefers per-task independent
review. Do not spawn implementers before the owner selects an execution method.

The owner approved this plan and selected Native execution. Required physical smoke is complete: 160/160 development attempts on each launcher after the separately scoped OpenVAF correction. See the 2026-10-23 CP-PLL correction handoff.
Completion delivers the comparison infrastructure and its documented integration
evidence. It does not authorize running the 1,920 official attempts, completing
Task 14 by inference, changing backends, or accepting any historical timings.
