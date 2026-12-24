# M6.2 recording and direct FST export acceptance

Status: Implemented and qualified for the documented supported subset in
[PROBES.md](../PROBES.md), with M6.3 still planned. This milestone adds
authoritative bounded recordings and offline CSV/direct FST export; it does
not qualify excluded CDR, external-source experiments, or unsupported probes.

## Qualification environment and results

The final clean implementation checkpoint is `3538f99`. It includes the
2026-10-14 owner-authorized integration of progress into main before final
qualification. Final verification was resumed on 2026-10-15 with isolated
Python 3.12.3, `requirements.lock`, pip 24.0 and pinned native FST helpers.
The `/tmp` environment was restored after restart; user system Python was not
modified. No tracked files were edited during container qualification.

| Gate | Result |
| --- | --- |
| Pinned broad regression, required container and FST flags | 2,086 passed, 67 skipped, 136 CDR-related deselections; zero failures/errors; 1,463.83 s |
| Required M6.2 installed FST and physical capture, Docker and Podman | All four passed within the broad gate; no skips |
| Dedicated Docker/Podman development/CI profiles and installed simulation | 22 passed; zero skips; 173.86 s |
| Final documentation/public API/distribution checks | 26 passed; zero skips; 0.88 s |
| Installed CSV and isolated metadata reader, Docker and Podman | Both passed; four observations each |
| Native maximum uint64 timestamp and component digests | Passed; exact `2**64 - 1`, four component digests verified |
| Actual rebuilt wheel and sdist inventory | All 13 recording Python modules present; no generated waveforms or native binaries |

The required M6.2 Docker and Podman capture/export tests must pass, rather than
skip. The broad suite delegates profile smoke to its dedicated stage. All skips
are reported below; passing the supported-subset gates is not a claim that
unconfigured optional experiments or all public-release requirements are met.

| Broad skip reason | Count | Qualification boundary |
| --- | ---: | --- |
| External CP-PLL sources not configured | 23 | External-source qualification is not claimed |
| Host native compiler/simulator unavailable | 24 | Applicable M6.2 physical fixtures run inside both required containers |
| Host ngspice shared library unavailable | 1 | Existing host integration; container gates remain required |
| Host pinned shared library unavailable | 1 | M6.2 RC host check; required container equivalent passed |
| Legacy crossing binary reserved for negative characterization | 2 | Legacy negative characterization not selected |
| Profile smoke delegated to dedicated stage | 6 | Covered by the separate profiles gate |
| Native XSPICE experiment image not selected | 8 | Experimental mapping qualification is not claimed |
| Separate source-cross image not selected | 2 | The M6.2 recording-specific source-cross/discontinuity checks passed in both required containers |

The 136 deselections follow ADR-028's exclusion of CDR from CI qualification.

## Recording, numerical and storage evidence

- Event-only capture retains uninitialized state and every commit, including
  equal-value writes, available delta/phase/order and actual bridge boundaries.
  Saved input hashes and strict worker capture validation prevent changed user
  files from silently changing a supervised job.
- Installed-package checks run outside the source checkout in both launchers:
  `probe export --format csv` and isolated-Python `RecordingReader` each preserve
  the four event observations, including the null/uninitialized initial value.
  Both import the installed `/opt/amsforge/venv` package. Installed direct FST
  exports are 465 bytes with matching SHA-256
  `9e70917a4f3928a8b040eea5dd7248deafdf5c92735874896b7610f066fff055`.
- Mixed sampled-project accepted-only recordings produce byte-identical
  `events.ndjson`, `assignments.ndjson` and `state.json` against baseline.
  Requested snapshots preserve exact discrete events, assignment times, bridge
  transfer counts and ordering. All modes have 33 assignment rows. The measured
  sampled-real maximum absolute difference is `1.3322676295501878e-15 V`, under
  the unchanged fixture policy `1e-9 + 1e-6 * abs(baseline)`.
- The requested policy captures 99 accepted analog rows, three requested
  snapshots (zero, 0.1 ns and 0.5 ns), ten clock commits and one initial row.
  Both launchers produced compressed observation SHA-256
  `2f59f95e744af5612172abd6e1e4aecd6fbb1f93280bc913ef6737ce4459d204`.
  Native float-hex time and exact requested rational time remain separate.
- RC accepted/requested capture has exactly equal recorded/baseline voltages
  under the existing analytic policy `1e-6 + 1e-4 * abs(expected)`. Native vector
  length remains one and retained sample history is empty. Source-cross and
  D2A-discontinuity arrival/phase values match the production bounded baseline;
  the existing phase limit is `1e-9` and source-root tolerance is `1e-15 s`.
- Streaming tests cover 100,000 and 1,000,000 rows with a buffer no larger than
  65,536 bytes and traced allocation peak below 4 MiB. A trillion-point requested
  grid remains lazy, below 65,536 traced bytes. Raw records are bounded to 1 MiB
  and metadata to 16 MiB. Native callback queues retain their existing bound;
  FST export retains only the current physical-time group's selected values.
- Independent libfst readback verifies hierarchy, aliases sharing handles,
  initial `x`, values, exact times and repeated byte identity. A fixture with
  10,000 transitions produces a 786-byte FST versus an equivalent 88,964-byte
  test-only VCD: ratio `0.0088350344`, approximately 113 times smaller.
  No production VCD conversion path exists. Actual native writer/readback also
  preserved timestamp `2**64 - 1`; unrepresentable times fail rather than round.

The mixed fixture is `tests/integration/fixtures/sampled_project` with its
captured project, bridge and deck inputs at the checkpoint above. Its unchanged
solver options are `reltol=1e-6 abstol=1e-12 vntol=1e-9 method=trap`, with
`.tran 1e-11 1e-9 0 1e-11`; the project qualification horizon is 500,000 ticks.
Baseline and accepted-only outputs have the same following SHA-256 values in
both launchers. Requested-mode discrete events retain the same event digest;
requested sampled-real assignment differences are reported numerically above.

| Baseline/accepted artifact | SHA-256 |
| --- | --- |
| `events.ndjson` | `4ab5c7a020066d3a71409464b4b1fe2df3056437e74ba13cfec2dac3207d79ac` |
| `assignments.ndjson` | `4d57b6b5b9ad1e9e7fd908cea9792b1368599946f3e4892afc03540e1c83202b` |
| `state.json` | `9e8b65e16e6b6663d7b43969624bc5de8c9706356439cef6055f05962abce04e` |

No golden data, numerical tolerance or production deadline was weakened.
Requested-only stops originally introduced extra sampled-real bridge commits;
the coordinator regression now proves capture-only stops do not execute those
bridge cycles. A storage-probe test now restores its own tracemalloc state,
preventing instrumentation leakage into unrelated timing/memory tests.

## Native identity and reproducibility

Official `gtkwave/libfst` source commit:
`518618135dea24344fb5499132e1d0da2e80dd7a`.
Source archive SHA-256:
`6c31dad3616c8f7eef7998e03fe282738a1627c6da36cb9781c8876ce0e9c204`.
Installed helper identities from both launchers agree:

| Component | SHA-256 |
| --- | --- |
| Writer | `ab41b4b384624d34aef09347d7c1fb65c8fa2591e57a87e075a2e7e3ea686e2e` |
| Independent reader | `73ade5021dbe1f442cde12cd9f3127d0120ee8428201ddc3d44ed6688bfdda8e` |
| libfst | `931902a409382d840567aaf97bfd08a55bfa020d6ee13fb9c2f19097bab496af` |
| License | `07871cf8ce65c7aa351b42c189d09d62a5bc536404205470b97b6da7ac864309` |

The profile fixes date/version and single-thread LZ4, requesting a flush every
4096 values. Native writer and reader run in owned subprocesses. Export metadata
records the actual verified tool identities and output/input digests.

## Independent review and regression corrections

One independent whole-branch review identified initial-record ordering, missing
native endpoint evidence, over-fine FST timescale selection and the native
execution CLI exit-code contract. All four were reproduced with failing tests,
fixed, and rerun successfully (seven reproductions RED; 30 focused tests GREEN;
182 probe/runtime/project regression tests GREEN). The exit-code item was
regraded Important because it affects the public contract. No minor findings
were deferred. The final broad gate checks the committed fixes together.

The previous broad attempt had 2,085 passes and one Docker fixture failure.
The fixture compiled OSDI on Docker's `noexec` `/tmp` mount; it now uses the
executable `/artifacts` mount, matching production. The earlier circuit-reuse
hypothesis was disproved and is not a supported lifecycle limitation. Fixture
process isolation follows supervised project ownership. A separate pre-existing
worker RSS race was fixed by separating resource snapshots from group liveness;
its focused supervisor suite passed without changing timeout semantics.

## Execution rulings, in chronological order

1. Use the managed native worktree. Cost: writes can require sandbox escalation.
2. Keep native inline execution and use the newly available independent final
   reviewer. Cost: reviewer availability can change.
3. Compare physical state and `physical_trace_bytes` instead of the legacy
   snapshot format, which cannot encode Fraction ticks. Cost: legacy formatting
   remains outside this milestone.
4. Cap observation rows at 1 MiB and metadata at 16 MiB. Cost: exceptionally
   large selections must be split across runs.
5. Permit initial locked host Python 3.13.5 smoke, with pinned 3.12.3 native
   qualification required. Cost: host-only differences need pinned validation.
6. Retain legacy pre-settle callbacks and add a separate lazy post-settle path.
   Cost: both acquisition policies require explicit provenance.
7. Reject requested D2A-dependent algebraic feedthrough when same-time re-solving
   is unqualified. Cost: some potentially observable models are rejected.
8. Isolate recording lifecycle in `recording/project.py`. Cost: another internal
   module to maintain.
9. Use bounded tab fields and hex-encoded UTF-8 names for the private C writer
   protocol, with independent NDJSON readback. Cost: transport differs from the
   plan's proposed NDJSON input.
10. Fix single-thread LZ4, headers and a 4096-value flush request. Cost: block
    overhead may reduce compression.
11. Overlap Task 8 with immutable image builds, while gating Task 7 on both
    launchers. Cost: container-only findings could require later adaptation.
12. Return the verified native identity from `write_fst` instead of mutating a
    frozen layout. Cost: the private return type differs from the plan.
13. Bound native finalization and readback to 120 seconds each. Cost: extremely
    large exports may need a configurable deadline in a future increment.
14. Compare requested-stop sampled-real values under existing numerical limits,
    with exact discrete events/times/counts. Cost: smaller real-valued differences
    can fall within tolerance; the measured maximum is disclosed above.
15. Derive FST scale from observed selected times; use exponent zero when only
    time zero exists. Cost: viewers may display coarser units; tick provenance
    remains available.
16. Fix the existing short-lived-worker RSS sampling race with separate resource
    and liveness snapshots. Cost: one extra `/proc` read per supervision loop.
17. Compare source-cross recording with the production bounded baseline and
    retain arrival voltage checks. The initial circuit-reuse rationale was
    refuted by the executable-mount diagnosis. Cost: this milestone does not
    additionally qualify the legacy unbounded-history comparison path.
18. Install isolated bare Python 3.12.3, locked dependencies and pip under `/tmp`
    so package-smoke child venvs inherit the correct base dependencies. Cost:
    temporary download/storage and restoration after restart.
19. Isolate physical fixture processes and compile OSDI on `/artifacts`. Cost:
    extra processes and temporary artifact storage, with no solver-limit changes.

## Reproduction

Use isolated Python 3.12.3 with `requirements.lock` and pip installed into its
base environment, and put that interpreter's bin directory first in `PATH`.
Set `AMSFORGE_FST_TOOL_DIR` to the pinned helpers' bin directory and
`AMSFORGE_REQUIRE_FST_TOOLS=1`. Start from a clean committed checkout.

```sh
AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 \
AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1 \
PYTHONPATH=src:. python -m pytest tests -q -r s \
  --ignore=tests/verification -k 'not cdr'
AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_PROFILE_PHYSICAL=0 PYTHONPATH=src:. \
  python -m pytest tests/container/test_container_smoke.py \
  tests/integration/test_container_simulate.py -k 'not cdr' -q
PYTHONPATH=src:. python -m pytest tests/release/test_packages.py \
  tests/release/test_package_smoke.py -k 'not cdr' -q
PYTHONPATH=src:. python -m pytest tests/docs/test_milestone_alignment.py \
  tests/probes/test_public_api.py tests/release/test_packages.py -q
```

## Scope and limitations

See [PROBES.md](../PROBES.md) for the public contract. FST selects recorded
`event_value` signals by default; every selected signal must use binary integer
values or initial unknown state. It projects final values at each physical
time; the authoritative compressed observations retain all same-time writes.
CSV retains analog and scalar observations. Single-source and analog-only
recording, unsupported encodings, inexact/out-of-range FST times, guessed phase,
interpolation, unqualified D2A algebraic feedthrough and missing time-zero
evidence fail explicitly. Legacy saved runs without the authoritative pair
cannot be exported. ADR-028 continues to exclude CDR CI. M6.3 remains planned.
