# Rust mixed frame JSON decoder investigation

Date: 2026-10-20. Classification: exploratory, not qualification.

Baseline: `ca06ef3` (frame-local exact time reuse). The preceding two performance
commits were pushed to `origin/main` before this follow-up. An independent tracked
source archive binds the measured baseline; the candidate uses the implementation
worktree with recorded source hashes.

## Requirement and scope

ADR-034 and `COSIM_PROTOCOL.md` retain exact physical time, bounded transfer,
strict consuming validation and unchanged arrival-first/same-time synchronization.
This change reuses JSON decoder setup within each physical frame. It changes no
native protocol, engine default, numerical tolerance, worker deadline, supported
frontend construct, event order or canonical output format.

## Diagnosis

The unchanged standard mixed workload uses 4,000,000 ticks, delay 10,000 ticks and
one scalar probe plus RC voltages. Investigation-only instrumentation partitions
the existing `_parse` body without removing/reordering its statements. It profiles
only this body and times construction of real `EventCommit` objects. The resulting
trace/state bytes match the candidate diagnostic run.

| Diagnostic scope | Baseline | Reused decoder |
| --- | ---: | ---: |
| Frame/header and JSON reads | 0.965 s | 0.742 s |
| Event coordinate/order validation | 0.217 s | 0.214 s |
| Commit validation and creation | 1.906 s | 1.888 s |
| Commit constructor, included above | 0.155 s | 0.156 s |
| Complete frame parser | 3.093 s | 2.850 s |

Commit validation is the largest overall group, comprising many mandatory checks;
JSON reading is the largest individual callable hotspot. The original `_json`
created duplicate-key/nonfinite callbacks and a new configured `JSONDecoder` for
every header or trace line. The candidate retains every JSON read and object
check while constructing one decoder per frame:

| Diagnostic count | Baseline | Candidate |
| --- | ---: | ---: |
| Frames | 449 | 449 |
| JSON documents decoded | 39,772 | 39,772 |
| Duplicate-key object-hook calls | 195,483 | 195,483 |
| JSON decoder constructions | 39,772 | 449 |

These scopes include instrumentation/profile overhead and are not ordinary wall
measurements or additive partitions of complete CLI execution. Constructor time
is included in commit validation/creation. The candidate diagnostic overlapped
semantic regression testing; neither diagnostic duration enters the ordinary
performance distributions.

## Implementation and consuming validation

The pure duplicate-key and nonfinite-constant callbacks are shared functions.
`_FrameJSON` creates one strict standard-library decoder for a single `_parse`
call and uses it for the header and all trace rows. Complete-document decoding
continues to reject trailing data. Byte decoding retains the prior
`json.loads` behavior through `json.detect_encoding` and `surrogatepass`, including
existing BOM/UTF-16/UTF-32 handling. Native canonical output remains UTF-8.
The generic `_json` helper used for external updates still calls `json.loads`
with the same callbacks. No decoder is shared between frames, threads or sessions.

Line splitting remains byte-based, preserving Unicode line-separator characters
inside valid JSON strings. Field/type checks, exact time decoding/reuse,
assignment/commit agreement, coordinate/order validation, snapshot checks and
sink/callback delivery order remain unchanged. A rejected frame cannot publish
partially validated records.

Tests cover supported values, duplicate nested/numeric keys, nonfinite constants,
trailing data, invalid controls/bytes, decoder recovery after rejection, independent
mutable results, negative-zero bits and byte encoding detection. Literal encoded
surrogates test the actual `surrogatepass` conversion in addition to JSON escapes.
A native split-frame test counts real decoder constructions only inside parsing
and verifies one per frame plus the correct final state. Existing corrupted-frame,
time-cache, physical-adapter and cosimulation/error parity tests remain required.

Evidence root: `artifacts/performance/rust-mixed-json-decode-20261020/`. It retains
baseline source, exact launch commands/image IDs, diagnostic profiles and scope
counters, ordinary outcomes, analytic checks and canonical output hashes.
Diagnostic hooks are not installed product code.

## Regression evidence

The existing `.github/workflows/ci.yml` fast compiler/runtime command completed
with 1,758 passes, 11 failures, 17 skips and 82 explicit CDR deselections. All 11
failures were Git/checkout contract or license checks in the minimal runtime
container; the exact 11 nodes passed on the host. This is split-environment
coverage, not a claim that the original container invocation exited successfully.

The native-backed focused invocation passed all 126 JSON-reader, frame-time,
corrupt-frame, physical-adapter and cosimulation/error parity cases. This includes
eight literal-surrogate encoding cases added after the CI invocation collected
its tests. The host reader invocation passed 37 cases and skipped only its one
native-only split-frame check, which passed in the focused native invocation.
Final native JSON/time/corrupt-frame checks passed 91 cases; documentation
checks passed 24 cases. Review found no implementation defect and prompted the
literal encoded surrogate coverage. No tolerance, golden data or consuming validation was weakened.

No native source changed, so the existing pinned Rust 1.75 wheel is reused. The
known baseline native CDR VCO capability failure and long native analog gates
remain separate; this bounded parser change does not requalify those gates or
claim a clean unrestricted whole-project test run.

## Ordinary comparison method

The Docker dense comparison runs Python, archived baseline Rust and optimized
Rust three times each, reversing arm order on the second repetition. Python and
optimized Rust then run three times each on the 16-probe workload in Docker, and
on both workloads in Podman. All launcher/trial runs are sequential, without
concurrent agent tests/builds or diagnostic hooks. No observations are excluded
as warmups; OS caches are not flushed. CPU/RSS are not measured.

Inputs, templates, analytic RC tolerances and native wheel are unchanged from the
[time-cache comparison](rust-mixed-time-cache-20261020.md). Dense inputs use
4,000,000 ticks, delay 1,000 ticks and one scalar probe plus RC voltage recording.
The 16-probe condition uses the same horizon, delay 10,000 ticks and 16 scalar
probes plus the voltage probe. It is a separate condition, not combined dense/
16-probe stress. CLI launch-through-exit wall time includes analog compilation,
verification and publication; container startup, input/probe preparation and
independent post-trial semantic checks are excluded. Production deadlines remain
unchanged. Actual engine selection/native hashes and seven canonical outputs
must agree with the saved evidence for every successful trial.

## Ordinary results

Each cell reports the median of three CLI wall observations in seconds. The
archived Rust baseline is measured only in the Docker dense condition; other
conditions compare candidate Rust with Python, not a paired optimization baseline.

| Launcher / condition | Python | Baseline Rust | Candidate Rust | Rust / Python |
| --- | ---: | ---: | ---: | ---: |
| Docker dense | 24.781 | 32.500 | 31.245 | 1.261 |
| Docker 16 probes | 9.039 | — | 9.741 | 1.078 |
| Podman dense | 24.931 | — | 31.806 | 1.276 |
| Podman 16 probes | 9.039 | — | 9.791 | 1.083 |

The paired dense Rust median improves by 3.86%. This is a modest incremental
improvement, not evidence that Rust mixed execution is faster than Python. No
engine-default change follows from this exploratory comparison.

All 27 ordinary trials completed within unchanged deadlines and passed independent
semantic/analytic checks. Seven canonical output files match byte-for-byte across
engines, repeats and launchers within each condition. The audit also verifies
actual engine identity and the native extension hash from the reused wheel.

The remaining diagnostic bottleneck is mandatory commit validation/creation;
further work should profile its individual checks and native frame preparation
before selecting another bounded change. Combined dense/16-probe stress, longer
horizons, CPU/RSS and CDR qualification remain outside this comparison.
