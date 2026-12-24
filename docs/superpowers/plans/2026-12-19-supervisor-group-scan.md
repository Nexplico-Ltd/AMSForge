# Supervisor Group Scan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the supervisor's per-poll process-group scan about 20x cheaper with an identical result set.

**Architecture:** `_group_stats` prefilters `/proc` entries with `os.getpgid`, then reads `stat` only for group members and rechecks group and zombie state as today. A frozen copy of the old function is the test oracle.

**Tech Stack:** Python 3.12, pytest, `scripts/nix-run`.

**Spec:** `docs/superpowers/specs/2026-12-19-supervisor-group-scan-design.md`

## Global Constraints

- Signature and return value of `_group_stats(pgid) -> list[tuple]` unchanged; no change to polling period, the 20 ms empty-group wait, deadlines, resource accounting or the worker.
- Documents, comments and commit messages in English. Commit trailers: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01G6mCSXG7PxPF3x4t4Qx57p`.
- Run tests through `scripts/nix-run`. Branch: `supervisor-group-scan`. Do not push or merge without being asked.
- Revert rule: if the median end-to-end gain is under 0.03 s, do not merge.

## Review Focus

- A pid that exits between the `getpgid` call and the `stat` read is skipped, not an error.
- `getpgid` raising `PermissionError` or `ProcessLookupError` for a pid skips that pid only.
- A zombie in the group is excluded; a live process in another group is excluded.
- A group with no members returns an empty list.

---

### Task 1: Differential test and the new scan

**Files:**
- Modify: `src/amsforge/project_job_supervisor.py` (`_group_stats`)
- Create: `tests/test_supervisor_group_scan.py` (use the directory that holds the existing supervisor tests; find it with `grep -rln supervise_job tests`)

**Interfaces:**
- Consumes: `_process_stats(pid) -> tuple | None` (unchanged).
- Produces: `_group_stats(pgid: int) -> list[tuple[int, str, int, int, float, int]]`, same contract as today.

- [ ] **Step 1: Write the failing tests.** The test file holds `reference_group_stats(pgid)`, a verbatim copy of the current `_group_stats` (labelled as the oracle, built on the production `_process_stats`). Tests: `test_matches_the_reference_for_a_live_group` (start a leader with `start_new_session=True` that runs several `sleep` children, wait until they are visible, compare sorted rows from both functions for that pgid); `test_a_zombie_and_another_group_are_excluded` (an unreaped child that has exited is absent from both results; a process in another session is absent); `test_a_group_without_members_is_empty` (a pgid no process has); `test_unreadable_pids_are_skipped` (monkeypatch `os.getpgid` to raise `ProcessLookupError` for one chosen member pid and `PermissionError` for another; the new function omits exactly those and returns the rest); `test_a_pid_that_exits_between_the_two_reads_is_skipped` (monkeypatch `supervisor._process_stats` to return `None` for one chosen member); `test_the_scan_is_cheaper_than_the_reference` (median of 20 scans with the reference at least 3x the new function; skip with a clear reason if fewer than 100 `/proc` entries exist).
- [ ] **Step 2: Run to verify.** `scripts/nix-run python -m pytest <test file> -q`. Expected: the equivalence tests pass against the unmodified code (the oracle equals production) and the timing test FAILS (no speedup yet), proving the timing test can fail.
- [ ] **Step 3: Implement.** In `_group_stats`, for each numeric `/proc` entry call `os.getpgid(pid)`, skip on `OSError` or a different group, then keep `_process_stats(pid)` only if it is not `None`, its group is `pgid` and its state is not `Z`.
- [ ] **Step 4: Run the new tests and the existing supervisor and project-job tests.** Expected: PASS.
- [ ] **Step 5: Commit** (`perf: prefilter the supervisor group scan with getpgid`).

### Task 2: Measure, record, verify

**Files:**
- Modify: `docs/acceptance/m82-boundary-measurement.md`

- [ ] **Step 1: End-to-end A/B**, 10 alternating pairs on the gate workload, baseline `main` against the branch, same method as the earlier addenda. Report medians, paired difference and pairs positive. Apply the revert rule.
- [ ] **Step 2: Add the acceptance addendum** (the supervised-phase breakdown, scan cost before and after, A/B result, the rejected alternatives) and run `scripts/nix-run python -m pytest tests/docs -q`.
- [ ] **Step 3: Full suite before merging.** `scripts/nix-run python -m pytest -q -p no:cacheprovider -k "not cdr" --ignore=tests/container --ignore-glob="tests/integration/test_container*"`. Expected: 0 failed; name any failure.
- [ ] **Step 4: Commit the documentation.**
