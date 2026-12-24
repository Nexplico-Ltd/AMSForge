# M7.2 Trace and Recording Qualification

Status: **Optimization unit incomplete; adoption criteria not met.** The bounded
recording and trace changes passed correctness, artifact, wall-regression and RSS
gates, but missed both frozen end-to-end improvement targets in Docker and Podman.
The target values remain unchanged. The implementation stays on the isolated
`m72-trace-recording` branch pending a separately scoped follow-up decision.

Control revision: `10c2ede10f1e71ff17cdc70afad9f019896a0261`.
Candidate revision: `407b5d8923204c19280ef963880bd338ad5174e9`.
The control is the pre-change baseline; the candidate includes validated per-sink
observation encoder reuse, cached exact-type `Observation` field metadata, and
bounded joined trace writes. The comparison helper and its tests are measurement
tooling, not production optimization behavior.

## Frozen targets and results

Each launcher ran the complete 112-trial matrix: 14 scenarios, one excluded
warmup, five ordinary repetitions, one instrumented and one profiled trial per
scenario. Matrices ran sequentially: control Docker, control Podman, candidate
Docker, candidate Podman. All 448 trials succeeded; no trial was replaced.
Ordinary wall medians below use the five ordinary samples. Improvement is
`1 - candidate/control`.

| Launcher | Scenario | Control median [Q1–Q3], s | Candidate median [Q1–Q3], s | Candidate/control | Improvement target | Result |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Docker | event-probes-16 | 11.599780 [11.548798–11.819722] | 10.950129 [10.933783–10.998012] | 0.943994 | ≤0.900000 | Miss; 5.60% faster |
| Docker | mixed-probes-16 | 8.991177 [8.986503–9.026248] | 8.731552 [8.723220–8.759492] | 0.971124 | ≤0.950000 | Miss; 2.89% faster |
| Podman | event-probes-16 | 11.507908 [11.450034–11.665462] | 11.128826 [11.094390–11.289757] | 0.967059 | ≤0.900000 | Miss; 3.29% faster |
| Podman | mixed-probes-16 | 8.839649 [8.828220–8.848515] | 8.784599 [8.751190–8.800339] | 0.993772 | ≤0.950000 | Miss; 0.62% faster |

The 5% all-scenario wall regression limit (`candidate <= 1.05 * control`) passed
for all 14 scenarios in both launchers. The RSS limit
(`candidate <= control + max(5% of control, 4 MiB)`) also passed for all 14 in
both launchers. The complete per-scenario medians, quartiles, five raw samples,
RSS distributions, availability counts and criterion results are in the
launcher comparison JSON files under the evidence root below. The comparators
return status `failed` solely because the primary improvement targets were
missed; they report every criterion individually.

## Compatibility and correctness

All four trial artifact manifests contained 2,153 files. A post-run SHA-256
recheck verified all 8,612 files with zero mismatches. Corresponding control and
candidate outputs were compared for all 224 trial pairs (all modes, both
launchers). Event and assignment traces, state, and compressed observation
recordings were byte-identical where produced. Mixed synchronization traces and
voltage exports were also byte-identical in this matrix. IR and origin-map bytes
differ only in the randomized private staging directory embedded in input
source/config paths. After normalizing that
directory alone, while requiring the exact frozen `inputs/<scenario>/source.vams`
or `bridges.json` path, all IR and origin-map contents match. All source spans
and input names remain present. The full raw and normalized hashes and path
counts are recorded in `artifact-comparison.json`.

Each mixed trial also passed the runner's existing independent synchronization,
full-horizon and analytic RC validation with the unchanged `1e-6 + 1e-4 *
abs(expected)` tolerance and 1 us configured step. Matching waveform bytes in
these runs are evidence for these pinned runs only; analog correctness continues
to be governed by the existing numerical checks.

On the final candidate revision, the installed smoke gate passed 4 tests; the
profile gate passed 22 tests; Docker and Podman native FST gates each passed 20
tests with required tools enabled and no skips. The affected pinned Python
3.12.3 suite passed 120 tests, covering all 111 performance tests and the seven
release packaging plus two shell/environment cases that failed in the initial
host-Python broad run. Final collected broad coverage reconciles 2,405 cases:
2,338 passed, 67 declared skips, and no missing cases. This is a composite
coverage record, not a single uninterrupted green broad run. The original broad
attempt and all nine environment/setup failures remain in the evidence; the two
PATH-dependent cases and seven missing-`ensurepip` packaging cases passed after
the environment was corrected. Skips include the documented optional CDR,
CP-PLL, XSPICE, unavailable host-native and deferred profile groups; required
container/native gates were executed separately.

Focused correctness evidence includes 324 recording-focused passes (4 skips,
3 deselected) and 350 trace-focused passes (5 deselected). The final comparison
timing-boundary tests rejected three malformed boundary variants before the
fix, and the corrected exact-boundary and malformed-provenance tests passed in
the 120-test affected suite. See the retained JUnit XML and logs for exact test
commands and case outcomes.

## Measurement provenance

Qualification used Python 3.12.3, lark 1.3.1, PyYAML 6.0.2 and pytest 8.4.2;
Intel Xeon E5-2690 v4, x86_64 Linux 6.8.0-146-generic, CPU affinity 0–55,
`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, ngspice 44.2, OpenVAF 23.5.0,
and the unchanged native library SHA-256
`a062c76bc35fa986f03f99b1cf706c541d999a917e83a0d1b7fca88170d90200`. Container
limits and all per-trial provenance are retained in each runner output.

| Launcher | Control image | Candidate image | Control matrix time | Candidate matrix time |
| --- | --- | --- | ---: | ---: |
| Docker | `sha256:cddc990d23db759af6698c459ba81bd336dcb4138288a294913956e05eb01f2f` | `sha256:58318ec8d138e93abc41e4dd60bf645cb8fea52c7cd1303ca45a1a7b7573ebaf` | 2,170.598 s | 2,132.554 s |
| Podman | `c6c4287eaeb7f83433dd6c585a32c4eeaabb7658d9ae4770cf9110d720a8d109` | `f9d4fb44beb21e5a64558f65ccd5aa23ca1d9009a61b61204f6622aa4b6b722c` | 2,158.460 s | 2,149.736 s |

Matrix time is orchestration elapsed time and includes input creation and
postchecks. The fixed per-trial timing boundary is `CLI launch to exit; excludes
inputs, plan preparation and postchecks`. The ordinary wall samples and RSS
measurements are process-tree measurements; RSS is a sampled concurrent sum,
not an exact unique-memory peak. Five samples are descriptive, and the host was
not guaranteed exclusive or cold-cache conditions. As a drift check only, each
fresh control scenario median was compared with its M7.1 accepted median without
pooling samples: the fresh-to-historical ratio ranged from 0.9490 to 1.0227 for
Docker and 0.9792 to 1.0186 for Podman. Revision, image and run-date differences
remain, so this historical contrast does not replace the paired fresh control.

## Evidence and review

Ignored local evidence is retained at
`artifacts/performance/m72-qualification/` in the main checkout. It is local
filesystem evidence, not an externally archived artifact. The primary files
are:

- `control/{docker,podman}/baseline/` and `candidate/{docker,podman}/baseline/`:
  raw trials, summaries, reports, inputs, simulation artifacts and provenance.
- `control/{docker,podman}/execution.json` and
  `candidate/{docker,podman}/execution.json`: exact launcher command, timestamps,
  revision, image identity, exit status and matrix elapsed time.
- `qualification/{docker,podman}-comparison.json`: full raw-sample comparison
  and individual target/regression/RSS results.
- `artifact-comparison.json` and `qualification/hash-recheck.json`: artifact
  equality evidence and verified manifest hashes.
- `qualification/final-coverage.json`, `candidate-final/`, and `qualification/`:
  test XML/logs, gate outcomes, collection reconciliation and execution ledger.

Control and candidate each recorded 2,153 artifact hashes per launcher. The
manifest SHA-256 values (manifest excludes itself) are:

- Control Docker: `5de4c9606b56da0a430b47d39ff594d61ebdc3dc92538fdba591c2c6ee75c054`.
- Control Podman: `741b691298d6f8eac10aa10c53ad9d8def147ce596eaef1584c26e2c8c5d18c4`.
- Candidate Docker: `1cdca2c4eb1f6b6d9b7a543b0994163f94ddfb071646065ae72b421c4979e678`.
- Candidate Podman: `2e2d9c999273c6cac971b5f6b2a255b567f62d4af199d4ae854d5701d0408423`.

The single independent reviewer found zero Critical and one Important code
finding: comparison records needed to require the exact frozen runner timing
boundary. Three regression cases failed before that fix and passed afterward.
The reviewer found zero Minor issues. The same reviewer checked the final
measurement evidence and agreed that the M7.2 performance goal was not met and
the incomplete status is correct. This follow-up assessed the evidence; it did
not repeat the code review or authorize changing the frozen targets.

The pre-existing persistent-close-error behavior can retain a private stage if
cleanup itself repeatedly fails; it does not publish a partial successful run.
This behavior is unchanged and remains a disclosed limitation. CDR and external
CP-PLL workloads remain outside this unit under ADR-028 and ADR-027. No general
simulator speedup, pure solver CPU claim, or broad native waveform byte guarantee
is made.

## Decision and next task

Do not mark this optimization unit accepted or change its targets. Preserve the
measured branch and evidence. A next M7.2 investigation should first use the
retained profiles and ordinary measurements to propose a separately scoped,
reviewable candidate capable of the frozen end-to-end targets; obtain that
design decision before expanding implementation scope. Keep M7.3 conditional
and unstarted.

## Addendum: recording re-read fast path (2026-12-20, not the formal matrix)

A paired re-measurement of the two frozen-target scenarios on current `main` found
`event-probes-16` just short of its target (ratio 0.911) and `mixed-probes-16` passing (0.795).
The measurement is indicative only: Nix environment, not Docker or Podman; Intel i3-9100F, 4
cores, not the Xeon of the original matrix; Python event arm (the runner always passes
`--event-engine python`); five ordinary trials per cell plus one excluded warmup; runs
sequential, not interleaved. The retained original evidence is not on this machine, so the
control revision `10c2ede` was re-run here as the paired control.

About 2.5 s of the 7.66 s event run is the parent re-reading and re-validating its own
64,048-row recording in `finish_project_recording`. The recursive structure walk in
`strict_document` (depth limit 128, node limit 100,000, cycles, non-string keys) was a large
part of it. For JSON text it cannot fire when the text has at most 100,000 characters and at
most 128 `[` and `{` characters, so the walk is now skipped under exactly those bounds and runs
unchanged otherwise. Every other check, including the stream digest and per-row validation, is
unchanged. A differential test against a frozen copy of the previous code
(`tests/probes/test_decode_equivalence.py`) covers the bounds, brackets inside strings,
duplicate keys, non-finite numbers and invalid UTF-8. An earlier attempt on the M8.2 gate
workload (record in `m82-boundary-measurement.md`) gained only 0.02 s on 6,107 rows; it made
the walk cheaper instead of skipping it.

| Scenario | Control `10c2ede` | `main` before | Branch | Branch/control | Target |
| --- | ---: | ---: | ---: | ---: | ---: |
| `event-probes-16` | 8.404 s | 7.798 s | 7.015 s | 0.835 | ≤ 0.90 |
| `mixed-probes-16` | 6.462 s | 5.271 s | 4.780 s | 0.740 | ≤ 0.95 |

Medians of five ordinary trials. The "before" column is a bracketing re-run of `main` made after
the branch run to show drift; an earlier `main` run gave 7.658 s and 5.135 s. The re-read alone
fell from 2.50 s to 1.85 s on one saved recording. Branch samples for the event scenario ranged
7.13 to 7.31 s against 7.77 to 7.93 s before. The compressed observation stream, `events.ndjson`
and the trace outputs were byte-identical between runs. `probe-recording.json` embeds hashes of
the plan and policy bytes, which contain run-specific input paths, so it differs between any two
runs of the same code and is not a usable byte comparison here.

This does not accept M7.2. Formal acceptance still needs the full 14-scenario matrix in Docker
and Podman against the unchanged frozen targets, and the Rust arm (the shipped default) is not
measured by this matrix.
