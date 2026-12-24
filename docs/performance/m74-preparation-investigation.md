# M7.4 preparation and process I/O investigation

Status: bounded optimization implemented; all seven frozen development comparison
groups pass. The original full M7.4 no-go remains unchanged.
Base revision: `39c40dd073906b84872c6158ea316675fc03991c`.
The original M7.4 qualification no-go remains authoritative.

## Intent and bounded change

Investigate the end-to-end timing variability reported in the M7.4 follow-up,
and remove repeated event-only project preparation. The supervisor prepares a
validated design, IR and resolved configuration once, then passes those objects
into in-process event execution. Direct in-process callers prepare normally.
The objects are local to one invocation. Source bytes remain immutable captured
inputs; supported-subset checks, diagnostics, origins, recording and atomic
publication remain in the existing pipeline.

Mixed execution still validates its captured job independently in the worker.
The parent releases its unused design before launching that worker. No parser
cache or native scheduler change is included. The parent preparation timer now
covers the actual parent pass; historical preparation aggregates excluded it.

## Frozen diagnostic protocol

This scope and schedule are fixed before timing the optimization. These are
development experiments, not full M7.4 qualification or a new adoption decision.
Retain all samples and failed attempts without selective retries.

Use the previously measured immutable Docker image
`sha256:bcac1ea9719080af058216e376dade3cf2b51d1b239ed5a71de5399cde4f0c8f`,
including the unchanged installed protocol-3 Rust extension. Install source
wheels for the base and optimized Python package into separate temporary targets
without dependencies or network access. Record wheel/source hashes and actual
loaded package paths. Run with read-only root/workspaces, 256 MiB temporary
filesystem, and `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`.

For `event-delay-100`, `event-horizon-2000` and `event-center`, compare old/new
preparation separately using the Python and Rust engines. Include
`mixed-probes-0` with Python as a control for the preserved worker route.
Use the unchanged baseline workload inputs, horizons and probe policies.
Each of the seven groups has one excluded warmup per code version followed by
three ABBA blocks: base, optimized, optimized, base. This yields six ordinary
samples per version per group, 84 measured trials and 14 warmups, all in fresh
production CLI processes. Independently validate semantics in every trial.

Calculate wall and RSS medians without pooling engines, versions or workloads.
Apply the existing 5% wall-regression budget and RSS budget of control plus
max(5%, 4 MiB) as descriptive diagnostics for these groups. There is no selected
minimum speedup or acceptance-policy relaxation. This small experiment does not
cover dense targets, added compatibility workloads, all mixed cases, Podman,
or installed release packaging, and cannot promote M7.4 or change defaults.

Keep process tracing separate from ordinary measurements. Trace one short Rust
event execution and one Python mixed execution per code version, four runs total.
Record per-process I/O counters, CPU observations, scheduler-stat availability,
and syscall duration using the same captured inputs. Diagnostic tools are copied
locally; no system kernel settings are changed. Disabled kernel delay accounting
or scheduler statistics mean unavailable counters, not zero waiting.
Syscall durations include kernel work and scheduling; concurrent threads/processes
cannot be added into a partition of wall time. Per-process I/O counters may
include waited-for children and must not be summed blindly.

## Verification

A new integration test first demonstrated two real analyses and IR builds for
both engines. It requires one of each while verifying delayed/NBA results,
source hashes and successful execution after source removal. A second test
checks that distinct captured inputs at the same paths cannot reuse stale IR.
Existing tests cover native isolation, whole-job deadlines, source diagnostics,
artifact equality, output failures and recording. The resource-supervision test
retains its allocation and observed-memory assertions at the preparation seam.

Run focused frontend, IR, runtime, project, recording, worker-supervision and
performance regressions, followed by the practical broader suite. Record skips
and failures explicitly. Further instrumentation and experiment scripts remain
throwaway evidence outside the product measurement schema.

## Evidence and outcome

Measured optimization commit: `bce162e3da1a8cfcc48f5cb93da59d27843cea9b`.
All 98 paired trials (84 ordinary samples and 14 warmups) and four separate
traced trials completed independent semantic checks. All 700 required semantic
files match byte-for-byte. Every selected group passes wall and RSS budgets.

| Scenario / engine | Control wall median (s) | Optimized wall median (s) | Ratio |
|---|---:|---:|---:|
| `event-center/python` | 3.314755 | 3.067238 | 0.925329 |
| `event-center/rust` | 1.380304 | 1.221252 | 0.884771 |
| `event-delay-100/python` | 1.062065 | 0.852238 | 0.802434 |
| `event-delay-100/rust` | 0.936493 | 0.725331 | 0.774518 |
| `event-horizon-2000/python` | 1.065659 | 0.848850 | 0.796550 |
| `event-horizon-2000/rust` | 0.942360 | 0.728630 | 0.773198 |
| `mixed-probes-0/python` | 3.595530 | 3.111060 | 0.865258 |

Short event runs improve about 20% under Python and 23% under Rust. Sampled CPU
reductions support the preparation improvement. The mixed control has much
larger wall variability than CPU variation; its apparent wall improvement must
not be attributed to fewer worker preparation passes.

Separate process traces locate final trace-spool `fsync()` calls lasting up to
1.162380 s in the mixed worker and 0.879943 s in a short Rust event process.
These calls occur in `TraceSink.finish()` after execution, outside the individual
`trace.write`/mixed-serialization timers. This is an observed output-durability
cost and an attribution gap, not proof of each historical miss's cause. Tracing
perturbs execution; kernel wait statistics were disabled and remain unavailable.
Parent/thread waits overlap the worker and are not additive wall-time phases.

Focused regressions: 1,209 passed; final routing/lifetime tests: 5 passed.
Broad selection: 2,678 passed, 79 optional skips, 136 ADR-028 deselections and one
PATH-related toolchain-identity failure. That failure reproduces on the original
code; all four tests in its module pass with the pinned Python first on PATH.
Initial failed attempts and skip reasons are retained. The entire broad run was
not repeated after the PATH correction. Independent review has no unresolved
findings, and independently verified the three new integration cases.

Evidence root: `artifacts/m74-preparation-20261018/` in the main checkout, including
`REPORT.md`, all ordinary/traced data, wheel/code hashes, commands and audit scripts.
Trial image provenance retains the original image build revision; `wheels.json`
and per-trial loaded-code sidecars identify the actually installed Python code.
These selected Docker timings do not qualify dense targets, the complete mixed
matrix, compatibility performance or Podman performance. M7.4 adoption and default
selection require their full gates. Next measure final trace fsync/publication as
a separate diagnostic scope before a newly frozen complete qualification.
