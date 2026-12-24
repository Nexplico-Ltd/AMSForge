# Worker startup: overlap the executable digest and poll children promptly

Status: awaiting approval. Size: small change (two edits in the Rust cosim worker, no output or
schema change).

## Intent

On the M8.2 gate workload (`m82-rc-feedback`, `--cosim-backend rust-native`) the native worker
takes 711 ms, of which 406 ms is outside the simulation loop (in-worker timestamps, median of 6
runs, spread about 1 ms; see the acceptance addendum). Two of the non-loop costs can be removed
without touching verification, durability or evidence semantics:

1. `wait_supervised` polls a child with a fixed 10 ms sleep. The two `--version` probes take
   21 ms in total (each tool finishes in a few milliseconds, so the 10 ms floor dominates), and
   OpenVAF pays about 5 ms of average detection delay.
2. The worker hashes its own executable (7.8 MB, 31.5 ms with the pure-Rust SHA-256 on this CPU)
   after the loop, only to record `worker_sha256` in the manifest. That work is independent of
   OpenVAF's 62 ms compile. A measurement with two hashing threads running next to OpenVAF
   slowed it from 55 ms to 58 ms, so the overlap is almost free on this 4-core machine.

Expected saving about 45 ms (about 2.6% of the 1.77 s gate workload).

## Goals

- Save about 45 ms per run by hiding the executable digest behind OpenVAF and polling children
  promptly.
- Identical artifacts, manifest content and error behavior.

## Non-goals and anti-goals

- No change to how or when libngspice is hashed and loaded. It is hashed by path and loaded by
  path today; overlapping its hash would widen that window and needs a separate feasibility
  check for loading from the hashed file handle. Out of scope here.
- No change to fsync policy (the parent publishes by plain rename, so worker fsync is what makes a
  published result durable), to result hashing or rescans, or to the SHA-256 implementation.
- No OpenVAF output cache and no parallel version probes.
- No Python-side changes.

## Approaches considered

- A. Prompt child polling plus overlapped executable digest (chosen): both are local, need no
  policy decision and have directly measured potential.
- B. A plus overlapping the libngspice verification (about 38 ms more): rejected for now, see
  non-goals; a follow-up only if loading from the hashed handle proves feasible.
- C. Stop: the gain is modest, but both changes are small and testable.

## Design

**Prompt polling** (`compiler::wait_supervised`): keep the loop body exactly as is (supervisor
pipe check, deadline check, `try_wait`) and change only the sleep. The interval starts at 1 ms and
doubles each iteration up to the existing 10 ms cap. Every iteration still checks the supervisor
pipe and the deadline, so a dead supervisor or an expired deadline is noticed at least as soon as
before, and the child is killed and reaped on error exactly as before. The version probes and
OpenVAF share this function, so both benefit.

**Overlapped executable digest** (`worker::run`): resolve `std::env::current_exe()` and start a
thread running the existing `file_digest` just before `compile_supervised`, keeping the
`JoinHandle<Result<String, WorkerError>>`. At the existing use (`let executable = ...`, after the
loop) join it. A panic in the thread becomes a `WorkerError` in category `integrity`. The digest
error, if any, is reported at the same point in the run as today, not earlier, and an early error
return simply drops the handle (the thread only reads a file and the process is about to exit).

The digest is the SHA-256 of the executable file as it is on disk. Hashing it before the run
instead of after changes only when the file is read. The parent already hashes the executable
before the launch and again after the run (`_revalidate_native_worker`), so a swap during the run
is still detected by the parent regardless of when the worker hashes.

## Verification

- Unit tests in `compiler.rs` for `wait_supervised`: a child that exits at once is observed in
  under 8 ms (median of 20 runs; the old floor was 10 ms); a long-running child is killed and
  `deadline` is returned within the deadline plus one poll period; a closed or invalid supervisor
  descriptor returns the `invocation` error and kills the child; a child that fails is reported
  with its exit status unchanged.
- A unit test that the overlapped digest equals the synchronous `file_digest` of the same file,
  and that a join failure maps to an `integrity` `WorkerError`.
- The existing Rust tests (adapter and boundary tests) pass. `tests/ffi.rs` (10) and
  `tests/invocation.rs` (6) fail on the baseline for unrelated reasons (missing
  `sharedspice.h` in the nix shell, compiler pin mismatch) and are reported by name, not fixed.
- The existing native end-to-end tests already require `worker_sha256` and the engine identity
  to match the selected executable; they must pass unchanged, as must the Python physical test
  that compares scientific outputs between runs.
- Measurement: an instrumented build (throwaway, not committed) for in-worker phase timings
  before and after, and the 10-pair end-to-end A/B on the gate workload with the two workers
  selected through `AMSFORGE_NATIVE_COSIM_WORKER`. Revert rule: if the median end-to-end gain is
  under 0.03 s, do not merge. Record an acceptance addendum either way.
- The full non-container, non-CDR suite on the branch before merging.

## Risks

- A timing-dependent unit test could be flaky. Mitigation: use medians over several runs and a
  bound with margin, and treat the deadline and error cases as correctness tests with generous
  bounds.
- Hashing on a thread competes with OpenVAF for cores on small machines. Mitigation: the 1-core
  case is no worse than today (the same work runs serially), and the A/B measures the real
  outcome.
- The installed worker (`.nix-state/worker`) is not updated by this change; users get it through
  the normal worker build.
