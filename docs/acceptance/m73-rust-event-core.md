# M7.3 Rust Event Core Investigation

Status: **M7.3 complete. ADR-030 adopts the optional event-only Rust engine on 2026-10-17 after revision `bdabc01` passed the final Docker and Podman qualification.** Python remains the default and reference implementation. Historical attempts are retained below.

Original implementation branch: `m73-rust-event-core` (merged into `main`). Base: `1d1e9f1`. Specification:
[M7.3 design](../superpowers/specs/2026-10-16-m7-3-rust-event-core-design.md).
Plan: [M7.3 plan](../superpowers/plans/2026-10-16-m7-3-rust-event-core.md).
M7.2 remains unaccepted; see [M7.2 acceptance](m72-trace-recording.md).

## What was implemented

- Optional distribution `amsforge-rust-runtime` 0.4.0 (PyO3, private protocol 2 since revision 2; revision 1 used protocol 1),
  not part of the required base wheel. The base wheel stays pure Python.
- Explicit `--event-engine python|rust`. There is no fallback: an unavailable
  extension, an ineligible program or an unsupported construct fails with a
  diagnostic and no output.
- Eligible input: event-only IR 1.2–1.7 and the recursively eligible legacy subset
  of project IR 1.10. IR 1.11/1.12, computed delays, delayed captured updates,
  extended/bitwise/ceil operations, multiple or change sensitivities and source
  cross events are rejected, including in unchosen branches, at their source span.
- Rust owns the exact queue (arbitrary-precision time/delta/sequence), checked
  32-bit integers, finite binary64 values including signed zero, process
  interpretation, edge subscriptions and bounded output batches (default 4096
  dispatches / 1024 records / 1 MiB). Real-to-integer conversion rejects, matching
  the Python reference.
- Public event traces, state, observations and compressed bytes match the Python
  reference per route. Saved manifests and recording provenance record the actual
  engine and validate offline without the live extension.
- Mixed and analog execution stay on Python. No Rust mixed acceleration exists.
- Performance tooling: engine-aware evidence, an M7.3 comparator
  (`scripts/performance/compare_rust.py`, which requires exact rustc/cargo 1.75.0
  and the `x86_64-unknown-linux-gnu` target in both matrices) and a sequential
  qualification helper (`scripts/performance/qualify_rust.py`).
- Packaging: locked reproducible build (`scripts/release/build_rust_runtime.py`,
  `docker/Dockerfile.rust-runtime`) with Rust/cargo 1.75.0 pinned in the builder.

## Executed gates (revision `1ba9114` unless noted)

| Gate | Result |
| --- | --- |
| Container installed smoke, Docker and Podman, eight cases | 8 passed, 0 skipped |
| Native FST toolchain tests (pinned tools) | 7 passed, 0 skipped |
| Container profile tests (`AMSFORGE_PROFILE_PHYSICAL=0`) | 22 passed, 0 skipped |
| Fresh offline sdist rebuild, twice, with clean optional install and native smoke | Passed; two rebuilds byte-identical |
| Focused suite with the pinned optional wheel | 532 passed, 5 skipped (see below) |

The five focused skips: four FST tests whose tools were not on that shell's path
(the same tests passed in the FST gate above) and one sdist-rebuild test needing
`maturin`, absent from the clean environment (it passed in the development
environment). The rebuilt sdist and wheel are not byte-identical to the first-build
archive (different source tree digest because the extracted tree contains
sdist-only files); the cause was not further investigated.

Defects found and fixed during qualification, each with a test that failed first:
the optional sdist could not be rebuilt from its own extracted source (duplicate
`PKG-INFO`); the comparator accepted a consistently wrong compiler or target pin;
the qualification helper rejected Podman's bare image identifier.

## Performance measurement

The frozen criteria are unchanged: `event-delay-1` and `event-horizon-200000` ordinary wall medians at most 0.80 of the control in both Docker and Podman; every one of the 14 scenarios at most 1.05 of the control in wall time and within control plus max(5%, 4 MiB) in RSS; same revision, image and binary for control and candidate. Results: attempt 1 (failed) and attempt 2 below. A first Docker control run for attempt 2 was cancelled by the operator after 7 minutes to try a candidate-only comparison; its archive is retained and it is not a result.

## Independent review

One whole-branch review (`1d1e9f1..e9973dd`) found no Critical defects and all five
Review Focus conditions held. Important: the adapter's resume across a forced batch
split had no direct test; a differential test was added (`test_adapter.py`, passes,
no code defect).

Minor findings (all fixed after the review, each with a test that failed first):

- Pending-error span follows the Python rule: the current statement span only for
  schemas 1.3-1.7, otherwise the process span (`test_error_parity.py`).
- Case labels are validated depth-first in source order, and watched-variable errors
  follow first-subscription order, matching the Python reference.
- Unsupported schema bumps, source cross events and multiple/change sensitivities are
  rejected at the offending node, trigger or cross descriptor span (`lower.py`).
- An extension identity change during a single-source run raises `RustEngineError`.
- A recording that claims a Rust event engine but has no `manifest.json` is rejected.
- Instruction-table rejections name the element and carry its source location.

The earlier unmerged branch `m73-review-fixes-wip` was not available on the second
machine; these fixes were re-implemented from the review findings.

## Attempt 1 measurement: Docker, revision `0e16e01` (failed)

Both Docker arms (Python control, Rust candidate) ran on a clean revision with the
same image: 112 of 112 trials succeeded in each. `compare_rust` status: **failed**.
The Podman matrices were not run.

| Scenario | Control median (s) | Rust median (s) | Wall ratio | RSS change |
| --- | --- | --- | --- | --- |
| event-delay-1 (primary) | 25.29 | 65.08 | 2.57 | +30.6% |
| event-horizon-200000 (primary) | 25.23 | 65.10 | 2.58 | +30.3% |
| event-probes-0 | 2.28 | 6.69 | 2.93 | +32.9% |
| event-center | 3.23 | 7.43 | 2.30 | +30.8% |
| event-probes-16 | 7.03 | 11.24 | 1.60 | +31.3% |
| event-horizon-2000 | 1.06 | 1.53 | 1.44 | +32.2% |
| event-delay-100 | 1.06 | 1.51 | 1.43 | +31.7% |
| seven mixed scenarios (Python in both arms) | 2.3-15.6 | same | 0.97-1.04 | -1.6% to +3.8% |

Primary targets (at most 0.80) and the event wall and RSS budgets were all missed.
Conditions: five ordinary samples per scenario; a VPN client used about one core of the
host throughout. The 2-3x difference is far outside that noise.

Cause (instrumented trial, `event-delay-1`): wire decoding 28.7 s, per-record replay
19.7 s, native `advance` 12.9 s and trace encoding 8.5 s, against a 34.0 s Python
control; 713 MB of tagged JSON crossed the boundary. The native engine itself is fast
(0.57 s measured alone); the boundary cost dominates. A revision 2 candidate with a
rendered-line boundary is approved and planned in
[the boundary optimization plan](../superpowers/plans/2026-10-17-m7-3-boundary-optimization.md).
Evidence archives are kept locally (not committed) with SHA-256 checksums.

## Attempt 2 measurement: revision `1586ab7` (rendered-line boundary)

Revision 2 follows the approved [boundary optimization plan](../superpowers/plans/2026-10-17-m7-3-boundary-optimization.md) and design addendum. Both launchers ran the official `qualify_rust` helper sequentially on a clean tree with one image per launcher (control and candidate share image, revision and binary), one excluded warmup, five ordinary repetitions, one instrumented and one profiled trial per scenario (112 per arm), 300 s outer and 90 s native budgets, 0.01 s sampling and `OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=1`. Mixed scenarios run Python in both arms by design.

**Measured: the frozen criteria were met in Docker and Podman.** Adoption is not decided by this record; it needs the owner's approval and an accepted ADR. Python remains the default engine.

### Docker

Comparison status: `success`. Primary targets (at most 0.80): event-delay-1 0.22, event-horizon-200000 0.22. Medians of five ordinary samples.

| Scenario | Control median (s) | Rust arm median (s) | Wall ratio | RSS change | Engine | Pass |
| --- | --- | --- | --- | --- | --- | --- |
| event-center | 3.28 | 1.37 | 0.42 | +0.8% | rust | yes |
| event-delay-1 | 25.62 | 5.67 | 0.22 | +1.9% | rust | yes |
| event-delay-100 | 1.05 | 0.92 | 0.88 | +2.0% | rust | yes |
| event-horizon-2000 | 1.07 | 0.93 | 0.87 | +2.0% | rust | yes |
| event-horizon-200000 | 25.41 | 5.68 | 0.22 | +1.3% | rust | yes |
| event-probes-0 | 2.29 | 1.30 | 0.57 | +0.6% | rust | yes |
| event-probes-16 | 7.04 | 5.57 | 0.79 | +1.3% | rust | yes |
| mixed-center | 3.80 | 3.85 | 1.01 | +0.1% | python | yes |
| mixed-delay-1000 | 14.93 | 15.54 | 1.04 | -0.3% | python | yes |
| mixed-delay-100000 | 2.60 | 2.60 | 1.00 | +0.2% | python | yes |
| mixed-horizon-2000000 | 2.79 | 2.78 | 1.00 | +0.4% | python | yes |
| mixed-horizon-8000000 | 5.59 | 5.83 | 1.04 | -0.1% | python | yes |
| mixed-probes-0 | 2.40 | 2.45 | 1.02 | +0.4% | python | yes |
| mixed-probes-16 | 5.31 | 5.40 | 1.02 | +0.3% | python | yes |

### Podman

Comparison status: `success`. Primary targets (at most 0.80): event-delay-1 0.26, event-horizon-200000 0.22. Medians of five ordinary samples.

| Scenario | Control median (s) | Rust arm median (s) | Wall ratio | RSS change | Engine | Pass |
| --- | --- | --- | --- | --- | --- | --- |
| event-center | 3.37 | 1.45 | 0.43 | +2.3% | rust | yes |
| event-delay-1 | 26.18 | 6.79 | 0.26 | +2.6% | rust | yes |
| event-delay-100 | 1.07 | 0.94 | 0.88 | +2.0% | rust | yes |
| event-horizon-2000 | 1.06 | 0.93 | 0.88 | +2.5% | rust | yes |
| event-horizon-200000 | 26.03 | 5.69 | 0.22 | +2.1% | rust | yes |
| event-probes-0 | 2.25 | 1.06 | 0.47 | +1.0% | rust | yes |
| event-probes-16 | 7.22 | 5.54 | 0.77 | +2.4% | rust | yes |
| mixed-center | 3.79 | 3.74 | 0.99 | -2.5% | python | yes |
| mixed-delay-1000 | 15.11 | 15.05 | 1.00 | -0.4% | python | yes |
| mixed-delay-100000 | 2.60 | 2.60 | 1.00 | -0.1% | python | yes |
| mixed-horizon-2000000 | 2.79 | 2.82 | 1.01 | +0.1% | python | yes |
| mixed-horizon-8000000 | 5.64 | 5.57 | 0.99 | +0.2% | python | yes |
| mixed-probes-0 | 2.39 | 2.37 | 0.99 | +0.3% | python | yes |
| mixed-probes-16 | 5.34 | 5.31 | 0.99 | -0.4% | python | yes |

Conditions and limits: a VPN client used roughly one core of the four-core host; five samples per scenario are descriptive; RSS is sampled process-tree memory. Short scenarios (event-delay-100, event-horizon-2000) are dominated by fixed start-up cost. Evidence archives and hash inventories are kept locally (git-ignored) under `artifacts/m73-evidence/attempt2/`; the raw trial directories were deleted only after the archives were verified.

Gates run on revision `1586ab7`: focused and broad suites (2545 passed, 77 skipped, 0 failed; skips are optional native, CP-PLL, FST-on-host, XSPICE and source-cross gates), container smoke 8/8, FST toolchain 7/7 in the image, container/profile tests 114 passed with 5 host-FST skips, cargo tests passing.

The independent whole-branch review and RC/synchronization reruns were subsequently completed; see the follow-up below. Mixed scenarios execute the unchanged Python path in both arms; event artifacts were checked for byte identity by the parity suite and the engine-toggle smoke. A host screen earlier measured event-delay-1 at 0.42 of Python (2,000 ticks) and 0.23 (20,000 ticks).

Revision 2 design: the native core renders the final trace lines from templates derived from the real sink encoders, returns a binary frame (private protocol 2) with only the commits a recorder watches, and the adapter validates batch-level invariants. Revision 1 evidence above is retained unchanged as attempt 1.


## Independent revision 2 follow-up (2026-10-17)

A fresh read-only review of `1d1e9f1..4f0db25` found no Critical issues and four
Important correctness issues:

1. A record could push a nonempty native batch over its byte limit; long valid
   identifiers then caused the adapter to reject the result.
2. Fixed numeric sentinels were also searched inside JSON strings, rejecting valid
   identifiers or mapped source paths that contained their digits.
3. A hard header limit rejected a single oversized watched commit, contrary to the
   existing oversized-record contract.
4. Without a recorder, the adapter skipped commit-sequence continuity validation.

Regression tests reproduced all four before the production fixes. The fixes
reserve a conservative next-step size before execution, include watched tuples
and header fields in the transfer budget, isolate numeric JSON tokens, admit
oversized single operations, and validate sequence continuity on every route.
The source-cross rejection now also has a construct-level source-span test.
An independent follow-up review found all four resolved and no new Critical or
Important issue; its additional 64 cases checked byte bounds and valid error
prefixes. This review does not qualify performance or accept adoption.

Independent gates on the measured `1586ab7` images passed in both Docker and
Podman: the 145-test synchronization/adapter/workload suite ran twice per launcher,
recorded RC and model-output source-cross tests ran in separate processes, and
three installed mixed trials (ordinary, instrumented, profiled) each checked
5,304 accepted samples through the exact 4 ms horizon. Maximum RC absolute error
was `2.4993975189513407e-7` V with unchanged `1e-6 + 1e-4 * abs(expected)` policy
and 1 us maximum step. Repeated synchronization artifacts and the mixed traces,
state and compressed observations were byte-identical across modes. These are
correctness checks, not new timing matrices.

Evidence: `artifacts/m73-evidence/attempt2/independent-gates-20261017/`, including
`driver.py`, exact commands/image identities, logs, XML, trials and `SHA256SUMS`.
The first attempt is retained separately as
`independent-gates-20261017-noexec-failed/`: the helper omitted `exec` on Docker's
`/tmp` tmpfs, so a compiled OSDI could not be mapped. Native diagnostics confirmed
this operational cause; explicitly executable bounded tmpfs and separate physical
test processes resolved it without compiler or runtime changes.

Post-fix host checks: the complete Rust boundary suite passed 177 tests, and
Rust 1.75.0 release tests passed 21 tests. The complete fresh-image qualification
is recorded below.

The review fixes change code after `1586ab7`; the performance measurements above
remain historical evidence and do not qualify the fixed code. The separate
`bdabc01` qualification below establishes the post-review result.

## Post-review qualification of `bdabc01` (2026-10-17)

**Outcome: all correctness and both-launcher performance gates passed. ADR-030
adopts the optional event-only engine. Python remains the default.**

Measured code: `bdabc0141e7b8d2bf4c6b2111af853b8e029a99c` (the four review fixes and
the source-cross span test). Subsequent repository changes are documentation only.
Both launchers used freshly built pinned images, one image and extension binary
for the control and candidate within each launcher. Rust/cargo 1.75.0, Linux x86_64,
and container Python 3.12.3 remain the qualified build/runtime scope.

| Gate | Final result |
| --- | --- |
| Host Rust boundary suite | 177 passed |
| Rust 1.75.0 release tests | 21 passed |
| Independent byte-bound and error-prefix cross-product | 64 cases passed |
| Focused suite | 608 passed, 5 skipped |
| Broad suite under the existing CDR selection rules | 2557 passed, 77 skipped, 136 deselected |
| Installed Docker/Podman engine smoke | 8 passed |
| Container profiles, physical profile gate disabled | 114 passed, 5 host-FST skips |
| Pinned native FST toolchain in the new Docker image | 7 passed |
| Independent synchronization/adapter/workload suite | 145 passed twice in each launcher |
| Separate physical recorded RC and source-cross checks | Both passed in each launcher |
| Installed mixed ordinary/instrumented/profiled checks | All 3 passed in each launcher |
| Official performance matrices | 112 successful trials per arm per launcher; 448 total |

The focused skips are four missing host FST tool checks (covered by the pinned
image gate) and one optional prebuilt-package inventory check for which
`AMSFORGE_RUST_PACKAGE_DIR` was not supplied. The source-only sdist rebuild test
ran successfully; the new wheels were built and exercised by the installed-image
smoke. The broad skips cover optional tools/fixtures and explicitly deferred
profile gates; CDR selection follows ADR-028. No numerical policy was relaxed.

Fresh independent mixed runs on `bdabc01` repeated the 4 ms, 1 us-step analytic RC
check: 5,304 accepted samples per trial and maximum absolute error
`2.4993975189513407e-7` V under `1e-6 + 1e-4 * abs(expected)`. Repeated synchronization
artifacts and the mixed traces/state/compressed recordings were byte-identical
across the declared runs/modes. These checks remain Python mixed execution.

The independent reviewer excluded performance/archive auditing, packaging, and RC
execution from its review seat; the parent completed those declared gates above.
No exhaustive proof over every binary64 value is claimed. The existing float
renderer and its differential qualification were unchanged by these fixes.

The frozen targets, all 14 inputs/scenarios, five ordinary repetitions, warmup,
instrumented/profiled trials, boundaries, thread settings, timeouts and RSS policy
were unchanged. No overlapping AMSForge qualification load was run during the
matrices. The shared workstation's VPN and other background applications were
left running; `pre-matrix-host.json` records a host snapshot. Results are descriptive
per launcher, and the Docker/Podman timing difference is not assigned a cause.

### Docker: `success`

Image: `localhost/amsforge-rust-ci:docker-bdabc0141e7b`.
Image identity: `sha256:ad9b147563c3ae102d3a9c7dba9507efb54d451c4139f04f348632c3e8fd4bf4`.

| Arm | Start (UTC) | Finish (UTC) | Elapsed (s) |
| --- | --- | --- | --- |
| control | 2026-10-17T06:16:16.037737+00:00 | 2026-10-17T06:39:28.816309+00:00 | 1392.78 |
| candidate | 2026-10-17T06:39:28.851311+00:00 | 2026-10-17T06:53:58.981032+00:00 | 870.13 |

| Scenario | Control wall median (s) | Candidate wall median (s) | Wall ratio | RSS change | Candidate engine | Pass |
| --- | --- | --- | --- | --- | --- | --- |
| event-center | 3.367 | 1.385 | 0.4114 | +3.09% | rust | yes |
| event-delay-1 | 25.822 | 5.838 | 0.2261 | +2.50% | rust | yes |
| event-delay-100 | 1.067 | 0.943 | 0.8835 | +2.01% | rust | yes |
| event-horizon-2000 | 1.079 | 0.953 | 0.8833 | +2.73% | rust | yes |
| event-horizon-200000 | 26.225 | 5.954 | 0.2270 | +2.90% | rust | yes |
| event-probes-0 | 2.106 | 1.108 | 0.5263 | +2.15% | rust | yes |
| event-probes-16 | 7.141 | 5.721 | 0.8012 | +1.91% | rust | yes |
| mixed-center | 3.885 | 3.835 | 0.9870 | -0.12% | python | yes |
| mixed-delay-1000 | 16.467 | 15.531 | 0.9432 | -0.05% | python | yes |
| mixed-delay-100000 | 2.640 | 2.691 | 1.0195 | +0.23% | python | yes |
| mixed-horizon-2000000 | 2.844 | 2.899 | 1.0193 | +0.24% | python | yes |
| mixed-horizon-8000000 | 6.037 | 5.759 | 0.9539 | +0.12% | python | yes |
| mixed-probes-0 | 2.384 | 2.449 | 1.0274 | -0.77% | python | yes |
| mixed-probes-16 | 5.378 | 5.489 | 1.0206 | +0.26% | python | yes |

Maximum wall ratio: `1.027367` (budget 1.05). All sampled RSS medians fit `B + max(0.05 * B, 4194304)` bytes.

### Podman: `success`

Image: `localhost/amsforge-rust-ci:podman-bdabc0141e7b`.
Image identity: `sha256:6c2a36469ebdcf21fff9bdff2c1e6d32da0e79e1f76694212f378494d261151a`.

| Arm | Start (UTC) | Finish (UTC) | Elapsed (s) |
| --- | --- | --- | --- |
| control | 2026-10-17T06:55:35.980885+00:00 | 2026-10-17T07:19:23.680456+00:00 | 1427.70 |
| candidate | 2026-10-17T07:19:23.789056+00:00 | 2026-10-17T07:35:13.432885+00:00 | 949.64 |

| Scenario | Control wall median (s) | Candidate wall median (s) | Wall ratio | RSS change | Candidate engine | Pass |
| --- | --- | --- | --- | --- | --- | --- |
| event-center | 3.504 | 1.693 | 0.4832 | +1.96% | rust | yes |
| event-delay-1 | 25.996 | 9.086 | 0.3495 | +2.25% | rust | yes |
| event-delay-100 | 1.072 | 0.968 | 0.9023 | +1.44% | rust | yes |
| event-horizon-2000 | 1.078 | 0.977 | 0.9062 | +2.61% | rust | yes |
| event-horizon-200000 | 26.592 | 9.345 | 0.3514 | +1.98% | rust | yes |
| event-probes-0 | 2.511 | 1.410 | 0.5617 | +1.54% | rust | yes |
| event-probes-16 | 7.547 | 6.027 | 0.7986 | +1.98% | rust | yes |
| mixed-center | 3.881 | 3.986 | 1.0270 | -0.40% | python | yes |
| mixed-delay-1000 | 16.636 | 16.866 | 1.0138 | +0.02% | python | yes |
| mixed-delay-100000 | 2.694 | 2.748 | 1.0199 | -0.28% | python | yes |
| mixed-horizon-2000000 | 2.923 | 3.009 | 1.0295 | +0.03% | python | yes |
| mixed-horizon-8000000 | 6.160 | 6.113 | 0.9922 | -0.29% | python | yes |
| mixed-probes-0 | 2.576 | 2.598 | 1.0089 | -0.33% | python | yes |
| mixed-probes-16 | 5.575 | 5.645 | 1.0126 | -0.16% | python | yes |

Maximum wall ratio: `1.029463` (budget 1.05). All sampled RSS medians fit `B + max(0.05 * B, 4194304)` bytes.

### Retained evidence and cleanup

`artifacts/m73-evidence/post-review-20261017/` (machine-local, git-ignored) contains
both official archives, comparisons with all five ordinary samples, copied
summaries/environment/execution metadata, `ordinary-samples.json`, gate logs/XML,
the independent gate inputs and outputs, the 64-case script, and exact driver/argv
records. `SHA256SUMS` inventories every retained evidence file. Each official archive
was decompressed and every file SHA-256 compared with its qualification manifest
before deleting the raw directory; inventories matched exactly.

| Archive | SHA-256 | Verified files |
| --- | --- | --- |
| docker-official.tar.zst | `1f9e2ce21e04133fd2b543199f83be094adeea80744ecadc2146ce7e206e6669` | 4307 |
| podman-official.tar.zst | `9aaeaf93626f02f7e4c7c78030b5ac67633d18a4725ee3e18b5201defdf8215b` | 4307 |

Older attempt 1 and attempt 2 archives were retained unchanged. Their remaining
`/tmp` raw duplicates were deleted only after every file and inventory matched the
corresponding archived data; verification reports are retained. An initial host
broad run used an incorrect Python PATH and a dirty checkout, and was stopped;
the final clean-checkout broad result above supersedes that operational attempt.
No unsupported construct, numeric tolerance, reference or golden data was changed.

## Adoption and closure

The owner's instruction to finish M7.3 authorizes the adoption recorded in
ADR-030. The qualified scope is the explicitly selected optional event-only Rust
engine; Python remains the default and reference implementation. Mixed and analog
execution use Python. M7.2 remains a separate unaccepted optimization.

Closure changes documentation only; the measured code revision remains `bdabc01`.
Both comparison reports, all 14 scenario pass flags, 112 trials in each arm,
gate XML totals and archive SHA-256 values were rechecked during closure.
Any later code change requires fresh qualification before extending these timing
claims. Release publication and remote push are separate operations.
