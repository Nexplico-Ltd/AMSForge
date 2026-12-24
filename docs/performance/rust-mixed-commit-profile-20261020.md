# Rust mixed commit validation and native framing investigation

Date: 2026-10-20. Product revision: `0fa99c3`.
Classification: diagnostic investigation, not optimization or qualification.

## Question and preserved contract

Following the [JSON decoder improvement](rust-mixed-json-decode-20261020.md),
identify remaining costs in Python commit validation and native frame preparation.
ADR-034 and `COSIM_PROTOCOL.md` require bounded transfer, strict trace/commit
agreement, exact time and unchanged same-time synchronization. This investigation
changes no product source, protocol, defaults, deadline, tolerance or golden data.

The probe uses the existing standard mixed RC workload: 4,000,000 ticks, delay
10,000 ticks and one scalar probe plus RC voltage recording. Three sequential
Docker invocations use identical inputs: Python scope clocks with the existing
native wheel, the same clocks with parse-only cProfile, and scope clocks with a
throwaway instrumented native wheel. These are single diagnostic observations,
not ordinary repetitions or a measured optimization comparison.

## Python validation partition

AST instrumentation retains every original `_parse` statement and its order,
adding clocks around seven groups inside the commit loop. The first invocation
has no cProfile, but still includes clock/counter overhead. It parses 449 frames
and creates 25,689 real `EventCommit` objects.

| Scope | Diagnostic seconds |
| --- | ---: |
| Frame/header and JSON decoding | 0.472 |
| Event coordinate/order validation | 0.077 |
| Complete commit validation and creation | 0.725 |
| Complete parser | 1.277 |
| Native `drain_at`, inclusive | 0.626 |
| Analog advance, inclusive | 0.770 |

The nested commit groups are:

| Commit group | Diagnostic seconds |
| --- | ---: |
| Shape and sequence | 0.067 |
| Numeric decoding and target/type validation | 0.116 |
| Wire coordinates, phase and time bounds | 0.151 |
| Assignment value/time/source agreement | 0.076 |
| Bridge and assignment coordinate agreement | 0.122 |
| Assignment fields and source identity | 0.040 |
| Construct and append real commit | 0.108 |

The groups are not an exhaustive zero-overhead partition: loop, clocks and
counter recording add time. The separately wrapped constructor takes 0.077 s,
included in construct/append. Inclusive caller/callee scopes must not be added.
The cProfile invocation expands complete commit time to 2.414 s and native drain
remains 0.638 s; profile durations must not be mistaken for ordinary runtime cost.
The result supports distributed validation cost, not removal of any check.

## Native framing

An ignored copy of `native/event-runtime` adds RAII clocks and aggregate call
counters to six methods in `physical_output.rs`; it exposes a private diagnostic
counter reader. Only this copy and its separately identified wheel are modified.
It is not installed into the host or committed as product code.

| Native method | Calls | Diagnostic seconds |
| --- | ---: | ---: |
| `bytes_bound` | 53,356 | 0.245 |
| `step_coordinate_bytes` | 53,356 | 0.055 |
| `event` | 13,634 | 0.035 |
| `assignment` | 25,712 | 0.150 |
| `push_commit` | 25,714 | 0.025 |
| `frame` | 449 | 0.084 |

Native counters cover all calls in the worker process, including temporary
external-record batches used to check bounds. They do not count only delivered
records. In particular, `read_output` emits into a temporary batch before emitting
the accepted record into the actual batch. `assignment` includes `push_commit`,
so these values are not additive. Timers/atomics also add overhead; no CPU/RSS
or internal native exclusive-time profile is claimed.

Source inspection explains the repeated work: `Session::advance` calls
`PhysicalBatch::bytes_bound` before each interpreter step. Each call builds and
serializes a complete header with an empty commit array, then adds the already
incremental commit-item byte count and trace lengths. Thus 449 frame emissions
perform over 53,000 header-size serializations. The previous incremental fix
removed quadratic reserialization of the growing commit array; this remaining
header work is a separate, bounded per-step cost.

## Recommendation and implementation boundary

Prioritize incremental native header-size accounting. Preserve the existing
conservative bound for `horizon` and maximum dispatch count, and retain complete
JSON serialization only when emitting an actual frame. Account for counter digit
widths, sequence width, first/last coordinate encodings and error payloads without
rebuilding an entire JSON object at every check. Cache only data whose owner
updates or invalidates it when those fields change.

This targets the largest individually measured avoidable native operation.
Replacing Python integer validation or specialized numeric decoding would be
smaller alternatives; bypassing trace/commit agreement would violate the contract.
The measured 0.245 s is not a promised saving: accounting still costs time and
the diagnostic overhead is not quantified. End-to-end benefit requires a separate
uninstrumented comparison before retaining an implementation.

Required follow-up tests should compare the reported bound against fully
serialized conservative frames as counts and coordinates grow, including decimal/
hexadecimal width transitions, escaped/Unicode identities, large rationals,
error frames, and external baseline/held-real batches. Existing split-frame,
oversized-record, corruption, A2D/D2A and same-time parity checks remain required.
Use the paired dense Docker baseline and then Python/candidate comparisons for
dense and 16-probe conditions on Docker and Podman, with unchanged deadlines and
seven canonical output comparisons. This document reports the investigation;
the proposed production optimization has not been implemented.

## Reproduction and evidence

Evidence root: `artifacts/performance/rust-mixed-commit-profile-20261020/`.
It retains `provenance.json`, exact launcher commands/image IDs, AST probe,
diagnostic native source/wheel/build identity, profile data, clocks, output hashes
and `audit.py`. Runtime image is the same fixed Docker image used previously;
native diagnostic build uses existing builder
`sha256:d315a3547ca440275c49915b2ef38a0d0d947a0e0cbec8b4f124d5d61f7782f1`,
Rust 1.75 and Python 3.12.3. The first build attempt used the runtime image and
failed because it has no Rust compiler; its failure log is retained. No simulation
trial failed or was retried. The diagnostic wheel has a different source/binary
identity and is never substituted into ordinary measurements.

All three runs pass independent analytic RC and event/assignment checks. Each
matches the seven prior canonical output hashes. The audit verifies the actual
Rust engine and extension hash against the appropriate wheel for every run.
Product source hashes still match `0fa99c3`. No new whole-project, CDR, Podman or
speed qualification is claimed; the prior known CDR/analog constraints remain.
