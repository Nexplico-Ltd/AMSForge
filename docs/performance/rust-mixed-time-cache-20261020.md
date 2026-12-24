# Rust mixed frame-local time decoding investigation

Date: 2026-10-20. Classification: exploratory, not qualification.

Baseline: `cace94d` (`Reduce Rust mixed output framing and numeric decode overhead`).
The baseline source archive is retained separately from the implementation
worktree so subsequent commits cannot change the measured baseline.

## Requirement and scope

ADR-034 and `COSIM_PROTOCOL.md` require exact rational physical time, canonical
transport, bounded frames and unchanged same-time synchronization. This change
reuses already validated immutable `Fraction` values within a single physical
frame. It changes no native protocol, engine default, solver tolerance, deadline,
frontend construct, event order or public output format.

The previous [mixed investigation](rust-mixed-pilot-20261020.md) found frame parsing
still dominant after eliminating per-commit JSON round trips. This follow-up
isolates repeated time decoding before considering further native framing work.

## Diagnostic evidence

Investigation-only instrumentation counted time decoder calls inside each frame
of the standard workload: 4,000,000 ticks, delay 10,000 ticks and one scalar probe.
Both baseline and optimized runs consumed 449 frames. Neither diagnostic duration
is used in ordinary performance comparisons; the optimized counter run overlapped
semantic regression testing.

| Decoder | Baseline calls | Optimized calls | Sum of distinct keys per frame |
| --- | ---: | ---: | ---: |
| Hexadecimal wire time | 52,981 | 426 | 426 |
| Decimal trace time record | 104,333 | 426 | 426 |

The observed workload had at most one distinct time in each frame. The
implementation does not assume this: different nominal/effective times retain
separate exact keys, and tests exercise multiple distinct and huge rational
coordinates. Across both forms, actual decoder calls fell from 157,314 to 852.

## Implementation and validation boundary

Each `_parse()` allocates one `_FrameTimes` instance. Wire keys retain the exact
canonical hexadecimal strings; record keys retain exact numerator/denominator
integers. Cached values are immutable fractions. Type and shape checks run before
every lookup, including hits; this prevents Python bool/int and float/int key
collisions. A miss uses the existing complete canonical decoder and is stored
only after successful validation. Equivalent noncanonical representations do
not share a key with a valid representation. The strict enclosing JSON reader
continues to reject duplicate keys before consumption.

Caches are discarded after each frame and cannot grow across synchronization
boundaries or runs. Frame record/payload limits still constrain the transferred
records. Sink delivery, commit callbacks and snapshot agreement retain their
existing order and checks. No mutable transport object is used as a cache key.

Tests cover warm-cache invalid values, mutated input containers, noncanonical
rational/hexadecimal forms, huge exact coordinates, malformed later records in a
real frame, no output from rejected frames, and revalidation once per split frame.

Evidence root: `artifacts/performance/rust-mixed-time-cache-20261020/`. It retains
source hashes, baseline source, launcher commands/image identities, diagnostic
counts, ordinary outcomes, semantic checks and output hashes. Diagnostic hooks
are investigation-only and are not part of the installed product.

## Regression scope and environment limits

The unrestricted project command was executed in the frozen Docker runtime with
the pinned optional wheel and repository Python source. It was interrupted during
native analog physical testing after 403 passes, four skips and the existing
`tests/backend/test_cdr_native_vco.py::test_native_cdr_vco_compiles_and_toggles`
failure (500 transitions versus four). That native capability failure was already
reproduced on the branch base in the ADR-034 qualification; no native source,
solver tolerance or golden data changed in this time-decoding follow-up. The
interrupted invocation is not counted as a completed broad regression.

The existing `.github/workflows/ci.yml` fast compiler/runtime scope then completed:
1,720 passed, 19 failed, 17 skipped and 82 deselected. Eight failures were new
integration fixtures initially producing unsupported legacy IR 1.2. Adding an
inert edge process made those fixtures use supported physical IR 1.7. The
corrected frame-cache, corrupt-frame, physical-adapter and cosimulation/error
parity invocation passed all 88 cases. The other 11 failures were Git/checkout
contract and license checks in the minimal container; all 11 passed on the host.
The failing nodes and complete logs are retained. Replacing the failed cases once
therefore resolves the CI scope to 1,739 passes and 17 skips, with 82 explicitly
unselected CDR cases. This is split-environment coverage, not a claim that either
original container invocation exited successfully.

Host helper/document checks passed 52 cases with eight native-only cases skipped;
those eight ran successfully in the native-backed focused invocation. No native
code changed, so this investigation reuses the prior pinned Rust 1.75 wheel rather
than rebuilding an identical binary. Runtime extension hashes are checked in the
measurement audit. A code review found no implementation defect and requested
the real-frame corruption and split-frame lifetime tests described above.

## Ordinary measurement method

All ordinary trials use the same optional wheel. The Docker dense comparison
runs Python, archived baseline Rust and optimized Rust three times each; arm order
reverses on the second repetition. Python and optimized Rust then run three times
each on the 16-probe workload in Docker, and on both workloads in Podman. Launcher
runs are sequential, with no overlapping test/build tasks. No timer/profile hooks
are loaded, no warmups are excluded and OS caches are not flushed.

Dense inputs are the unchanged pilot workload: 4,000,000 ticks, delay 1,000 ticks,
one scalar probe plus accepted RC voltages, 32 scalar candidates, A2D hysteresis
and D2A feedback. The extra-probe workload uses the same horizon and source/deck
templates, delay 10,000 ticks and 16 scalar probes plus the voltage probe. It is a
separate condition, not a combined dense/16-probe result.

Wall time covers CLI process launch through exit, including analog compilation,
verification and publication. Container startup, input/probe-plan preparation and
independent post-trial semantic checking are excluded. CPU/RSS were not measured.
Every successful trial must pass exact event/assignment semantics and independent
analytic RC checks, then match the seven canonical trace/recording/state hashes
across engines, repetitions and launchers. Actual engine and native extension
identities are checked against manifests and the retained wheel.

## Ordinary results

Each Python/optimized Rust cell below has three successful ordinary trials.

| Launcher | Condition | Python median | Optimized Rust median | Rust / Python |
| --- | --- | ---: | ---: | ---: |
| Docker | Dense, one scalar probe | 24.327 s | 32.549 s | 1.338 |
| Docker | Standard density, 16 scalar probes | 8.937 s | 9.940 s | 1.112 |
| Podman | Dense, one scalar probe | 24.231 s | 33.009 s | 1.362 |
| Podman | Standard density, 16 scalar probes | 9.088 s | 9.891 s | 1.088 |

The additional three-trial Docker baseline Rust median was 38.313 s. Frame-local
time reuse reduced it to 32.549 s, a 15.0% improvement in this comparison. No
baseline-Rust speedup claim is made for the other cells, which compare the final
candidate only with Python. Across all 27 ordinary trials, exact event/assignment
and independent RC checks passed. All seven canonical outputs match across
engines, repetitions and launchers within each condition. The two counter-run
outputs also match each other.

Rust remains slower than Python in both tested conditions on both launchers.
Mixed defaults therefore remain Python; event-only default policy is unaffected.
These are three-repetition exploratory measurements without excluded warmups,
CPU/RSS qualification or a frozen broad performance gate. The dense/16-probe
combination, longer horizons, CDR performance and full architecture acceptance
remain outside this follow-up. Future work should profile remaining JSON parsing
and native frame-bound preparation separately, preserving the same semantic and
measurement controls.
