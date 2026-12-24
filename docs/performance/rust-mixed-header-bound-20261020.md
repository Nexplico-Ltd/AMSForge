# Incremental Rust physical header size accounting

Date: 2026-10-20. Classification: exploratory, not qualification.
Baseline: `685a28b`, whose product source matches `0fa99c3`.

## Requirement and diagnosis

ADR-034 and `COSIM_PROTOCOL.md` require bounded physical transfer, exact time,
strict trace/commit agreement and unchanged same-time synchronization. The
[preceding investigation](rust-mixed-commit-profile-20261020.md) found 53,356
header-bound calculations for 449 standard-workload frames. Each calculation
serialized a complete header with an empty commit array, despite existing
incremental accounting for the growing commit contents.

This change removes repeated normal-path header serialization. It does not change
the protocol, canonical frame renderer, byte/record/dispatch limits, worker
deadline, Python validation, coordinator, numerical tolerance or engine defaults.

## Implementation

A thread-safe `OnceLock` measures the empty conservative header once, using the
existing renderer with `horizon` status and maximum dispatch count. Each ordinary
bound check replaces the five one-digit counter fields, one hexadecimal sequence
digit and two four-byte null coordinates with their current encoded widths.
Public counter, trace-length and sequence fields are read on every check. Sequence
width uses the arbitrary-precision integer's bit count without string allocation.

The first/last coordinate JSON lengths are measured when `event` updates the
private coordinate values. These lengths have the same owner and update path as
the corresponding values; `Default` and `new` start with absent coordinates.
Complete frame rendering is unchanged. Error-bearing batches retain the previous
full header calculation because their error payload is publicly mutable and the
error path is not the repeated ordinary hotspot. Length sums remain saturating.

The reported bound remains equal to the previous conservative serialized size,
including commit-item commas and actual trace lengths. No looser approximate
bound or altered split policy is introduced.

## Tests and review

Six new native tests compare against the fully serialized conservative frame,
covering decimal counter/trace-length transitions, hexadecimal sequence widths,
large rational coordinates, first/last growth and shrinkage, escaping/Unicode,
commit growth, error replacement/clearing and external baseline/held-real records.
The oracle uses actual frame serialization rather than the new accounting helper.

One test counts real allocation/reallocation operations only on the current test
thread while repeatedly checking a populated batch. After fixed metadata warmup,
1,024 checks must perform zero allocations. The baseline failed this test with
43,008 allocations; its other five new semantic cases passed. The implementation
passes all six, and all 53 native tests pass with the pinned Rust 1.75 compiler.
The allocation counter exists only in the separate integration-test executable;
it is not part of the runtime wheel or ordinary benchmark.

Independent static review found no implementation defect in the size equation,
overflow handling, ownership/invalidation, `Default`/`new`, or mutable error and
public-field paths. It suggested optional additional interleaved/reset scenarios;
the existing tests already cover the individual mutations and fresh constructors.

## Ordinary measurement method

The baseline is an independent tracked-source archive. Baseline Rust uses the
previous uninstrumented native wheel; candidate Rust uses a newly built pinned
wheel from the changed source. Python product sources are identical between arms.
Actual engine/extension identity is checked against each arm's wheel.

Use the same dense and 16-probe inputs, analytic RC checks, 90-second worker
deadline, frozen runtime image IDs and CLI launch-through-exit timing as the
[JSON decoder comparison](rust-mixed-json-decode-20261020.md). Docker dense runs
Python/baseline Rust/candidate Rust three times each. Docker 16-probe and Podman
both conditions run Python/candidate Rust three times each. Reverse arm order on
the middle repetition. Run all 27 trials sequentially, without diagnostic hooks,
concurrent agent builds/tests or excluded warmups. CPU/RSS, combined dense/probe
stress, longer horizons and CDR performance remain outside this comparison.

Evidence root: `artifacts/performance/rust-mixed-header-bound-20261020/`. It retains
baseline/candidate hashes, exact launcher commands/image IDs, native build identity,
red/green native test logs, regression outcomes and per-trial semantic/output
checks. Seven canonical files must match across engines/repeats/launchers within
each condition. This remains exploratory evidence and does not alter defaults.

## Regression scope

The existing Rust mixed correctness CI selection passes 598 cases with three
optional skips against the candidate wheel. This covers Rust adapters, project
job/worker/publication protocols, engine selection, mixed/source-cross evidence,
probe inspection and installation contracts. Native-only tests pass all 53 cases.
The broader compiler/runtime CI selection is separate; these results are not a
claim of unrestricted native analog or CDR requalification.

The broader fast compiler/runtime invocation reports 1,766 passes, 11 failures,
17 skips and 82 explicit CDR deselections. The exact 11 failure nodes match the
preceding baseline record: checkout/Git, installed tool-version probing and tracked
license enumeration are affected by the minimal container environment. All 11
nodes pass on the host. This is split-environment evidence; the container command
exited unsuccessfully. An initial host node-list extraction truncated a parameter
containing spaces and collected no tests; its error log is retained. Correcting
the argument extraction allowed the exact full node IDs to run successfully.

No unrestricted native analog/CDR rerun is claimed. The known native CDR VCO
capability failure and long analog gates remain separate, and no tolerance,
golden/reference fixture or qualification limit is weakened.

## Ordinary results

Times are medians of three CLI launch-through-exit wall observations in seconds.
Only Docker dense includes the paired baseline Rust arm; the other conditions
compare candidate Rust with Python, not the optimization against baseline Rust.

| Launcher / condition | Python | Baseline Rust | Candidate Rust | Rust / Python |
| --- | ---: | ---: | ---: | ---: |
| Docker dense | 24.578 | 31.697 | 30.092 | 1.224 |
| Docker 16 probes | 9.037 | — | 9.537 | 1.055 |
| Podman dense | 24.680 | — | 29.893 | 1.211 |
| Podman 16 probes | 9.089 | — | 9.540 | 1.050 |

The paired dense Rust median improves by 5.06%. All observations remain in the
reported distributions. This modest incremental improvement does not make Rust
mixed execution faster than Python or justify changing defaults.

All 27 ordinary trials passed independent semantic/analytic checks. Seven
canonical output files match byte-for-byte across engines, repetitions and
launchers within each workload. Auditing verifies the actual engine and each
arm's native extension hash against its pinned wheel. Dense improvement was
reproduced on both launchers; Rust remains slower than Python in all four cells.
