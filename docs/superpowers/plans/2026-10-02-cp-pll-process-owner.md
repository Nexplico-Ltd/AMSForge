# CP-PLL Process Ownership Diagnostic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Determine whether executing every synchronous resume on the complete-job owner's calling thread preserves CP-PLL semantics and meets the unchanged throughput readiness gate.

**Architecture:** A fresh externally supervised child owns both DES and ngspice. Both arms use the retained cache/batch probe; baseline resumes use a fresh thread and join, while candidate resumes execute directly without per-arrival IPC. This plan implements only disposable diagnostic code and its evidence checks.

**Tech Stack:** Python 3.12.3, threading, subprocess, ctypes, pytest, the retained C helper, pinned ngspice 44.2, Docker; no new dependencies.

**Spec:** [Approved process ownership feasibility design](../specs/2026-10-02-cp-pll-process-owner-design.md), originally committed as `c80b545`, approved on 2026-10-02.

## Execution result on 2026-10-02

Completed all five diagnostic tasks. Post-review host verification passed 259
cases; pinned-image verification passed 184. One Important readiness-latch
finding was reproduced and corrected before freezing the 22-file measured
source snapshot. All 16 children completed and the raw audit found zero
semantic errors. Product/runtime sources and retained prior evidence stayed
unchanged.

The 500 ns candidate medians were 15.205796 s at 10 ps and 23.658601 s at 2 ps.
Only 10 ps passed the unchanged 22.5 s gate; aggregate readiness is false.
Candidate process CPU substantially exceeded elapsed time, so the wall savings
cannot be attributed solely to removing resume thread overhead. No trial was
replaced and no production advancement or full qualification was attempted.
See the [recorded diagnostic result](../../acceptance/cp-pll-throughput.md#calling-thread-process-ownership-probe-on-2026-10-02)
for paired times, resource evidence, provenance and outstanding work.

## Global Constraints

- The required physical gate remains two nominal 10 ps runs and one refined 2 ps run per Docker/Podman launcher, each at 40 us and 1800 s.
- Retain the nominal 512 MiB parent Python RSS ceiling.
- The diagnostic threshold remains 22.5 s at 500 ns for both steps.
- The outer supervisor retains an external 120 s limit per diagnostic child.
- The owned buffer stays at or below 1 MiB.
- Preserve frozen sources, references, solver settings, tolerances, accepted rows, exact arrivals, source settling/notification, stop conditions, row locks, TraceSink encoding and history-release ordering.
- Change only resume dispatch. Both arms enable the existing source/layout cache and corrected batch replay. No native rebuild, new cache, serializer or control API.
- Native data/vsrc/isrc/sync/init/resume counts and five trace streams must match. Baseline Python resume-thread count equals resumes; candidate count is zero.
- A stuck child is killed/reaped externally. Never call halt, history-clear, quit or bridge destruction concurrently with its active foreground call.
- Do not modify product source/tests, previous probes or previous evidence. Nothing in the ignored probe directory is committed or promoted to production.
- Do not overlap speed trials with owned builds, tests, simulations or reviewers running heavy verification. No profiler in speed trials; keep every trial.
- Failed semantic/lifetime checks stop measurement; failed speed readiness stops advancement. No full qualification or production implementation in this plan.
- Project documents, code comments and commit messages are English.

## Review Focus

- Exact rational endpoints and neighboring binary64 callbacks must retain distinct identities when replay moves to the caller; Task 1 exercises ordinary-adapter advance.
- A replay/callback failure after native return must propagate and skip history release; Task 1 exercises the real bridge error latch and terminal adapter behavior.
- Baseline thread startup failure must propagate without history release or successful arrival; Task 1 injects a failing Thread.start.
- A child finishing immediately after timeout must remain failed even if wait returns zero and a completed manifest exists; Task 2 pins this deadline race.
- A candidate claiming zero created threads while recording worker-thread execution must be rejected; Task 3 checks actual execution ledgers rather than the arm label alone.

## File Responsibilities and Frozen Identities

Use the existing worktree `<amsforge-checkout>/.worktrees/cdr-external-discontinuity`, branch `feature/cdr-external-discontinuity`. Before code, read README, PRD, architecture, decisions, COSIM_PROTOCOL, the approved spec and relevant tests; record the AGENTS task summary. Confirm product/runtime paths still match `61cac28b4e96af86469323955af8f314d7c49e71`.

New ignored workspace: `.superpowers/sdd/2026-10-02-cp-pll-process-owner/`. For commands below set `PROBE_DIR` to this relative path and `PRIOR_DIR` to `.superpowers/sdd/2026-10-02-cp-pll-batch-replay` in the worktree shell.

- Copy handwritten `.py`, `.c`, `.h` files from the prior workspace; do not copy prior logs, results, caches, launch ledgers, review records or measurement snapshots. Create a new README describing this probe and its audit command.
- Copy only `results/libprobe.so` and `results/libprobe.build.json` into the new results directory. Preserve the original build and binary bytes.
- New `resume_dispatch.py`: one serial resume operation, baseline/candidate dispatch and aggregate execution-thread evidence.
- New `test_dispatch.py`: caller/worker identity, errors, ordinary-adapter ordering and thread startup tests.
- Modify copied `overlay.py` and `run_child.py`: dispatch integration, common cache/batch settings and recorded arm identity.
- Modify copied `measure.py`; new `test_supervision.py` and `hang_child.py`: bounded child lifetime and retained failure evidence.
- Modify copied `verify.py`, `test_evidence.py`, `audit.py`: arm-specific thread evidence, per-child prior comparisons and raw median audit.
- Inherited bridge/cache/replay/overlay tests remain the preservation suite; adjust integration fixtures only for the new common replay/dispatch contract.
- New `progress.md`, `container-command.txt`, immutable `measurement-source/` and `results/`: local execution checkpoints and raw evidence, all ignored.
- Update only tracked `docs/acceptance/cp-pll-throughput.md` and this plan to record final results/progress. Do not force-add diagnostic artifacts.

The Docker image is `localhost/amsforge-cp-pll-ci:docker-61cac28b4e96`, ID `sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc`. Native digest is `a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e`; helper digest is `fbf03472c9186d44824196fb3ffb4bc50fa29807d16e25be3d6c73f7d650f0aa`.

The retained header is `.superpowers/sdd/2026-10-01-cdr-external-discontinuity/source/src/include/ngspice/sharedspice.h`, digest `28f2737f80da4d27e8ac63f15bc1680782637e9ecdb1034d6b8124a91ee75b8b`. Keep compiler flags `-std=c11 -O2 -fPIC -shared -fno-fast-math -ffp-contract=off`. Confirm copied C/H, bridge.py, cached_bridge.py and replay_batch.py are byte-identical to the prior measured source; do not recompile the retained helper.

### Task 1: Implement Calling-Thread Resume Dispatch with Preservation Tests

**Files:** Create `resume_dispatch.py`, `test_dispatch.py`, `README.md` and `progress.md` in the new probe; modify copied `overlay.py`, `run_child.py` and integration fixtures in `test_overlay.py`. Read `cosim_adapter.py:495-594` and inherited lifecycle tests.

**Interfaces:** `execute_resume(adapter, *, direct: bool, counts: dict[str, int], dispatch: dict[str, int]) -> None`. `counts` is the existing numerical ledger including resumes/threads. `dispatch` has exactly `caller_resumes`, `worker_resumes`, `history_releases`; initialize all to zero per child. Record caller/worker execution using actual thread identity inside the resume operation, not the selected variant. `overlay.DIRECT_RESUME` selects dispatch; `overlay.DISPATCH_COUNTS` supplies the aggregate ledger. `run_child.py` records it as `resources.json["dispatch"]`.

- [x] **Step 1: Create the fresh copy and identity checkpoint.** Verify the five retained native/cache/replay source files and helper/build record bytes, record hashes in progress.md, create the current README, and leave the prior workspace untouched. Do not launch simulations.
- [x] **Step 2: Write failing tests.** Assert direct mode calls resume then history-clear on `threading.get_ident()` of the caller, creates no Thread, and produces resumes=1, threads=0, caller_resumes=1, worker_resumes=0, history_releases=1. Assert baseline mode resumes on another thread, joins before caller history-clear and records threads=1, caller_resumes=0, worker_resumes=1. Add `test_resume_error_skips_history`, `test_callback_error_is_terminal` and `test_thread_start_failure_skips_history`; check the original exception, no history-clear, and no subsequent adapter advance after terminal failure. Use inherited ordinary lifecycle helpers to check active Fraction endpoint during row replay, cleared endpoint before consumption, accepted-arrival order and a distinct nextafter neighbor.

```python
def test_direct_resume_uses_caller(monkeypatch):
    import threading
    from types import SimpleNamespace
    from resume_dispatch import execute_resume
    def forbidden_thread(*args, **kwargs):
        raise AssertionError('direct dispatch created a thread')
    monkeypatch.setattr(threading, 'Thread', forbidden_thread)
    calls = []
    library = SimpleNamespace(
        command=lambda text: calls.append((text, threading.get_ident())),
        clear_command_history=lambda: calls.append(('clear', threading.get_ident())),
    )
    counts = {'resumes': 0, 'threads': 0}
    dispatch = {'caller_resumes': 0, 'worker_resumes': 0, 'history_releases': 0}
    execute_resume(SimpleNamespace(_library=library), direct=True,
                   counts=counts, dispatch=dispatch)
    assert calls == [('resume', threading.get_ident()), ('clear', threading.get_ident())]
    assert counts == {'resumes': 1, 'threads': 0}
    assert dispatch == {'caller_resumes': 1, 'worker_resumes': 0, 'history_releases': 1}
```

- [x] **Step 3: Run RED.** `env PYTHONPATH=src:.:"$PROBE_DIR" PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider "$PROBE_DIR/test_dispatch.py"`; require the new direct-dispatch expectations to fail for missing functionality, while inherited preservation cases remain meaningful. Save the output locally.
- [x] **Step 4: Implement the dispatch helper and arm integration.** Preserve the prior baseline's fresh daemon thread, BaseException propagation and join-before-clear order. Direct mode calls resume on the caller and clears history only on normal return. Count requests/actual thread execution and successful history release. Wire only the diagnostic `_resume_until_stopped` override. Enable `CachedBridge.caching_enabled` and `overlay.REPLAY_ENABLED` for both arms. Use arm definitions `cached-batch-replay-threaded-resume` and `cached-batch-replay-caller-resume`.
- [x] **Step 5: Run GREEN and preservation tests.** Run test_dispatch.py, test_replay.py, test_cache.py and test_overlay.py from the new probe, plus `tests/backend/test_ngspice_cosim_adapter.py`, `tests/backend/test_ngspice_shared.py` and `tests/runtime/test_trace_sink.py`; require zero failures. Ensure monkeypatches/class callbacks restore between tests and the real adapter remains exact-class eligible for batch replay.
- [x] **Step 6: Checkpoint without committing prototype code.** Record RED/GREEN results and touched-file hashes in progress.md. Product source diff must remain empty.

### Task 2: Prove External Timeout and Reaping Without Native Cleanup

**Files:** Modify copied `measure.py`; create `hang_child.py` and `test_supervision.py`.

**Interfaces:** `supervise(command: list[str], output: Path, *, timeout_seconds: float = 120) -> dict`. Retain command, returncode, timeout and supervisor_wall_seconds; add pid and reaped. Successful launches have positive pid and reaped=True after wait. A launch failure returns returncode=None, pid=None, reaped=False and launch_error text; main records that failed launch and stops. `hang_child.py --marker PATH` executes Task 1 direct dispatch with a fake library that writes an entered marker then never returns; history-clear/quit would append distinct forbidden markers.

- [x] **Step 1: Write failing lifetime tests.** `test_hung_resume_is_killed_and_reaped` uses a short test-only deadline, checks timeout=True, nonzero returncode, reaped=True, the entered marker, absent history/quit markers and absent success. `test_completed_manifest_does_not_override_timeout` uses deterministic fake Popen.wait: first raises TimeoutExpired, second returns zero; a completed manifest must not change timeout=True or produce readiness. `test_launch_failure_is_retained` injects OSError and verifies failed launch metadata and no next trial. Do not rely on an uncontrolled sleep to reproduce the completion race.
- [x] **Step 2: Run RED.** Run only test_supervision.py using Task 1's pytest environment; retain output and require failures in missing reaping/race/launch evidence.
- [x] **Step 3: Extend supervision minimally.** Kill the child on deadline, wait/reap it, and leave timeout latched even on a late zero return. Record launch failures before stopping. Do not call any adapter/native cleanup from the parent. Retain stdout/stderr and abandoned staging; this is not production cancellation or descendant management.
- [x] **Step 4: Run GREEN.** Run test_supervision.py and the inherited supervisor test. Verify no test child remains alive. Record results in progress.md; do not commit the diagnostic files.

### Task 3: Enforce Arm, Ownership and Prior-Evidence Checks

**Files:** Modify copied `verify.py`, `test_evidence.py`, `measure.py` and `audit.py`.

**Interfaces:** Keep `schedule()`, `check_run(root, run)`, `compare_pair(root, a, b)` and `verify_matrix(root)`. Set `NUMERIC` to data/vsrc/isrc/sync/init/resumes; validate threads separately in both native and Python ledgers. Add `compare_prior(root: Path, run: dict, prior: Path) -> dict`, comparing to the corresponding retained `*-candidate` child. Keep `audit(root, prior) -> dict` as a separate raw-artifact pass with median recomputation.

- [x] **Step 1: Write failing evidence tests.** Adapt synthetic valid fixtures to both arms using batch replay; baseline threads=resumes, candidate threads=0. Add mutations for missing/negative/bool dispatch fields, wrong caller/worker counts, missing history releases, wrong native or Python thread count, swapped arm definition and rejected supervisor evidence. Each semantic fault must give nonempty errors, not merely ready=False. Test exact 22.5 s acceptance, 22.6 s rejection, slower-than-baseline rejection, one failing step and inclusion of every 500 ns trial.
- [x] **Step 2: Test characterization stop behavior.** A stub child with matching pair traces but wrong retained resume count or immutable identity must prevent any 500 ns launch. A bad 500 ns child must stop before the next child. An existing launches.json must be rejected without overwriting it. Retain these RED results.
- [x] **Step 3: Implement the verifier contract.** Require both arms to retain cache reuse and all-fast batch replay. Require caller_resumes+worker_resumes=resumes, history_releases=resumes, correct arm-specific dispatch and actual thread counts. Add new measured files to script identities. Validate reaped successful launches. Retain all existing input/manifest/CPU/RSS/load/cgroup/native/helper checks and the <=1048576 byte buffer bound.
- [x] **Step 4: Add per-child prior checks and immediate stop.** After each normal child, call check_run and compare_prior before another launch. Compare all five trace hashes and six numerical counts with prior batch candidates; compare native/image/runtime/inputs/frozen/benchmark/header/helper/build identities. Require source/layout counters and all-fast replay to match the prior candidate. Check each fresh pair when both arms exist, including reversed order. On error retain the launch ledger, semantic-failure.txt and failed/incomplete readiness; do not replace the child.
- [x] **Step 5: Update the separate audit.** Re-read all 16 raw children, validate intentional thread differences separately, compare each to prior candidates and recompute both medians/ready. Match readiness.json's steps and decision. Audit exits zero for valid evidence even when ready=False; any malformed/changed evidence exits nonzero.
- [x] **Step 6: Run GREEN.** Run the new evidence/supervision tests and inherited probe tests. Record actual counts/output. Confirm product sources, prior measured files and evidence are unchanged.

### Task 4: Review and Verify the Exact Probe Before Measurement

**Files:** New local review.md, verification logs, container-test-command.txt and measurement-source snapshot; modify only diagnostic files if review finds a demonstrated defect.

**Interfaces:** Tasks 1-3 provide the complete tested probe. The snapshot contains every handwritten .py/.c/.h/.md file at capture time; identities use `AMSFORGE_PROBE_MEASURED_SOURCE` to bind measured scripts. No measured file changes after capture.

- [x] **Step 1: Run the complete host focused suite.** Use `env PYTHONPATH=src:.:"$PROBE_DIR" PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider "$PROBE_DIR" tests/backend/test_ngspice_cosim_adapter.py tests/backend/test_ngspice_shared.py tests/runtime/test_trace_sink.py`; require zero failures and retain the log.
- [x] **Step 2: Request one independent read-only review.** Use the preserved inline execution method. Reviewer reads approved spec, this plan, new probe, prior immutable source and focused verification. Focus on the five Review Focus conditions, normal/error ordering, direct mode eligibility, supervisor race, proof of thread ownership and counter comparison. Reviewer must not run simulations or heavy tests. Record findings; use one bounded correction pass with RED/GREEN evidence for real defects.
- [x] **Step 3: Run the corrected probe suite in the pinned image.** Mount worktree as /workspace:ro, new probe as /probe:ro, its results as /artifacts:rw, prior batch probe as /prior:ro, pinned header directory as /probe-header:ro and the existing native-bridge/test-tools as /test-tools:ro. Use no network, read-only container, user 1000:1000, OMP_NUM_THREADS=1 and the retained image. Run `/opt/amsforge/venv/bin/python -B -m pytest -q -p no:cacheprovider /probe --basetemp=/artifacts/container-test-tmp` with `PYTHONPATH=/test-tools:/probe:/workspace/src:/workspace`; require zero failures and record actual count. Executable temp stays under /artifacts, not image /tmp.
- [x] **Step 4: Capture immutable measurement inputs.** Verify original native/helper identities and copied C/H/cache/replay bytes, close the reviewer, finish all owned tests, and copy handwritten sources into a newly created measurement-source directory. Save the exact speed command. Do not include /test-tools in speed PYTHONPATH. Confirm no prior launch ledger exists in new results.

### Task 5: Execute the Frozen Matrix, Audit and Record the Decision

**Files:** New results children, resources, launches.json, readiness.json, audit.json and container-command.txt; update tracked throughput record and plan checkboxes only.

**Interfaces:** `measure.py --output /artifacts --helper /artifacts/libprobe.so` executes the fixed schedule. `audit.py --root RESULTS --prior PRIOR_RESULTS` rechecks retained evidence. Supervisor exit zero means ready at both steps; exit one with all children zero and errors=[] means expected speed failure.

- [x] **Step 1: Execute the saved speed command once.** Adapt the prior batch container command with name `amsforge-cp-pll-process-owner-probe`, new probe/results mounts and prior batch workspace at /prior. Keep the pinned image ID, native/header/helper, OMP_NUM_THREADS=1, `AMSFORGE_WORKSPACE=/workspace`, `AMSFORGE_PROBE_MEASURED_SOURCE=/probe/measurement-source`, `PYTHONPATH=/probe:/workspace/src:/workspace` and PYTHONDONTWRITEBYTECODE=1. No network, read-only filesystem and 256 MiB /tmp tmpfs remain. Run the Python measure command above; retain/poll its session and provide progress updates at least every 60 s without another heavy job.
- [x] **Step 2: Enforce characterization before longer trials.** Complete 100 ns baseline/candidate at 10 ps then 2 ps. Require all four self/prior checks and both pair comparisons before any 500 ns trial. At 500 ns use B/C, C/B, B/C for 10 ps, then the same for 2 ps. Stop immediately for a semantic, identity, count, timeout or lifetime failure. Do not rerun or discard a slow trial.
- [x] **Step 3: Run the raw audit after the matrix exits.** `env PYTHONPATH=src:.:"$PROBE_DIR" AMSFORGE_PROBE_MEASURED_SOURCE="$PROBE_DIR/measurement-source" python "$PROBE_DIR/audit.py" --root "$PROBE_DIR/results" --prior "$PRIOR_DIR/results"`. For a complete semantically valid matrix require verified_children=16 and no errors; ready may be false. For an incomplete matrix report the actual stop reason; do not fabricate a complete audit.
- [x] **Step 4: Record the outcome.** Update docs/acceptance/cp-pll-throughput.md with six paired 500 ns times, both medians/percent changes, exact readiness, trace/count checks, actual thread/dispatch counts, resources, verification/review results, unchanged identities and local artifact/audit paths. Record every failed child. A speed failure stops production advancement; a pass permits proposing a separate production design only. Do not claim CP-PLL fixed, launch the full 40 us gate, merge or push.
- [x] **Step 5: Verify and commit documentation only.** Check snapshot immutability, prior evidence immutability, product-source diff against 61cac28b4e96, git diff --check and the staged file list. Commit the updated throughput record and this plan with an English message; leave all probe artifacts ignored. Report the commit, evidence-based conclusion, outstanding timeout/publication/qualification limitations and the next decision justified by the result.

## Self-Review and Execution Handoff

Tasks 1-3 cover dispatch, inherited semantics, lifetime, identity and stop gates;
Task 4 covers review/pinned verification and immutable capture; Task 5 covers
the prescribed matrix, independent artifact audit and documentation. All five
Review Focus conditions map to explicit tests. Interfaces and ledger field
names are consistent across tasks. No task introduces product packaging or a
new native ABI; no numerical or resource gate is weakened.

Execution is sequential because dispatch, ledger and verifier changes share
interfaces. Preserve the user's earlier choice: implement inline in this
session, then obtain one independent review before measurement. User review of
this written plan is required before Task 1. Do not ask the user to choose the
execution method again. This document is a diagnostic plan, not a claim of
measured speed or production safety.
