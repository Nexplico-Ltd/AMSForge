# CP-PLL native callback bridge investigation and probe design

**Status:** Proposed for review. Callback attribution is complete. This document
proposes an isolated feasibility probe, not production implementation or a new
accepted architecture decision. The reusable-worker plan remains stopped.

## Goal and preserved requirements

Find a measured route to the unchanged CP-PLL qualification: two nominal 10 ps
runs and one refined 2 ps run in both Docker and Podman, each at 40 us with
the 1800 s CLI budget, nominal 512 MiB parent RSS ceiling, and frozen reference,
lock, convergence, repeat-trace and cross-launcher checks.

Preserve every observation and its order, binary64 values, exact rational
timestamp normalization, A2D boundaries, sampled-real holds, D2A settling and
discontinuity notifications. Do not change solver settings, language support,
IR, coordinator ordering, tolerances, reference data, or source locations.
The relevant contracts are PRD M3.2 and the CP-PLL checkpoint, the architecture
streaming section, COSIM_PROTOCOL section 9.1, and ADR-016/022.

The immediate deliverable is an answer about feasibility and complete retained
measurement evidence. A successful probe would support a subsequent production
design. It would not qualify CP-PLL or authorize shipping the throwaway code.

## Completed callback attribution

Stable runtime source is `61cac28b4e96af86469323955af8f314d7c49e71`;
the investigation checkout was `95f0bac` with no source/test/benchmark/native
build diff. Its source tree object is
`a64e599986ad5a040b1dd38545f647326da0106e`.

The retained Docker image is
`localhost/amsforge-cp-pll-ci:docker-61cac28b4e96`, ID
`sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc`.
All four manifests recorded native SHA-256
`a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e`.
Python was 3.12.3 with `OMP_NUM_THREADS=1`. The retained upstream archive
matched the frozen SHA-256
`bb906feedef965b08937d779c510d0db6a8a1cbcc28b3ea3e53db70ab520921d`.

Four fresh 100 ns child processes characterized 10 ps and 2 ps, once with
counters and once with callback body timers. The external supervisor bounded
each child at 120 s. All children completed. Each run's five traces were
byte-identical to the corresponding retained stable-source 100 ns baseline.
Data/resume counts also matched that baseline; numerical callback counts were
identical between count-only and timed runs.

| Boundary | 10 ps calls, 100 ns | 2 ps calls, 100 ns |
| --- | ---: | ---: |
| Observation data | 16,196 | 55,950 |
| External voltage lookup | 64,848 | 223,864 |
| Time synchronization | 32,398 | 111,906 |
| External current lookup | 0 | 0 |
| Vector initialization | 2,031 | 2,031 |
| Synchronous resume | 2,030 | 2,030 |

The first data callback is at initialization. Observation transfer accounts
for approximately 14.28% of data/source/sync calls at either step. Source
queries and sync account for the other 85.72%. Call counts are not CPU shares.
Vector initialization occurs at every resume as well as initial loading, so
metadata must be revalidated at each initialization, not assumed immutable
for an entire circuit lifetime.

| During synchronous resume | 10 ps body thread CPU (s) | 2 ps body thread CPU (s) |
| --- | ---: | ---: |
| Observation data | 1.091748 | 3.547047 |
| External voltage lookup | 0.285408 | 0.943285 |
| Time synchronization | 0.152143 | 0.495137 |
| Vector initialization | 0.066537 | 0.075521 |
| Messages | 0.211110 | 0.221730 |
| Entire resume command, including callbacks | 3.378076 | 9.702981 |

Callback timers measure original Python bodies, including downstream adapter
and sink work, on the resume thread. They exclude native-to-Python entry/GIL
cost and instrumentation before the timer. Thread-local phase tracking excludes
asynchronous message callbacks from resume timing. The entire resume includes
these bodies: do not add its time to them. Removing a callback boundary would
not remove required per-row Fraction conversion, validation, or serialization.
The observation body's measured share of resume thread CPU was 32.3%/36.6%;
this is not a promised speedup or a proof that any proposed candidate suffices.

Count-only CLI walls were 9.702794/13.634020 s; timed CLI walls were
9.735849/15.904857 s at 10 ps/2 ps. These include setup and instrumentation
and are not candidate performance comparisons. Captured CPU quota was unlimited
and no throttled periods were reported. Host load differed between launches.

The initial driver wrongly required deterministic progress-message counts;
elapsed-time-dependent messages differed by one between the first two children.
The driver was corrected to compare numerical callback counts, retained both
completed children, and ran only the remaining two children. No numerical
failure occurred and no trace/reference data was changed.

Raw streams, logs, metrics, source attribution and the driver remain in
`.superpowers/sdd/2026-10-02-cp-pll-callback-investigation/`.
The characterization script SHA-256 is
`17e5f7c5d4982b29061d76bd02449d0b95b7efb51e0eba40f51563de792f6522`;
the corrected supervisor SHA-256 is
`700198fd9f3a58c130e28af7f0f5ec268f8ec312eeaaecde681859a03c7db842`.

## Native source findings

The pinned `sharedspice.c` invokes `SendData` from `sh_ExecutePerLoop` after
filling current vector values. `outitf.c` performs native breakpoint checking
before this dispatch. Retain that checking and native output schedule.
`getvsrcval` invokes a supplied external-source callback. `sharedsync` invokes
its registered limiter at native locations 0 and 1, preserving native retry,
rejection, final-time, and breakpoint handling around the callback.

Those existing callback slots accept C function pointers. A separate C bridge
can therefore be tested without modifying or rebuilding ngspice or adding an
ngspice export. This is a feasibility inference from the pinned callback ABI;
it has not yet been implemented or measured. Native copying and state lifetime
still require explicit tests and ownership.

## Alternatives and recommendation

1. **Combined C callback bridge, recommended for a probe.** Batch complete
   observations and handle the adapter's explicitly held D2A sources and simple
   sync-limit arithmetic in C. This targets more boundary crossings while
   keeping the existing solver and ngspice ABI. It needs an explicit eligibility
   contract and safe bridge lifetime.
2. **Observation-only bridge.** Smaller behavior scope and useful as a component
   experiment, but leaves 85.72% of the measured data/source/sync calls crossing
   into Python. It may still help because shared observation decoding scans
   vectors and costs CPU; its full benefit is unknown.
3. **New ngspice batch exports.** Integrates buffering with native output and
   command completion directly, but requires another solver-library build,
   downstream patch, ABI/capability records, and lifecycle qualification. Start
   here only if the existing ABI cannot support a correct bridge.

The failed worker probe provides no reason to bundle worker reuse into any
candidate. Keep per-resume thread creation unchanged to isolate the new variable.

## Proposed isolated probe

Build an experimental C shared object and Python overlay only in an ignored
diagnostic workspace. It is a single-session, subprocess-isolated probe with
explicitly copied ownership; never install it as the production backend or
describe its build as qualified. Record its source/compiler/build flags/binary
hash, existing native hash, overlay hash, inputs, source and image identity.

Use existing callback signatures. Keep message/status/exit/vector-init behavior
in Python. Test only the current real transient CP-PLL fixture; arbitrary
time-dependent external providers and general shared API use remain scalar.
No lambda inspection may infer that an arbitrary provider is held. The overlay
explicitly snapshots the adapter's validated ideal-source values while stopped.

The bridge owns copied binary64 source values, canonical selected-vector metadata,
and the current double sync limit plus an explicit active flag. Update source
values and the sync limit only before a native command begins; reject their
mutation while native work is active. Metadata is refreshed at native vector
initialization, with the old-layout drain barrier below. Never use a live Python
dictionary or retained native vector pointers as storage.
Preserve source batch validation, final-value comparison, and existing native
discontinuity notifications in the caller. Keep existing numeric equality for
discontinuity comparison; copy source bit patterns without canonicalizing
signed zero.

The source callbacks return the snapshot for the exact configured source name.
Unknown sources fail the probe explicitly. The sync callback implements exactly
the existing arithmetic: only at location 0, with an active limit, compute
`remaining = limit - actual`; replace delta only when `remaining > 0` and
`delta > remaining`. Return zero; leave native retry/final-time handling intact.
Compile without fast-math or floating-point contraction and compare results.

Observation callbacks copy every required time/value row, in original order,
into a bounded C-owned buffer. Capacity is
`min(1024, floor(1048576 / row_bytes))`, with a 1 MiB byte ceiling;
reject a layout that cannot fit a row. Drain on capacity and after every returned
native command. Metadata is revalidated on every vector-init callback and old
layout rows must be drained before a new layout is installed. Complex or
unrecognized probe layouts fail explicitly; normal shared callers retain the
existing scalar interface.

Python consumes each drained row through the existing adapter observation path,
retaining its validation, monotone filtering, exact endpoint normalization,
sampled snapshots, A2D processing, and canonical serialization. Drain the final
partial buffer before history release, clearing the sync limit, consuming samples,
accepting arrival, applying D2A updates, or considering successful close.
Do not decimate, aggregate, interpolate, or keep only the latest observation.

Capture bridge/callback errors explicitly and reject success after an error.
Do not let C buffer pointers escape their ownership barrier. A supervised child
that cannot return from native work is terminated externally at 120 s; do not
raise into the old adapter cleanup with native work active. This bounds the
probe and does not claim production cancellation safety.

## Verification and decision

First verify buffer boundaries, pointer reuse/copy isolation, column/name mapping,
held-value/source-name mapping, exact scalar sync results, and error propagation
with deterministic C/Python fixture tests. Real 100 ns runs at both steps must
preserve all five traces byte-for-byte, every native output row, source/sync
evaluation counts, resume counts, and thread-creation behavior. Count bridge
evaluations separately from remaining Python callbacks.

Then run three alternating baseline/candidate 500 ns pairs at each step, in
fresh externally supervised children, with no owned heavy job overlap. Preserve
the full native deck horizon and original configured 1800 s budget, shortening
only the diagnostic CLI horizon and selecting the matching 10 ps/2 ps step.
Record all trials, wall/CPU/RSS, host load and quota, buffer peak bytes, native
evaluation counts and Python callback counts. No profiling timers in speed trials.

Require complete trace/count agreement, bounded buffer storage, and candidate
median below baseline and at or below 22.5 s at both steps. Do not discard slow
trials or relax this conservative proportional readiness threshold. Failure
stops production implementation and retains the evidence; success permits a
separate production design, not a qualification claim.

Production would additionally need reviewed helper packaging and provenance,
explicit eligible-provider/circuit contracts, callback/native-buffer ownership,
safe active-call timeout/close and session admission, stream cleanup/publication
barriers, native lifecycle/storage tests, host regression, independent review,
and the unchanged six-run frozen qualification. The known foreground cleanup
hazard is not fixed by reducing callbacks or by using an external probe supervisor.

## Handoff

Review this proposal before creating the probe implementation plan. Continue
using native execution in this session as previously selected. No production
native bridge, new ngspice ABI, solver patch, or successful qualification exists
as a result of the completed attribution.
