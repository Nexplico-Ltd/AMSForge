# Cheaper supervisor process-group scan: design

Status: awaiting approval. Size: small change (one function, one new test file).

## Intent

While a supervised worker runs, `supervise_job` polls every 10 ms. Each poll calls
`_group_stats(pgid)`, which reads and parses `/proc/<pid>/stat` for every process on the machine
(302 here) to find the 3 or 4 that belong to the worker's process group. On the M8.2 gate
workload (`m82-rc-feedback`, `--cosim-backend rust-native`) that is 39 scans at about 12.5 ms,
0.5 s of parent CPU in a 0.76 s phase, and it stretches each poll period to about 22 ms, which
delays noticing that the worker exited (0.047 s after exit, measured).

A spike that asks the kernel for each pid's process group first (`os.getpgid`) and reads `stat`
only for real members cut one scan from 11.55 ms to 0.57 ms and the end-to-end run from 1.828 s
to 1.773 s (median paired difference 0.056 s, 10 of 10 alternating pairs).

## Goals

- Save about 0.05 s per supervised run (3% of the gate workload) with the same set of group
  members reported.
- Prove equivalence with a differential test against a frozen copy of the current function.

## Non-goals and anti-goals

- No change to the polling period, the 20 ms "group stays empty" liveness wait, deadline
  handling, resource accounting or signal handling. Those are safety margins and measurement
  semantics, not overhead to trim.
- No pidfd wake-up (at most 0.01 s more, Linux-only path with a fallback).
- No change to `_process_stats` or its callers, and no change to the worker.
- Worker-side startup and finalization (about 0.4 s outside the simulation loop) is a separate
  investigation that needs its own measurement; it is not part of this change.

## Approaches considered

- A. Prefilter by `os.getpgid`, then read `stat` for members only (chosen): about 20 lines,
  directly measured gain, same results by construction.
- B. A plus waking on a pidfd instead of polling: at most 0.01 s more, added complexity. Rejected.
- C. Shorten the 20 ms empty-group wait: saves 0.02 s but removes a deliberate safety margin for
  process-liveness evidence. Rejected.
- D. Worker-side work: larger but unmeasured; deferred to its own investigation.

## Design

`project_job_supervisor._group_stats(pgid)` keeps its signature and return value (a list of
`_process_stats` rows whose group is `pgid` and whose state is not `Z`). For each numeric entry of
`/proc`:
1. `os.getpgid(pid)`; on `OSError` (the process is gone, or its group cannot be read) skip it;
   if the group is not `pgid`, skip it.
2. For the remaining pids, call `_process_stats(pid)` and keep the row only if it is not `None`,
   its group is still `pgid` and its state is not `Z`, exactly as today. The second check keeps
   the function correct if a pid changes group, exits or becomes a zombie between the two reads.

Behavior differences, all intended to be none: a pid that exits between the two steps is skipped
by either path; a zombie is excluded by either path; a pid whose group is unreadable is skipped
(today it would have been skipped by `_process_stats` returning `None` or failing the group test).

## Verification

- Differential test (`tests/test_supervisor_group_scan.py` or the existing supervisor test module):
  keep a frozen copy of the current implementation as the oracle, spawn a real process group
  (a leader, several children, one zombie that is not yet reaped, plus a process in another group),
  and require identical row sets from the oracle and the new function on the same snapshot, for
  pgids with members, with no members, and for a pid that exits mid-scan (simulated by patching
  `os.getpgid` to raise `ProcessLookupError` and `PermissionError` for chosen pids).
- Timing test: with 300 or more live entries not in the group, one new scan is faster than the
  oracle scan (a generous 3x bound, to avoid flakiness).
- The existing supervisor and project-job tests pass unchanged, and then the full non-container,
  non-CDR suite, run before the merge.
- The 10-pair end-to-end A/B against `main`. Revert rule: if the median gain is under 0.03 s,
  do not merge. Record the measurement as an acceptance addendum.

## Risks

- `os.getpgid` can behave differently under unusual `/proc` mounts or PID namespaces. Mitigation:
  `/proc` entries and `getpgid` answer from the same namespace, and any `OSError` skips the pid
  just as a failed `stat` read did before.
- A flaky timing assertion. Mitigation: a loose ratio bound, and the main proof is the
  differential test, not the timing.
