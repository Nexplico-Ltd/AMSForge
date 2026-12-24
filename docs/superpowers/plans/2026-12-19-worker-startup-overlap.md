# Worker Startup Overlap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save about 45 ms per native worker run by polling child processes promptly and hiding the worker's own executable digest behind the OpenVAF compile.

**Architecture:** `compiler::wait_supervised` sleeps 1 ms doubling to the existing 10 ms cap instead of a fixed 10 ms; `worker::run` starts the executable digest on a thread before `compile_supervised` and joins it at its existing use.

**Tech Stack:** Rust 1.75 (`RUSTUP_TOOLCHAIN=1.75.0`), the `native/cosim-worker` crate, pytest and `scripts/nix-run` for the Python side.

**Spec:** `docs/superpowers/specs/2026-12-19-worker-startup-overlap-design.md`

## Global Constraints

- No change to artifacts, manifest content, schema or error categories and messages; no change to libngspice hashing or loading, fsync, result hashing or the SHA-256 implementation.
- `wait_supervised` keeps its loop body (supervisor pipe check, deadline check, `try_wait`, kill and reap on error); only the sleep changes. The cap stays 10 ms.
- The digest error, if any, is reported at the same point as today (after the loop), not earlier.
- Documents, comments and commit messages in English. Commit trailers: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01G6mCSXG7PxPF3x4t4Qx57p`.
- Run Python tests through `scripts/nix-run`; build Rust with `RUSTUP_TOOLCHAIN=1.75.0`. Branch: `worker-overlap`. Do not push or merge without being asked.
- Known baseline failures, reported by name and not fixed: `native/cosim-worker/tests/ffi.rs` (10) and `tests/invocation.rs` (6).
- Revert rule: if the median end-to-end gain is under 0.03 s, do not merge.

## Review Focus

- A child that exits immediately is observed in about 1 ms, not 10 ms.
- The deadline still fires with a long-running child, which is killed and reaped.
- A closed or invalid supervisor descriptor still returns the `invocation` error and kills the child.
- A panic in the digest thread becomes an `integrity` error at the join point, and an early error return does not hang or leave the process running.

---

### Task 1: Prompt child polling

**Files:**
- Modify: `native/cosim-worker/src/compiler.rs` (`wait_supervised`, plus a `#[cfg(test)]` module)

**Interfaces:**
- Produces: `fn poll_interval(attempt: u32) -> Duration` returning `min(1 ms << attempt, 10 ms)`; `wait_supervised` signature unchanged.

- [ ] **Step 1: Write the failing tests** in `compiler.rs`: `poll_interval_doubles_to_the_cap` (attempts 0..=6 give 1, 2, 4, 8, 10, 10, 10 ms); `an_immediate_child_is_observed_promptly` (median of 20 spawns of `true`, each through `wait_supervised` with `supervisor_fd = None` and a far deadline, completes in under 8 ms); `a_failing_child_reports_its_status` (`false` returns a non-success status); `a_long_running_child_is_killed_at_the_deadline` (`sleep 5`, deadline now plus 50 ms: `Err` with category `deadline` within 200 ms, child reaped); `a_dead_supervisor_pipe_kills_the_child` (pass a descriptor that is not a pipe read end, such as an open regular file: category `invocation`, `sleep 5` child reaped promptly).
- [ ] **Step 2: Run to verify they fail.** `scripts/nix-run bash -c "cd native/cosim-worker && RUSTUP_TOOLCHAIN=1.75.0 cargo test --lib compiler"`. Expected: FAIL to compile (`poll_interval` missing), then after a stub, `an_immediate_child_is_observed_promptly` FAILS at the 10 ms floor.
- [ ] **Step 3: Implement `poll_interval` and use it in `wait_supervised`** (attempt counter incremented each loop, `thread::sleep(poll_interval(attempt))`).
- [ ] **Step 4: Run the new tests and the whole lib test set.** Expected: PASS, including the boundary tests that already exist.
- [ ] **Step 5: Commit** (`perf: poll worker child processes promptly`).

### Task 2: Overlapped executable digest

**Files:**
- Modify: `native/cosim-worker/src/worker.rs` (`run`, plus a `#[cfg(test)]` module), make `file_digest` reachable from the new helper in the same file

**Interfaces:**
- Consumes: `file_digest(path: &Path) -> Result<String, WorkerError>` (existing).
- Produces: `fn spawn_digest(path: PathBuf) -> std::thread::JoinHandle<Result<String, WorkerError>>` and `fn join_digest(handle: JoinHandle<Result<String, WorkerError>>) -> Result<String, WorkerError>` (a panic maps to `WorkerError::new("integrity", ...)`).

- [ ] **Step 1: Write the failing tests** in `worker.rs`: `the_overlapped_digest_equals_the_synchronous_one` (a temp file of a few hundred KB); `a_missing_file_is_reported_at_the_join` (the `Err` comes from `join_digest`, not from `spawn_digest`); `a_panicking_digest_thread_maps_to_an_integrity_error` (hand `join_digest` a handle from a thread that panics).
- [ ] **Step 2: Run to verify they fail.** Expected: FAIL to compile (helpers missing).
- [ ] **Step 3: Implement the two helpers and wire them in `run`.** Resolve `std::env::current_exe()` before compile and start `spawn_digest` just before `compile_supervised`; at the existing `let executable = file_digest(&std::env::current_exe()?)?;` use `join_digest(handle)?` instead. Resolve `current_exe()` errors at the old point by storing the `Result<PathBuf, _>` and propagating it where the digest was used.
- [ ] **Step 4: Run the lib tests, the adapter tests, and the boundary tests.** `cargo test --lib` and `cargo test --test ngspice_adapter`. Expected: PASS.
- [ ] **Step 5: Commit** (`perf: hash the worker executable while OpenVAF compiles`).

### Task 3: Measure, record, verify

**Files:**
- Modify: `docs/acceptance/m82-boundary-measurement.md`

- [ ] **Step 1: Build two workers** with `scripts.release.build_cosim_worker --output <fresh dir>`, one from `main` and one from the branch, in `$CLAUDE_JOB_DIR/tmp`; do not replace `.nix-state/worker`. Verify the branch worker works with the existing native end-to-end tests by running them with `AMSFORGE_NATIVE_COSIM_WORKER` set to it.
- [ ] **Step 2: In-worker timings.** Using a throwaway instrumented copy of each (not committed), compare the `openvaf_done`, `exe_digest` and `versions_done` phases before and after.
- [ ] **Step 3: End-to-end A/B**, 10 alternating pairs on the gate workload, the two workers selected through `AMSFORGE_NATIVE_COSIM_WORKER` inside the shell command. Apply the revert rule.
- [ ] **Step 4: Add the acceptance addendum**, run `scripts/nix-run python -m pytest tests/docs -q`, and commit.
- [ ] **Step 5: Full suite before merging.** `scripts/nix-run python -m pytest -q -p no:cacheprovider -k "not cdr" --ignore=tests/container --ignore-glob="tests/integration/test_container*"`; Rust `cargo test` for the crate with the baseline failures named. Expected: 0 new failures.
