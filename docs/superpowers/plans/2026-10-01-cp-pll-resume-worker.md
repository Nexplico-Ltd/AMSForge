# CP-PLL Reusable Resume Worker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qualify the unchanged CP-PLL workload by measuring worker reuse first, then implementing safe native ownership only if the feasibility gate passes.

**Architecture:** One private adapter worker executes serial synchronous resumes and owns native cleanup. Request completion and caller acknowledgment are separate barriers; terminal cancellation retains native ownership until cleanup is proven. A process-wide session guard prevents reinitialization while an owner is active or quarantined.

**Tech Stack:** Python, threading Condition/Event, monotonic deadlines, ctypes, pytest, pinned ngspice 44.2, Docker and Podman.

**Spec:** `docs/superpowers/specs/2026-10-01-cp-pll-resume-worker-design.md` (approved, committed as `b9f6864`).

## Global Constraints

- Preserve exact rational arrival times, binary64 values, every streamed observation, A2D crossings, sampled-real snapshots, D2A settling and discontinuity notifications, callback ownership, native stop conditions, and command-history release ordering.
- Preserve frontend eligibility, source spans, IR schemas, solver settings, reference data, and all numeric tolerances.
- The frozen gate remains two nominal 10 ps runs and one refined 2 ps run per Docker/Podman launcher, each at 40 us with the 1800 s CLI budget and the nominal 512 MiB parent RSS ceiling.
- The outer 2400 s container allowance does not increase the simulation budget.
- Keep shared native ABI, patches, capabilities, source-provider semantics, coordinator ordering, and compiler semantics unchanged.
- Resume deadlines include startup and submission. Automatic cleanup gets one shared 1 s grace; ordinary close gets its own 1 s deadline.
- Never issue concurrent foreground halt, stop, history-clear, or quit while a synchronous resume is active. Background shared-wrapper behavior stays unchanged.
- No production implementation before Task 1 passes. No merge of an unqualified candidate. Full CDR qualification remains a subsequent task.
- Project documents, comments, and commit messages are English. Diagnostics must distinguish primary simulation failure from secondary cleanup failure.

## Review Focus

- Two adapters or direct shared-wrapper constructors targeting different library paths still contend for one process-wide native session; Task 2 tests admission before initialization.
- A native quit that succeeds but emits a callback error releases proven ownership while preventing output publication; Tasks 2 and 5 test both outcomes.
- A close request between native return and caller sample consumption cannot race history clearing or publish a canceled arrival; Tasks 3 and 4 test the acknowledgment barrier.
- A sink write already in progress when timeout occurs must complete its fence before streams are detached and aborted; Task 4 tests entered and delayed writes.
- Thread startup failure, worker BaseException, or an unrelated condition notification must not strand a waiter or restart its deadline; Tasks 3 and 4 test each failure.

## File Responsibilities

- Ignored `.superpowers/sdd/2026-10-01-cp-pll-resume-worker/`: disposable probe code, subprocess supervisor, measurements, raw traces, and result ledger. Nothing here becomes production code.
- `src/amsforge/backends/ngspice/resume_worker.py`: private request protocol, worker lifecycle, strong-reference quarantine, and cleanup result classification. It does not import the adapter or shared wrapper.
- `src/amsforge/backends/ngspice/shared.py`: process-wide admission, initialization ownership, explicit native-close outcome, and post-quit callback-error checking.
- `src/amsforge/backends/ngspice/cosim_adapter.py`: advance reservation, source/sample semantics, deadlines, cancellation, callback stream fences, and use of the worker.
- `src/amsforge/project_commands.py`: primary-error preservation, guaranteed sink/stage cleanup, and publication barrier.
- Dedicated helper tests plus existing shared, adapter, project CLI, and native lifecycle tests: behavioral verification and explicit teardown.
- `docs/ARCHITECTURE.md`, `docs/COSIM_PROTOCOL.md`, `docs/acceptance/cp-pll-throughput.md`: implemented contracts and measured qualification evidence.

Run commands from the existing isolated `feature/cdr-external-discontinuity` worktree. Read README, PRD, architecture, decisions, the approved spec, and relevant existing tests before implementation. Record the agent task summary before coding. No new dependencies are required.

### Task 1: Measure Feasibility and Enforce the Stop Gate

**Files:** Create `probe.py`, `measure.py`, and results only under `.superpowers/sdd/2026-10-01-cp-pll-resume-worker/`; consult `tests/backend/run_cp_pll_closed_loop.py`, `tests/integration/cp_pll_containers.py`, and `docs/acceptance/cp-pll-throughput.md`.

**Interfaces:** Consumes stable source `61cac28b4e96af86469323955af8f314d7c49e71` and its pinned native libraries. `probe.py --variant baseline|candidate --step-ps 10|2 --horizon-ns 100|500 --output PATH` runs one child. `measure.py --output PATH` supervises the full matrix and produces `readiness.json` with `trace_equal`, `counts_equal`, `one_worker`, `baseline_median_seconds`, `candidate_median_seconds`, and `ready`, indexed by 10 ps and 2 ps. Exit status zero requires readiness at both steps; nonzero retains failed evidence.

- [ ] **Step 1: Create a supervised disposable overlay.** Reuse one thread for serial `command("resume")`; preserve baseline caller-side stop setup, history clearing, and sample consumption. Set the child supervisor timeout to 120 s. A hung child is terminated externally; do not raise into baseline cleanup while native resume is active. Record overlay SHA-256 and all source/native/image identities.
- [ ] **Step 2: Characterize 100 ns at both steps.** Use matching deck/bridge step, original sources and policy, and fresh child processes. Verify worker object reuse and unchanged resume/data callback counts. Retain all five raw traces.
- [ ] **Step 3: Measure three paired 500 ns trials per step.** Alternate baseline/candidate ordering in fresh subprocesses. Record wall/user/system time, parent RSS, counts, worker creation, host load and quotas. Do not overlap owned builds, suites, or simulations.
- [ ] **Step 4: Compute the predeclared decision.** Compare voltages, assignments, sampled-voltages, events, and synchronization byte-for-byte, separately for each step. Calculate medians without discarding slow trials:

```python
for step_ps in (10, 2):
    r = results[step_ps]
    assert r["trace_equal"] and r["counts_equal"] and r["one_worker"]
    assert r["candidate_median_seconds"] < r["baseline_median_seconds"]
    assert r["candidate_median_seconds"] <= 22.5
```

- [ ] **Step 5: Record and review the decision.** Passing all assertions permits Task 2. On failure, retain evidence, report CP-PLL unresolved, and stop this plan before any production changes; do not relax thresholds or substitute another optimization. Commit only the measured narrative in `docs/acceptance/cp-pll-throughput.md`, using `docs: record resume worker feasibility measurements`. A probe pass is not physical qualification.

### Task 2: Establish Shared Native Session Ownership

**Files:** Modify `src/amsforge/backends/ngspice/shared.py`; create the quarantine support portion of `src/amsforge/backends/ngspice/resume_worker.py`; extend `tests/backend/test_ngspice_shared.py` and its teardown fixtures.

**Interfaces:** Shared wrapper retains `load(path, *, callbacks)`, direct constructor, and `close() -> None`. Add read-only `native_closed: bool`. Private helper functions `retain_native_owner(owner: object) -> None` and `release_native_owner(owner: object) -> None` use a locked strong-reference registry; repeated retention/release is idempotent. Shared admission is process-wide, acquired before `ngSpice_Init`, released only after proven native close or failure before native initialization.

- [ ] **Step 1: Write failing admission and close-outcome tests.** Use existing fake native functions and supervised children for irreversible failures. Include these assertions:

```python
# test_second_session_rejected_before_native_init
assert second_native.init_calls == 0
# test_close_callback_error_preserves_native_closed
assert wrapper.native_closed is True
# test_failed_quit_retains_owner_and_blocks_reload
assert wrapper.native_closed is False
assert attempted_reload.init_calls == 0
# test_preinit_failure_releases_admission
assert subsequent_wrapper.native_closed is False
```

Parameterize direct construction versus `load`, same versus different paths, pre-init ABI failure versus post-init callback/source initialization failure. Verify successful close permits reload and repeated close never repeats quit. Every healthy wrapper is closed in teardown.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q tests/backend/test_ngspice_shared.py`.** New tests must fail for missing admission/native-close distinction rather than fixture errors.
- [ ] **Step 3: Implement admission and explicit native-close proof.** Preserve controlled-quit status acceptance and background checks. Inspect post-quit callback errors after marking proven resource release; diagnostic failure still raises. Mark initialization entered before calling `ngSpice_Init`; a failing return may still own native state. Retain partially initialized owners after post-init failure and quarantine if release cannot be proven. Task 3 adds bounded cleanup before production integration. Never retry a failed quit automatically.
- [ ] **Step 4: Run the shared suite and existing storage/discontinuity unit suites.** Expected: all applicable host tests pass; no artificial registry reset hides leaked healthy fixtures. Post-init failure cleanup deadline coverage is completed in Task 3.
- [ ] **Step 5: Commit tested shared ownership changes.** Stage only helper/shared/tests; use `fix: track shared ngspice session ownership`.

### Task 3: Implement the Worker Request and Cleanup Protocol

**Files:** Complete `src/amsforge/backends/ngspice/resume_worker.py`; create `tests/backend/test_ngspice_resume_worker.py`; finish post-init failure cleanup wiring in `shared.py` and its tests.

**Interfaces:**
- `ResumeRequest` is an opaque request token with read-only monotonically increasing `request_id: int`.
- `ResumeWorker(*, resume: Callable[[], None], close_native: Callable[[], None], native_closed: Callable[[], bool], owner: object)` keeps the complete owner alive and lazily creates one primary thread.
- `submit(*, deadline: float) -> ResumeRequest`, `wait(request: ResumeRequest, *, deadline: float) -> None`, and `acknowledge(request: ResumeRequest) -> None` implement submission, matching completion/error delivery, and caller ownership release.
- `abort(*, deadline: float) -> None` latches terminal cancellation and schedules cleanup; `close(*, deadline: float) -> None` requests orderly cleanup. They raise `TimeoutError` for pending cleanup or propagate stored cleanup failure; repeated calls do not extend an existing cleanup deadline or retry quit.
- Read-only `state: str` reports the spec lifecycle; `thread: threading.Thread | None` allows private test inspection. `Closed` requires native release and actual thread termination.

- [ ] **Step 1: Write failing Event-controlled worker tests.** Assert actual thread object reuse and these boundaries:

```python
# test_worker_reuses_object_and_serializes_native_calls
assert worker.thread is first_thread
assert max_native_concurrency == 1
# test_cleanup_waits_for_caller_acknowledgment
assert native_returned.is_set() and not quit_entered.is_set()
# test_pending_close_retains_owner_until_native_returns
assert owner_weakref() is not None
assert worker.state == "Cleanup pending"
# test_previous_result_and_spurious_notification_do_not_complete_request
assert not later_wait_finished.is_set()
```

Also test canceled-before-start requests, lazy close without resume, thread-start failure, resume `BaseException`, close callback error with proven native release, stored failed quit, and post-init cleanup-only operation. Control scheduling with Events/Conditions; always release blockers and join healthy threads in `finally`. Run failed-quit/GC retention tests in supervised children.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q tests/backend/test_ngspice_resume_worker.py tests/backend/test_ngspice_shared.py`.** Confirm each new protocol test fails for absent behavior.
- [ ] **Step 3: Implement the request protocol.** Keep one request slot, unique result storage, and one condition lock that is never held during native calls or joins. Worker catches `BaseException`, completes its request, then waits for acknowledgment. Cancellation is irreversible; cleanup waits for native return plus acknowledgment. Use absolute monotonic remaining-time waits, strong quarantine while cleanup is pending/failed, and the stored native-close outcome to release admission. A cleanup-only worker handles post-init constructor failure without accepting resumes.
- [ ] **Step 4: Run both suites.** Expected: no stranded waiters; at most one quit; healthy owner references and session admission released only after successful cleanup. Check thread termination separately from native-close completion.
- [ ] **Step 5: Commit helper and constructor cleanup.** Use `feat: add serialized ngspice resume worker`.

### Task 4: Integrate Adapter Semantics and Abort Fences

**Files:** Modify `src/amsforge/backends/ngspice/cosim_adapter.py`; extend `tests/backend/test_ngspice_cosim_adapter.py` and healthy teardown fixtures. Preserve existing endpoint, crossing, sampled-real, and discontinuity tests.

**Interfaces:** Consume Task 3 worker interfaces. Public `advance(limit: Fraction) -> AnalogArrival`, `apply_updates(time: Fraction, updates: tuple[D2AUpdate, ...]) -> None`, `reevaluate(time: Fraction) -> AnalogArrival`, and `close() -> None` remain. Close now reports pending/failed cleanup instead of silently claiming success. Capture one resume deadline before worker startup/submission, one automatic cleanup deadline on failure, and one ordinary close deadline.

- [ ] **Step 1: Write failing integration tests.** Include blocked foreground callback, overlapping advance/update/reevaluation rejection, cancellation between native return and sample consumption, and these assertions. Reset the fake command recorder immediately before entering the blocked resume, so setup commands are excluded:

```python
# test_foreground_timeout_never_issues_concurrent_native_commands
assert blocked_native.commands == ["resume"]
assert not arrival_accepted.is_set()
# test_timeout_preserves_source_values_and_limit_until_native_return
assert adapter._source_values == active_sources
assert adapter._sync_limit == active_limit
# test_abort_fences_entered_write_and_suppresses_late_messages
assert sink.records == records_at_detachment
# test_orderly_close_preserves_quit_callback_messages
assert "quit callback" in message_records
```

Verify timeout before start and during callback, late successful return remains terminal, history error still acknowledges ownership, initialized-without-advance close, initialization failure, repeated close, and GC callback/provider retention. Test worker startup consumes the existing resume budget, spurious wakes do not reset it, and timeout cleanup/finally/repeated close share the original 1 s grace. Use deterministic gates rather than slow arbitrary sleeps.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q tests/backend/test_ngspice_cosim_adapter.py`.** New unsafe-cleanup tests must fail on the baseline behavior.
- [ ] **Step 3: Replace per-resume thread creation with Task 3 worker use.** Reserve the whole advance before source comparison/stops through sample consumption and arrival capture; acknowledge in `finally`. Guard state-changing public operations against overlap without terminalizing the active request. Separate callback sink locks from lifecycle locks. On abort, latch terminal, fence entered writes, detach sinks, preserve active provider/sync state until native return, and request deferred close. Orderly close retains quit callback records until native cleanup. Wrap primary failures as existing `CosimError` with cleanup diagnostics.
- [ ] **Step 4: Run adapter/shared/helper tests and `tests/runtime`.** Expected: existing exact Fraction endpoints and neighboring doubles, A2D crossings, sampled-real holds, discontinuity order, and full stream content remain unchanged; no native/history call occurs before its ownership barrier.
- [ ] **Step 5: Update architecture and co-simulation protocol lifecycle descriptions; commit.** Use `fix: preserve adapter ownership through resume cancellation`.

### Task 5: Prevent Publication After Cleanup Failure

**Files:** Modify `src/amsforge/project_commands.py`; extend `tests/integration/test_project_cli.py`.

**Interfaces:** Keep `run_project_simulation(...)` signature and output schema. Consume adapter `close() -> None` as a required success barrier; failure must preserve the primary exception, include secondary cleanup diagnostics, abort every sink, and remove the private stage.

- [ ] **Step 1: Write failing project tests for timeout plus pending close, sole close failure, native-close callback error, and one sink abort failure.** Use fake adapters/sinks and these assertions:

```python
assert not output.exists()
assert not list(output.parent.glob(f".{output.name}.amsforge-*"))
assert all(sink.abort_attempted for sink in sinks)
assert "primary simulation failure" in diagnostic
assert "cleanup pending" in diagnostic
```

The sole-close-error case asserts that error instead of requiring a fabricated primary error. An existing output sentinel must remain unchanged. Proven `native_closed=True` with callback error must still publish nothing.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q tests/integration/test_project_cli.py`.** Confirm new failure-cleanup tests fail before changing orchestration.
- [ ] **Step 3: Implement failure-preserving cleanup.** Do not finish or publish streams before successful adapter close. Ensure all aborts and stage removal are attempted even if close/another abort raises. Preserve original exception identity/cause when present and attach secondary diagnostics; propagate sole close failure directly. Do not automatically retry native quit.
- [ ] **Step 4: Run project CLI plus the helper/shared/adapter suites.** Expected: every failure publishes nothing, existing output is preserved, successful artifacts/schema remain unchanged.
- [ ] **Step 5: Commit.** Use `fix: block project publication after native cleanup failure`.

### Task 6: Verify Native Lifecycle and Frozen Qualification

**Files:** Extend `tests/backend/run_ngspice_discontinuity_lifecycle.py` and `tests/integration/test_container_ngspice_discontinuity.py`; update `docs/acceptance/cp-pll-throughput.md`. Consult existing storage/native probes and the unchanged CP-PLL container gate.

**Interfaces:** Keep the lifecycle probe's output path and `--library` arguments; add deterministic blocked-foreground timeout, release, deferred close, and same-process reload checks to its result evidence. The existing container test must require the new assertions for both launchers, rather than add optional skips.

- [ ] **Step 1: Add the native lifecycle probe and assertions.** Require blocked callback entered, primary timeout reported, no quit while blocked, late data/messages suppressed, successful deferred cleanup after controlled release, worker terminated, and same-process reload succeeded. Test actual pinned C callbacks and release all gates in `finally`. Retain existing background, RC/phase, storage, and history restoration assertions. Add a separate `foreground_cleanup` evidence object so the four existing lifecycle cases stay intact. Commit the probe and assertions as `test: verify foreground ngspice cleanup barriers`; container preparation requires clean committed source.
- [ ] **Step 2: Run required native lifecycle/storage gates in both pinned launchers.** Use `env PYTHONPATH=src:. AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 pytest -q -s tests/integration/test_container_ngspice_discontinuity.py tests/integration/test_container_ngspice_storage.py`. Expected: no missing-launcher skip, all applicable mandatory native checks pass. Commit any tested correction before rerunning clean-image probes.
- [ ] **Step 3: Run `env PYTHONPATH=src:. pytest -q`.** Record actual passed/skipped counts and reasons. Obtain independent whole-branch review and resolve Critical/Important findings with focused tests. Do not rerun unrelated expensive checks unless a change or unresolved concern justifies it.
- [ ] **Step 4: Repeat Task 1 paired trace/count/performance checks against production code.** Require the same 10 ps and 2 ps median criteria, one worker, and all five byte-identical traces. On failure stop before the frozen gate and report unresolved qualification.
- [ ] **Step 5: Commit reviewed code/probe/docs, then run the unchanged clean-image gate.** Ensure source status is clean and record source/native/image digests. Run:

```bash
env PYTHONPATH=src:. AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 pytest -q -s tests/integration/test_container_cp_pll_closed_loop.py tests/integration/test_container_ngspice_discontinuity.py tests/integration/test_container_ngspice_storage.py
```

Do not overlap owned simulations. Require all six CP-PLL executions, lock/reference correlation, nominal repeat hashes, nominal/refined comparisons, and cross-launcher canonical equality under frozen budgets. A launcher that stops after nominal-1 timeout is a failure, not partial acceptance.
- [ ] **Step 6: Commit the evidence record and report actual status.** Use `docs: record resume worker qualification results`. Include code/test results, limitations, documentation changes, and suggested next task. If any gate fails, retain evidence and explicitly leave CP-PLL unresolved; do not merge. If all pass, report qualified behavior and await any integration instruction.

## Self-Review and Handoff

Spec coverage: feasibility and alternatives map to Task 1; session/native-close ownership to Tasks 2-3; successful order, deadlines, cancellation and streams to Tasks 3-4; publication to Task 5; pinned-native and frozen acceptance to Task 6. All five Review Focus conditions have explicit tests. Signatures above are private except the existing public interfaces and the new shared-wrapper `native_closed` property.

Tasks are sequential because they share native ownership interfaces. Recommend native execution in this session with one independent whole-branch review; it avoids repeated implementation context while retaining review before qualification. The written plan needs user review and execution-method selection before Task 1 begins. This document records a plan, not a measured worker benefit or authorization to skip its stop gates.
