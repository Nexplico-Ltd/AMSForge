# Rust mixed execution performance pilot

Date: 2026-10-20. Classification: exploratory investigation, not qualification.

The standard mixed workload takes about 2.5 times as long with the explicit Rust
engine on both launchers. The dense Rust warmup fails the production worker
deadline. These results support keeping the existing Python mixed default and
investigating native physical output framing before a broader performance matrix.
ADR-034 correctness acceptance remains separate.

## Scope and provenance

Installed product revision: `57087fdf907e6a61fd227893c2ba39581a4f65c3`.
Documentation checkpoint: `8221096f36b272095d6c9ecc42ee21ae6f904aa8`.

| Launcher | Frozen image ID |
| --- | --- |
| Docker | `sha256:3afad4fe0ae91b097f02ed59ae47f6257f80af6e645b063da5a568aadd3a0d8b` |
| Podman | `sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f` |

The images are the existing ADR-034 qualification images, with installed Python
3.12.3 and live Rust protocol 4. Product code, native packages, numerical policy
and workload templates were unchanged. The historical performance runner forces
mixed scenarios to Python. A retained investigation copy changes only that engine
resolution and the private trial descriptor's Python-only mixed restriction.
The original runner and its historical comparisons remain unchanged. Image
`dirty: false` metadata describes the installed product; the modified measurement
harness is disclosed separately in its patch and hash inventory.

Evidence root: `artifacts/performance/rust-mixed-pilot-20261020/`. It contains the
copied harness, `harness.patch`, `harness-sha256.json`, configurations, arms,
container logs, original per-trial records and simulation artifacts, telemetry,
profiles, `investigation.json`, `analysis.json` and `audit_pilot.py`.
Run `python3 artifacts/performance/rust-mixed-pilot-20261020/audit_pilot.py` to
recheck the descriptive comparison. `evidence-index.json` hashes retained files.
These local artifacts are ignored and are not committed build outputs.

## Method and scope change

The standard workload is the existing `mixed-center`: horizon 4,000,000 ticks,
delay 10,000 ticks, one scalar probe plus accepted RC voltage observations,
32 scalar candidates, A2D hysteresis and D2A feedback. Both engines use the same
templates and independent analytic RC tolerances (`1e-6` absolute plus `1e-4`
relative). Each engine has one excluded warmup, five ordinary repetitions, one
instrumented trial and one profiled trial. Arm order alternates by repetition.
Wall time covers CLI launch through exit, including native compilation,
verification and publication. Profiles and instrumented timings are excluded
from ordinary distributions. CPU and RSS are partial sampled process-tree
observations. Container startup is excluded; OS caches are not flushed.

Launchers ran sequentially with network isolation, read-only roots, a 512 MiB
temporary filesystem and `OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=1`. The copied
harness was mounted read-only at `/measurement`; its Python search path contains
no product source override. The production package is installed in the image.

Docker initially scheduled `mixed-center`, `mixed-delay-1000` and
`mixed-probes-16`. After completing the standard scenario, the dense Python
warmup succeeded, the dense Rust warmup failed, and the first dense Python
ordinary sample succeeded. The dense Rust ordinary sample was deliberately
cancelled with SIGINT to avoid further repeated deadline failures. The runner
exited 130 and retained `.matrix.performance-vkhubh0o`; the dense comparison is
incomplete and the 16-probe scenario was not reached. No failed sample was deleted,
retried or counted in a successful distribution. Before launching Podman, its
configuration was narrowed to `mixed-center`; all 16 planned trials succeeded
and the runner exited zero. This is not a completed three-scenario matrix.

## Standard-workload observations

Ordinary samples: five per engine per launcher. Each launcher's eight trials per
engine, including warmup and both diagnostic modes, passed saved semantic checks.

| Launcher | Python wall median | Rust wall median | Rust / Python | Python RSS median | Rust RSS median |
| --- | ---: | ---: | ---: | ---: | ---: |
| Docker | 6.093 s | 15.415 s | 2.530 | 131.25 MiB | 134.31 MiB |
| Podman | 6.051 s | 15.081 s | 2.492 | 129.94 MiB | 130.81 MiB |

The audit checks actual engine selection against each manifest and installed
runtime identity. Every ordinary event, assignment, synchronization, sampled
voltage, accepted voltage, compressed recording and final-state artifact is
byte-identical across engines, repetitions and launchers. All 32 standard trials
are successful. The complete evidence also retains the two successful dense
Python trials, one dense Rust execution failure and one cancelled dense Rust
trial. The failure diagnostic is `invalid worker result: worker did not finish
safely before deadline`; its end-to-end wall observation is 85.525 seconds under
the unchanged 90-second production budget. It is an operational failure, not
evidence of a numerical mismatch or a successful dense Rust result.

## Diagnosis

The Docker standard-workload worker profile records 424 native
`PhysicalCore.drain_at` calls with 8.042 s cumulative time. Python frame parsing
records 449 `_parse` calls with 5.449 s cumulative time. The ngspice `advance`
scope is approximately 2.17 s for each engine. These are inclusive diagnostic
profile observations, not additive partitions of ordinary wall time; callback
thread attribution retains the limitations in the performance guide.

`PhysicalBatch.bytes_bound()` called `frame("horizon", usize::MAX).len()` before
each interpreter step. This rebuilt the header and copied the accumulated event,
assignment and commit output merely to check a limit. The updated implementation
tracks the encoded JSON size of each watched commit as it is appended, serializes
only the small header with an empty commit array for the bound, and adds the
existing event and assignment buffer lengths. The completed frame still serializes
the full commit array once. The conservative bound remains byte-for-byte equal to
the prior estimate, including exact rational first/last coordinates and error
details. Record limits, the 1 MiB frame cap, oversize single-step handling and
canonical output are unchanged.

## Incremental-bound fix evidence

The candidate was built with the pinned Rust 1.75/Python 3.12.3 toolchain from
the frozen Docker image. Its runtime identity and wheel/sdist hashes are retained
under `artifacts/performance/rust-mixed-pilot-20261020/candidate-package2/`.
The same dense `mixed-delay-1000` workload ran with the original 90-second
production deadline. One ordinary trial per engine produced:

| Engine | End-to-end wall time | Outcome |
| --- | ---: | --- |
| Python reference | 24.285 s | completed; independent RC and trace checks passed |
| Rust, before fix | 85.525 s | deadline failure; worker result not safely complete |
| Rust, incremental bound | 43.168 s | completed within the same deadline; checks passed |

The candidate Rust run is about 1.78 times the Python wall time, so the change
fixes the deadline miss and improves the Rust result substantially while Rust
remains slower. The ordinary Python/Rust events, assignments, synchronization,
voltages, compressed probe recording and final state are byte-identical. This is
one ordinary sample, not a repeated performance qualification. The candidate
instrumented run also completed in 44.545 s. Its profiled run failed the same
production deadline at 85.616 s; diagnostic profiling adds substantial overhead
and is reported separately from the successful ordinary trial.

Validation passed 45 Rust native tests under the pinned builder and 68 focused
Python physical-frame, wire, adapter and parity tests against the rebuilt wheel.
The evidence audit is `artifacts/performance/rust-mixed-pilot-20261020/audit_dense_candidate.py`.
Broader probe/duration measurements, repeated dense samples, a full CDR
performance assessment and any default-engine decision remain separate work.

## Validation of this record

The evidence audit succeeded, including actual engine selection, all 32 standard
trial statuses, the dense ordinary comparison and cross-launcher ordinary artifact identity. Existing document
checks passed 23 cases in the pinned image. Its remaining license-header check
could not execute because that minimal image lacks Git; the same check passed
on the host (one case). `git diff --check` passed. The focused native and Python
runtime tests above cover the implementation change; the full ADR-034 physical
qualification matrix was not repeated.

## Follow-up: isolate the remaining mixed overhead

A low-overhead diagnostic run of the incremental-bound candidate completed the
same dense workload in 42.826 s. Investigation-only wrappers timed 4,017 native
`drain_at` calls at 6.516 s, 4,042 frame parses at 22.454 s, full snapshot handling
at 0.802 s and 4,016 ngspice advances at 3.617 s. Native snapshot calls are included
in the full snapshot scope; `_consume` includes native execution, parsing,
snapshots and callbacks. These diagnostic intervals are not ordinary performance
samples or an exhaustive additive wall-time decomposition.

A separate standard-workload profile enabled profiling only inside `_parse`.
It confirmed that each commit value was serialized with `json.dumps`, then
parsed again with `decode_wire`, although the enclosing frame header had already
been parsed with duplicate-key rejection. The adapter now passes that parsed
numeric tag to a strict scalar decoder sharing the existing canonical integer,
real-bit-pattern and finite-value checks. Frame encoding, exact physical times,
assignment/commit agreement, ordering, bounds and snapshot checks are unchanged.
The scalar decoder requires its enclosing JSON reader to reject duplicate keys.

The follow-up also found an omitted external baseline/held-sample append path in
the first incremental-bound candidate. It now uses the same accounting method as
source assignments; commit storage is private to prevent bypassing that method.
Tests cover exact size accounting and actual external-output splitting by byte
limit with continuous commit sequences. Adapter tests reject duplicate numeric
tags before sink writes or callbacks and preserve signed zero/subnormal bits.

Follow-up evidence is retained under
`artifacts/performance/rust-mixed-followup-20261020/`. Diagnostic wrappers and
profiles are investigation-only artifacts and are not installed product code.

Follow-up validation passed all 47 native tests under Rust 1.75. The Python
`tests/runtime/rust_core` suite passed 364 tests against the first follow-up wheel;
after adding six adapter integration cases, the final focused frame/wire suite
passed all 53 tests against the final wheel. Review also checked that duplicate
real tags retain the original valid real value, so type or assignment mismatches
cannot mask a missing duplicate-key check. The affected performance-oracle files
passed all 31 tests in the fixed runtime image with the final wheel.

The host-wide command was also executed: 2,864 passed, 450 skipped, nine failed
and four setup errors. It is not a clean full-suite result. All nine failures
reported the unavailable optional native extension in the host environment:

- `tests/performance/test_event_compat.py::test_compat_workloads_are_frozen_and_semantically_checked`
  (`0-2001`, `1-1`, `2-1334`, `3-232`);
- `tests/performance/test_workloads.py::test_event_oracle`;
- `tests/performance/test_workloads.py::test_event_oracle_rejects_state_time_and_order_corruption`
  (`state`, `time`, `order`);
- `tests/verification/test_evidence.py::test_non_cdr_artifacts_unchanged`.

The two `test_installed_container_inspection_is_offline` setup errors (Docker and
Podman) had the same missing-extension cause before container inspection began.
The other two setup errors were
`test_actual_release_distributions_install_without_host_packages` and
`test_actual_release_wheel_missing_cli_module_fails`: their shared wheelhouse
fixture could not obtain pinned `setuptools==80.9.0`. No tests, numeric tolerances,
golden data or production deadlines were weakened to accommodate those results.

The ordinary follow-up used the same final native wheel in both Rust arms. The
baseline imported the frozen installed Python package; the optimized arm imported
repository Python source, whose only product Python differences were the strict
scalar decoder and its physical-adapter call site. Three trials per Rust arm
alternated order (`baseline/optimized`, `optimized/baseline`,
`baseline/optimized`). One Python reference preceded them. There were no excluded
warmups, no timer/profile hooks, no concurrent test runs, and no change to the
90-second production deadline. CLI wall time excludes container startup and
post-trial independent semantic checks. The Python reference was retained after a
wrapper-only metadata check failure: older Python manifests omit Rust identity;
the corrected wrapper resumed without repeating that successful simulation.

| Arm | Ordinary samples | Wall times | Median |
| --- | ---: | --- | ---: |
| Python reference | 1 | 23.728 s | 23.728 s |
| Rust before scalar decode change | 3 | 41.571, 42.026, 41.969 s | 41.969 s |
| Rust with direct scalar decode | 3 | 37.111, 37.362, 36.487 s | 37.111 s |

The Rust median improved by 11.6%. The optimized Rust median is 1.56 times the
single Python reference observation; Python was not repeatedly measured in this
follow-up. Every trial passed exact event/assignment semantics and independent
analytic RC checks. All seven ordinary event, assignment, synchronization,
voltage, sampled-voltage, compressed probe and state artifacts are byte-identical.
The audit checks each selected engine and each Rust extension digest against the
final wheel. This remains a narrow Docker investigation, not repeated Python/Rust
qualification, Podman coverage, a broader probe/duration matrix or a default-engine
change. Further time-conversion or native framing work should be measured
separately rather than attributed to this small change.

One separate optimized diagnostic run completed in 37.133 s with matching output
hashes. Its frame-parse scope fell from 22.454 to 16.959 s across the same 4,042
calls; native `drain_at` was 6.408 s, full snapshots 0.791 s and ngspice advances
3.460 s. These single diagnostic observations support the targeted explanation
but are not additional ordinary samples. Frame parsing still dominates the
measured native execution and remains a candidate for further investigation.

The remaining host failure, `test_non_cdr_artifacts_unchanged`, also passed when
rerun with the final wheel in the fixed runtime image. Thus all nine host test
failures passed in the environment with the required native extension. The four
host setup errors remain disclosed above; this does not establish a clean full
qualification. Final document checks passed all 24 cases, and `git diff --check`
was clean.
