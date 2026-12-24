# Final trace and recording synchronization metrics

Status: bounded diagnostic implementation validated; no adoption change.
Base: `471595c3c9d9c71e4de3678ca1ad54434b664588`.

## Requirement and scope

The preparation investigation observed trace-spool fsync calls lasting up to
1.162380 s, outside the individual write/serialization scopes. Expose final
synchronization through the existing optional aggregate collector while retaining
canonical output, durability order, cleanup and atomic publication behavior.
This closes a measurement gap; it is not a runtime optimization or M7.4 adoption.

| Scope | Owning operation | Included work |
|---|---|---|
| `trace.finish` | `TraceSink.finish` | lock acquisition, final buffered/stream flush, synchronization and close |
| `trace.fsync` | nested trace synchronization | invocation of `os.fsync` on the flushed trace descriptor |
| `recording.fsync` | nested recording synchronization | invocation of `os.fsync` after gzip completion and raw flush |

The recording synchronization scope is a child of `recording.finish`. Trace
synchronization is a child of `trace.finish`; buffered trace writes remain their
own nested scope. Repeated finish invocations are counted, but a closed sink
performs no additional synchronization. Failed sync attempts retain their timing
in the active collector and propagate their original exception. Existing failed
job behavior determines whether diagnostic files are ultimately published.

Only instrumented/profiled execution activates the collector. Ordinary execution
performs the same durability operations with no diagnostic clock reads. Static
scope names keep aggregate storage bounded. Worker metrics continue through the
existing digest-validated transfer and report as worker observations. Event-only
in-process finalization remains in parent telemetry.

New names extend the private schema-1.0 vocabulary; older strict readers may
reject them. Current readers accept historical measurements without synthesizing
missing values. Recording finish exclusive time now subtracts its nested fsync
scope, so historical exclusive values have different attribution. Inclusive
parent/child observations overlap. Per-file rename and result-directory
publication are outside these sink scopes. Fsync elapsed time includes kernel
work and scheduling, and does not establish pure I/O wait or a solver breakdown.

## Validation protocol

Deterministic-clock sink tests verify that fully flushed trace bytes and a valid
gzip footer exist before synchronization, that synchronization is measured once
across repeated finish calls, and that errors retain duration/identity and permit
cleanup. Existing real CLI mode-toggle tests compare canonical artifacts and
validate the newly named counters for instrumented and profiled runs.

Run relevant broad host regression with pinned Python first on PATH, excluding
CDR/verification and container image rebuild tests. The previous preparation
step already built and tested the immutable Docker/Podman runtime images.
Reuse those images for direct candidate-source checks of a short Python event,
a short Rust event and a physical mixed Python case in ordinary, instrumented
and profiled modes. Independently validate semantics and compare the same saved
artifacts across modes. No diagnostic timing is an ordinary performance sample,
and no speedup or full qualification is inferred from this check.

## Results

- Focused collector/worker/sink tests: 29 passed, following six expected
  missing-metric failures before implementation.
- Broad host regression: 2619 passed, 63 skipped, 136 deselected in 648.74s (0:10:48).
  CDR/verification and integration container-image rebuild tests were excluded;
  this is not the full release acceptance matrix.
- Docker and Podman: 18 successful executions covering Python/Rust event-only
  and physical mixed Python cases across three measurement modes. Independent
  recurrence and RC waveform checks passed. All 96 cross-mode canonical file
  comparisons matched exactly (48 per launcher).
- Event-only finalization was attributed to the parent, mixed finalization to
  the worker. Each event trial synchronized two traces, each mixed trial six,
  and each trial synchronized one recording. Ordinary runs emitted none of the
  new diagnostic items. The existing digest-validated worker transfer accepted
  and aggregated every new name.
- Installed wheel modules matched the final source in both launchers. Relative
  to the preparation wheel, only the three intended modules and wheel RECORD
  changed. Independent implementation review found no issues; its four focused
  sink tests also passed.

In one Docker profiled mixed observation, recording synchronization occupied
255.288 ms. This demonstrates visibility of the previously unmeasured operation;
it does not attribute a qualification miss or establish a representative cost.
Container checks overlapped the host regression. These diagnostic samples do
not support cross-mode performance comparisons or a speedup claim.

Evidence is retained in the main checkout at
`artifacts/m74-finalization-20261018/`, including commands, logs, JUnit results,
installed module hashes, raw diagnostics, canonical outputs and an inventory.
The original M7.4 no-go and Python default remain unchanged.
