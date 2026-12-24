# CP-PLL Supervised Mixed-Project Execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run mixed projects in a supervised process with one explicit ngspice OpenMP thread, safe foreground timeout handling, and parent-owned atomic publication.

**Architecture:** The public project command captures immutable inputs and supervises one complete DES/ngspice worker. The worker alone performs calling-thread native resumes and writes a private result; the parent validates it and publishes it after successful exit. The ordinary adapter and legacy single-source mixed command retain their current execution mode.

**Tech Stack:** Python 3.11+, `subprocess`, POSIX process groups, `/proc` resource evidence on Linux, ctypes ngspice 44.2 shared API, pytest, pinned Docker and Podman images.

**Spec:** [Approved production design](../specs/2026-10-03-cp-pll-production-process-ownership-design.md).

## Global Constraints

- Implement only the mixed-project `simulate` path. Event-only projects, legacy single-source mixed simulation and programmatic adapters keep their current execution mode.
- Preserve source bytes/paths, deterministic frontend and AMS-IR semantics, exact rational arrivals, A2D/D2A ordering, accepted rows, discontinuity notification, solver settings, observations and all frozen inputs.
- The worker owns DES and ngspice together. No per-arrival IPC, new native ABI or public unsafe-direct-resume option.
- Configure `set num_threads=1` after ngspice initialization and before OSDI/circuit load; require native `set` readback of exactly one `num_threads=1` value. Record command, readback, library digest and environment separately.
- The existing positive bridge `wall_timeout_seconds` is the whole mixed-project deadline. Reserve `min(5 seconds, 10% of budget)` for termination/reaping/publication; never extend the 1800 s CP-PLL budget.
- No result is published on deadline, child/descendant failure, malformed output, missing evidence or concurrent destination creation. Parent owns the final no-replace rename.
- For nominal CP-PLL, combined concurrent parent, worker and descendant RSS must be at most 512 MiB. Retain separate process and cgroup resource evidence.
- The unchanged physical gate is two 10 ps nominal and one 2 ps convergence 40 us run per Docker and Podman launcher, each within 1800 s. Do not alter reference data, tolerances, maximum step, horizons or numerical budgets.
- The new four-core host cannot be compared directly with the old host's 22.5 s / 500 ns diagnostic threshold. Short trials establish local semantics and relative behavior only.
- Put a failing test before each product change. Commit each independently reviewable task in English; leave raw probes and container artifacts ignored.

## Review Focus

1. A source file or symlink changes after capture: the worker must use the captured bytes and retain the original path in diagnostics (Task 1).
2. Native `set` returns success but readback is absent, duplicate or not `1`: fail before circuit load (Task 2).
3. A child exits zero at the exact deadline with a complete result: fail without final publication (Tasks 4 and 5).
4. A direct child exits zero while an OpenVAF descendant remains: terminate and reap the group; fail without publication (Task 4).
5. Another process creates the final destination during validation: preserve it and fail without overwriting or publishing partial output (Task 5).

## File responsibilities

- `src/amsforge/project_job_protocol.py`: versioned captured-input descriptor, byte checks and original-path reconstruction. No subprocess or native control.
- `src/amsforge/backends/ngspice/supervised_adapter.py`: one-thread native policy and calling-thread resume, restricted to a supervised worker.
- `src/amsforge/project_job_worker.py`: internal child entry point, complete project execution and terminal worker record.
- `src/amsforge/project_job_supervisor.py`: process session, monotonic deadline, signals, reaping and resource sampling. No compiler semantics.
- `src/amsforge/project_job_publish.py`: worker-result validation and final atomic publication. No worker launch.
- `src/amsforge/project_commands.py`: route mixed projects through the supervisor and preserve event-only behavior; keep the current in-process body as the worker's reusable execution function.
- `src/amsforge/verification/inputs.py` and `result.py`: validate and carry new thread/supervision evidence without changing legacy-run interpretation.

## Task 1: Captured input protocol

**Files:** Create `src/amsforge/project_job_protocol.py` and `tests/backend/test_project_job_protocol.py`; inspect `src/amsforge/project.py` and `tests/frontend/test_project_inputs.py` before editing.

**Interfaces:** `capture_job(input: ProjectInput, config_bytes: bytes, deck_bytes: bytes, policy_bytes: bytes | None, solver_profile_bytes: bytes | None, until_tick: int, output: Path, nonce: str) -> CapturedProjectJob`; `write_job_bundle(stage: Path, job: CapturedProjectJob) -> Path`; `read_job_bundle(descriptor: Path) -> CapturedProjectJob`. The descriptor uses schema `1.0`, SHA-256 for every stored byte stream, original resolved paths, top, horizon, output identity and nonce. Reject duplicate/unknown fields and path escape.

- [ ] **Step 1: Write failing tests** for round-trip byte/path identity, source mutation or symlink retargeting after capture, changed bundle byte, duplicate source descriptor, missing input and path escape. Assert reconstructed source spans use original paths and failures occur before worker execution.
- [ ] **Step 2: Run RED:** `python3 -m pytest tests/backend/test_project_job_protocol.py -q`; require failures for missing protocol behavior, not fixture errors.
- [ ] **Step 3: Implement** the three interfaces above. Build `ProjectInput` from captured `CapturedSource` bytes rather than calling `load_project` inside the worker. Store inputs under the parent-owned private directory and verify hashes before reconstruction.
- [ ] **Step 4: Run GREEN:** `python3 -m pytest tests/backend/test_project_job_protocol.py tests/frontend/test_project_inputs.py -q`; require zero failures.
- [ ] **Step 5: Commit** protocol and tests with an English message.

## Task 2: Explicit native thread policy and supervised adapter

**Files:** Create `src/amsforge/backends/ngspice/supervised_adapter.py` and `tests/backend/test_ngspice_supervised_adapter.py`; modify `src/amsforge/backends/ngspice/cosim_adapter.py` only to add a native-setup hook immediately after `_make_library()` and before OSDI/circuit load. Inspect `tests/backend/test_ngspice_cosim_adapter.py` and `test_ngspice_shared.py` first.

**Interfaces:** `set_single_thread_policy(library: NgspiceSharedLibrary, library_sha256: str) -> dict[str, object]` returns schema `1.0`, command, requested `1`, observed `1`, setup phase and digest. `SupervisedNgspiceAdapter(NgspiceAnalogAdapter)` requires a valid supervisor pipe file descriptor, overrides the setup hook and `_resume_until_stopped`, and exposes `thread_policy_evidence`. The ordinary adapter default remains threaded.

- [ ] **Step 1: Write failing tests** for exact command/readback order before `osdi` and circuit load; absent/duplicate/wrong readback; calling-thread identity; normal-return history release; command/callback failure skipping unsafe release; rejection without a supervisor pipe. Retain a regression that ordinary adapter advances through its existing thread path.
- [ ] **Step 2: Run RED:** `python3 -m pytest tests/backend/test_ngspice_supervised_adapter.py -q`; require the intended missing-behavior failures.
- [ ] **Step 3: Implement** `set_single_thread_policy`, the default no-op setup hook and supervised subclass. Parse the pinned `command_messages('set')` response strictly; do not infer success from `OMP_NUM_THREADS`.
- [ ] **Step 4: Run GREEN:** `python3 -m pytest tests/backend/test_ngspice_supervised_adapter.py tests/backend/test_ngspice_cosim_adapter.py tests/backend/test_ngspice_shared.py -q`; require zero failures.
- [ ] **Step 5: Commit** this backend-only behavior and tests.

## Task 3: Internal worker and complete private result

**Files:** Create `src/amsforge/project_job_worker.py` and `tests/backend/test_project_job_worker.py`; modify `src/amsforge/project_commands.py` to expose `_run_project_simulation_in_process(..., adapter_factory=NgspiceAnalogAdapter)` while preserving its current event-only and mixed execution body. Task 6 adds the public route.

**Interfaces:** `run_job_worker(descriptor: Path, private_result: Path, record: Path, supervisor_fd: int) -> int` loads Task 1's bundle, parses its captured bridge bytes, calls the in-process executor with Task 2's supervised adapter, and writes a schema `1.0` terminal record with nonce, input digests, a SHA-256 map of every result file and success only after native close and all traces finish. The installed module entry point uses fixed positional arguments and does not accept a public output path.

- [ ] **Step 1: Write failing tests** for captured input use after original files change, original-path diagnostics, one complete private result, worker record ordering, callback failure, corrupt descriptor and missing supervisor pipe. Assert no terminal success record or result on failures.
- [ ] **Step 2: Run RED:** `python3 -m pytest tests/backend/test_project_job_worker.py -q`.
- [ ] **Step 3: Implement** the worker and narrow executor injection. Keep current `run_project_simulation` behavior until Task 6 routes mixed projects; avoid duplicating compiler or coordinator logic.
- [ ] **Step 4: Run GREEN:** `python3 -m pytest tests/backend/test_project_job_worker.py tests/integration/test_project_cli.py tests/backend/test_ngspice_supervised_adapter.py -q`; require zero failures.
- [ ] **Step 5: Commit** the worker and tests.

## Task 4: Supervisor lifetime, deadline and resource evidence

**Files:** Create `src/amsforge/project_job_supervisor.py`, `tests/backend/test_project_job_supervisor.py` and a small fake-worker fixture in `tests/backend/fixtures/`; inspect `tests/backend/test_mixed_simulate.py` and `tests/integration/test_container_cp_pll_closed_loop.py` first.

**Interfaces:** `supervise_job(command: tuple[str, ...], private_dir: Path, deadline_monotonic: float, cleanup_reserve_seconds: float) -> WorkerOutcome` starts one session, passes the supervisor pipe, samples `/proc` RSS/CPU for parent and process-group members, and returns `exit_code`, `deadline_expired`, `descendants_reaped`, `deadline_monotonic`, `wall_seconds`, and separate parent, worker and combined RSS/CPU peaks. `WorkerOutcome` never means publishable by itself. The public route computes the absolute deadline at the start of input capture and passes the reserve from Global Constraints.

- [ ] **Step 1: Write failing tests** using real child processes for normal exit, non-returning native-like call, SIGTERM-resistant descendant, child-zero-with-live-descendant, parent SIGINT/SIGTERM, launch failure and an exact-deadline zero exit. Assert termination/reaping before private cleanup and no native cleanup call on active foreground work.
- [ ] **Step 2: Run RED:** `python3 -m pytest tests/backend/test_project_job_supervisor.py -q`.
- [ ] **Step 3: Implement** process-session ownership, bounded TERM/KILL escalation, reaping and a 20 ms or faster resource sampler. The parent must never use `shell=True`; output and error streams stay bounded and retained privately. On platforms without required process-group and `/proc` support, fail explicitly for this Linux-only mode.
- [ ] **Step 4: Run GREEN:** `python3 -m pytest tests/backend/test_project_job_supervisor.py -q`; repeat its deadline-race case and require zero failures and no surviving fixture processes.
- [ ] **Step 5: Commit** the supervisor and tests.

## Task 5: Validate and publish the worker result

**Files:** Create `src/amsforge/project_job_publish.py` and `tests/backend/test_project_job_publish.py`; reuse `src/amsforge/backends/ngspice/publish.py` for the final no-replace rename.

**Interfaces:** `validate_worker_result(job: CapturedProjectJob, outcome: WorkerOutcome, result: Path, record: Path) -> dict[str, object]` verifies nonce, exit, deadline, descendants, file types, hashes, manifest status/horizon and native capability/thread evidence. `publish_worker_result(result: Path, output: Path, *, deadline: float, clock: Callable[[], float] = time.monotonic) -> None` rechecks time and atomically renames the validated result to a new destination.

- [ ] **Step 1: Write failing tests** for every malformed worker record, wrong digest, partial manifest, missing trace, symlink, stale nonce, nonzero exit, live descendant, exact-deadline completion and a destination created during validation. Assert no failure replaces or creates final output.
- [ ] **Step 2: Run RED:** `python3 -m pytest tests/backend/test_project_job_publish.py -q`.
- [ ] **Step 3: Implement** structural/provenance validation and the last-moment deadline check; use `_publish_new_directory` without a copy fallback. Keep private stage cleanup in the parent orchestration, after Task 4 confirms reaping.
- [ ] **Step 4: Run GREEN:** `python3 -m pytest tests/backend/test_project_job_publish.py tests/backend/test_mixed_simulate.py -q`; require zero failures.
- [ ] **Step 5: Commit** publication validation and tests.

## Task 6: Public mixed-project route and verification provenance

**Files:** Modify `src/amsforge/project_commands.py`, `src/amsforge/verification/inputs.py`, `src/amsforge/verification/result.py`, `src/amsforge/verification/report.py`, `tests/backend/run_cp_pll_closed_loop.py`, `README.md` and `docs/COSIM_PROTOCOL.md`; update `tests/integration/test_project_cli.py`, `tests/integration/test_mixed_cli.py`, `tests/integration/test_container_cp_pll_closed_loop.py`, `tests/verification/test_inputs.py`, `tests/verification/test_result.py` and `tests/verification/test_report.py`.

**Interfaces:** `run_project_simulation(...)` routes mixed jobs through Tasks 1/4/5 and the Task 3 worker while keeping event-only execution in process. Completed manifests include `ngspice_thread_policy` and `execution_supervision` schema `1.0` blocks. The offline verifier validates present blocks against library/input evidence and renders them; legacy absence is `not recorded`.

- [ ] **Step 1: Write failing CLI/verification tests** for mixed worker selection, unchanged event-only path, original-path diagnostics, whole-job deadline, cancellation, published provenance, legacy report support and the nominal combined-RSS check in the CP-PLL runner/integration assertion. Confirm a non-project mixed command does not silently switch modes.
- [ ] **Step 2: Run RED:** `python3 -m pytest tests/integration/test_project_cli.py tests/verification/test_inputs.py tests/verification/test_result.py tests/verification/test_report.py -q`; require expected missing-route/evidence failures.
- [ ] **Step 3: Implement** the route, manifest blocks, verifier and public documentation. The parent begins its monotonic clock at input capture and never calls the native adapter. Preserve existing CLI error classes and clean-output semantics.
- [ ] **Step 4: Run GREEN:** `python3 -m pytest tests/integration/test_project_cli.py tests/integration/test_mixed_cli.py tests/verification tests/backend/test_project_job_protocol.py tests/backend/test_project_job_worker.py tests/backend/test_project_job_supervisor.py tests/backend/test_project_job_publish.py tests/backend/test_ngspice_supervised_adapter.py -q` and `python3 -m pytest tests/integration/test_container_cp_pll_closed_loop.py -k 'not nominal_closed_loop' -q`; require zero failures. Then run `PYTHONPATH=src:. python3 -m pytest tests --ignore=tests/integration/test_container_cp_pll_closed_loop.py --ignore=tests/integration/test_container_cp_pll_blocks.py --ignore=tests/integration/test_container_mixed_cli.py --ignore=tests/integration/test_container_ngspice_cosim.py --ignore=tests/integration/test_container_ngspice_discontinuity.py --ignore=tests/integration/test_container_ngspice_storage.py --ignore=tests/integration/test_cdr_physical.py -q` and record exact pass/skip counts and elapsed time. Task 7 owns the excluded physical gates.
- [ ] **Step 5: Commit** route, provenance, documentation and tests.

## Task 7: Physical comparison and unchanged acceptance gates

**Files:** Update `docs/acceptance/cp-pll-throughput.md`, `docs/acceptance/cdr-external-discontinuity.md` only for measured new evidence, and `docs/DEVELOPMENT_HANDOFF.md`. Keep raw logs in an ignored `.superpowers/sdd/` directory with exact commands, image/native digests, source snapshot and input hashes.

**Interfaces:** No new product API. Qualification consumes the committed candidate from Tasks 1-6. Every physical run uses a clean committed image and preserves frozen inputs and numerical budgets.

- [ ] **Step 1: Run focused physical gates** for RC/phase/discontinuity lifecycle and short CP-PLL 100 ns 10 ps/2 ps and CDR cases. Independently compare exact arrival/trace hashes, native counts, source notifications, thread evidence and parent/worker resource accounting against retained valid evidence. Stop on semantic divergence.
- [ ] **Step 2: Measure paired local 500 ns runs** on the four-core host without simultaneous heavy work, keeping all trials and raw resources. Report relative behavior; do not apply the old-host 22.5 s threshold to this host or infer 40 us readiness from 500 ns.
- [ ] **Step 3: Run the complete physical gate** using the clean committed candidate: `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_cp_pll_closed_loop.py -q` (two nominal and one convergence run per launcher). Require all frozen lock, correlation, deterministic-trace, 1800 s and combined 512 MiB checks. Preserve every failed stage and do not replace it with a rerun.
- [ ] **Step 4: Run CDR and full regression gates** under the documented required-container environment when CP-PLL passes. Record existing CDR Vctrl/correlation failures separately; do not call them fixed by process supervision.
- [ ] **Step 5: Record actual identities, commands, measurements, pass/fail and limitations** in English acceptance/handoff docs. Run `git diff --check` and focused docs/policy tests, then commit only reviewable documentation. Do not claim v0.4 acceptance until every PRD metric passes.

## Execution handoff

Tasks 1-6 have sequential shared interfaces, so execute inline in an isolated
worktree and review each committed task before moving on. Task 7 is a separate
physical gate and may stop on a slower-host resource failure without weakening
the requirements. The implementation method will be selected after user review
of this plan.
