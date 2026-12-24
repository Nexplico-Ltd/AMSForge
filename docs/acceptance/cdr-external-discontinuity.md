# CDR External-Input Discontinuity Qualification

The state-preserving native notification and final-value D2A batching are
implemented. Complete frozen CDR physical qualification is **not achieved**;
the Vctrl issue must not be described as resolved from the short probe alone.

The pinned source remains `80d22fc802557f8068d83637be905e1536e1c2a4`.
The production discontinuity patch SHA-256 is
`93bdcae8b731ff40b2aedc20e6fd3f2c240e21aad549121944a1ad495b4030a3`.
Native capability `external-discontinuity-v1` is separate from the unchanged
`circuit-scoped-save-none-v2` storage capability.

Local compiled pump/filter cases pass both nominal and refined profiles with
A2D and predeclared-stop boundaries, UP/DN release and overlap, repeated
pauses, real operating-point initial control voltage, and a constant-frequency
phase witness. The maximum RC error in the paired eight-case development
probe is 5.945e-13 V; maximum phase error is 5.785e-14 cycles. Existing budgets
remain 1e-6 V and 1e-6 cycles. The old A2D half-response is retained as an
explicit negative characterization.

Native notification/consumption snapshots preserve time, solution vectors,
and initialized history arrays byte-for-byte in the diagnostic observer build.
Actual retry iterations after injected rejection retain order one at both
notified boundaries. Repeated notification at one pause is consumed once;
notification at the existing 4 ns breakpoint preserves the production next
accepted timestamp compared with a fresh no-notification trial. An injected
invalid step does not advance.
The production library contains no observer instrumentation. Ordinary and
streamed histories and four alternating precision cases pass in each launcher.

Core execution revision `f663384b24bfb01547fb4601b248ad9e6f2f1aff` has passed
20 short physical tests per launcher, 20 storage lifecycle invocations per
launcher, physical RC feedback, pure analog in both profiles, derivatives,
mixed CLI, sampled voltage, and CP-PLL block gates. The initial broad host
working-snapshot regression passed 1644 tests with 55 optional native/container
skips. Mandatory container results are recorded separately from those skips.

Background validation exposed an existing wrapper polarity error:
`BGThreadRunning` reports `fl_exited`, false at start and true at exit. The
wrapper and fake ABI fixtures now interpret that value correctly. This has
focused RED/GREEN coverage and real background native checks in both launchers.
The synchronous core measurements retain their original execution revision;
they are not relabeled as tests of this later callback correction.
At execution revision `450aae823aa5d790477796e4259a5cac544a2e53`, the corrected
native synchronous/background API, compiled four-case precision lifecycle,
20 storage invocations per launcher, and physical RC feedback passed six
mandatory launcher tests in 230.37 seconds. Focused host synchronization,
shared-library, adapter and sampled-voltage checks passed 107 tests.

The callback-corrected host regression subsequently passed 1645 tests with
55 optional skips in 1853.26 seconds. This precedes the final review fixes.
An independent whole-branch review found three important issues: a relative
verified path could differ from the loader search path, background waiting
could return before the start callback, and retry/breakpoint observations
were insufficient. One RED/GREEN fix pass binds loading to the verified
absolute path, tracks pending background launches through start/exit, and
observes actual retries and paired breakpoint steps. Focused host coverage
passes 112 synchronization/shared-library/adapter tests. At execution revision
`8cadfc0a2b13b7cfdf7346e7c99b8f9ff2762147`, the post-review host regression
passed 1650 tests with 55 optional native/container skips in 1732.58 seconds.
Separate mandatory clean Docker/Podman native, background, compiled lifecycle,
20 storage invocations per launcher and RC feedback gates passed six tests
without skips in 257.70 seconds. Complete physical qualification remains stopped.

## Compatibility failure and CDR stop boundary

The first 10 ps nominal CP-PLL closed-loop execution did not finish its 40 us
horizon within the frozen 1800 second wall budget. No success directory was
published, and no lock or reference-correlation claim is available.

| Attempt | Execution revision | Wall time | Parent peak RSS | Last retained analog time |
| --- | --- | --- | --- | --- |
| Docker nominal-1 | `f663384` | 1800.020708 s | 49,168,384 B | 34.603662838 us |
| Parallel Podman nominal-1 | `f663384` | 1800.032528 s | 49,184,768 B | 34.996320392 us |
| Additional serial Podman nominal-1 | `450aae8` | 1800.020138 s | 49,401,856 B | 33.304957491 us |

All three stopped for wall time, not the 512 MiB parent RSS limit. The original
serial pytest controller continued into an additional Podman attempt after
the Docker failure; this execution-control mistake is retained explicitly,
not counted as a successful or necessary qualification trial. An intended
post-Docker-success interruption never fired because no success record existed.

The approved plan requires stopping at a compatibility qualification failure.
Consequently, no second nominal or refined CP-PLL execution completed, and
the new candidate's full three-run CDR gate was **not started**. There are no
new complete CDR Vctrl measurements, repeatability results, or refinement
results. The previous saved CDR Vctrl failure still verifies as failed, with
byte-identical repeated verification/report outputs and `not recorded`
discontinuity provenance. The local half-response correction is not proof
that the complete Vctrl issue is resolved.

## Read-only diagnosis and short throughput control

The retained staging trace tails show continued advancement near 33-35 us,
with ordinary event, sample and voltage output; they do not show an early
native solve failure. The timeout records alone do not identify the cause.

A diagnostic-only 500 ns CP-PLL prefix used unchanged project, bridges,
testbench and policy, with a shortened CLI horizon in new output directories.
It compared the retained original `90e8272` installed runtime and native
library against the corrected `450aae8` installed runtime, sequentially on
the same host. Baseline elapsed 27.427590 s; candidate elapsed 28.228236 s.
Voltage, assignment, sampled-voltage, event and synchronization files were
all byte-identical; the voltage SHA-256 was
`7fc6bdaf6b5eb6c606d04fa65ab28c503f8ce2e991285211de205cab2be27026`.
This one short pair does not demonstrate a material startup regression, but
cannot establish the cause or performance of the uncompleted 40 us suffix.
It is diagnostic evidence, not a replacement for the frozen closed-loop gate.

Next, isolate the long CP-PLL wall-time failure with a controlled same-host
baseline and retained CPU/I/O measurements, preserving the 1800 second budget.
Only after compatibility qualifies should the clean-image three-run CDR gate
measure all six frozen families and the complete stated refinement bounds.

## Native identities and retained evidence

The corrected runtime images are
`localhost/amsforge-cp-pll-ci:docker-8cadfc0a2b13` and
`localhost/amsforge-cp-pll-ci:podman-8cadfc0a2b13`. The pinned base digest is
`sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`;
OpenVAF is 23.5.0 and the shared library is ngspice 44.2, with one OpenMP thread.
The unchanged native build layer has actual library SHA-256
`a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e`
in Docker and
`4c86b1498213d57fe34823abe348b10f30b17bab07b787fc180888472b8dfe65`
in Podman. Actual image IDs and both copied binary capability blocks remain
in the launcher acceptance records; build-time-dependent native bytes are
identified individually, not assumed identical across launchers.

Upstream OSDI loading retains known `dlopen` handles after quit and suppresses
the same object. Lifecycle cases use byte-identical distinct model files per
new circuit, matching separately compiled project outputs. Repeated loading
of the same OSDI object after quit is not qualified.

Raw evidence is retained in the implementation worktree's ignored
`.superpowers/sdd/2026-10-01-cdr-external-discontinuity/`, including failed
diagnostic/harness attempts. `containers/` contains core compatibility and
both serial timeout attempts; `podman-closed-loop/` contains the parallel
timeout. `callback-corrected-containers/` contains the earlier native/storage
launcher gates. `review-clean-containers/` and
`post-review-summary.json` contain the final review-fix regression and clean
launcher identities; `review-docker/` and `review-podman/` contain actual-retry
observer evidence. `cp-pll-timeout-summary.json` and
`cp-pll-timeout-trace-tail.json` retain resource and last-record diagnostics;
`baseline-500ns*`, `candidate-500ns*` and `cp-pll-short-comparison.json` retain
the diagnostic control. Development observer, retry, invalid-step and legacy
negative cases remain separate from production qualification.
No reference data, tolerances, maximum step,
event grouping, solver precision, or golden inputs have been changed.

## Supervised full-horizon CDR follow-up (2026-10-03)

The clean installed `7504f1ad02b1fb1c7fe759f550cf7ec0fd54736e` candidate
passed the complete frozen CP-PLL compatibility gate on Docker and Podman:
7 tests passed in 5612.32 s. The two nominal 10 ps and one refined 2 ps 40 us
runs per launcher passed lock, correlation, determinism, convergence, canonical
artifact, 1800 s and nominal combined 512 MiB checks. See
[the supervised qualification record](cp-pll-throughput.md#supervised-mixed-project-qualification-on-the-four-core-host-2026-10-03).

The subsequent CDR gate used the original six sources, frozen bridges/testbench,
nominal explicit solver profile, full 4096 UI horizon and existing tolerances.
Both first nominal simulations completed and published validated source-execution
artifacts. Both physical tests then failed the control/Vctrl family; acquisition,
frequency, phase, recovered data and activity passed. Nominal-2 and refined runs
were not reached on either launcher. Complete CDR qualification remains
**not achieved**. Process supervision does not resolve this numerical issue.

| Launcher | CLI wall (s) | Time-tool max RSS (KiB) | Parent sampled RSS (bytes) | Worker sampled RSS (bytes) | Combined sampled RSS (bytes) | Vctrl failures / samples | Maximum Vctrl difference (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| docker | 201.584920 | 65396 | 41287680 | 66797568 | 130125824 | 3377 / 4097 | 0.041397241417 |
| podman | 212.193464 | 65844 | 41754624 | 67264512 | 136433664 | 3377 / 4097 | 0.041397241417 |

Time-tool max RSS is retained separately from the sampled concurrent process
accounting. Each run saved 4097 voltage-grid samples and 4096 recovered-clock rising
decisions. The first failed control sample is `control/228` at 228 ns; the
engineering limit is 0.001 V. Both launchers produced identical CDR observation
hashes:

| Observation | SHA-256 |
| --- | --- |
| `cdr-events.ndjson` | `28e8b278f0063312398fc1b8936a9fa632a21b2692242ae4cdd5b6642c9f166a` |
| `cdr-vctrl.ndjson` | `0d16ba8003ce8fa07744450246c27685d0418c89711d8f36df839a675c4022a0` |

The actual Docker/Podman library SHA-256 values are respectively
`142242e5a488f1efcd4b9d31d3dba5fc23591c12635ca424c5afb93428656f55` and
`bf3ea6c5705eaa688f818440f4d82c78fa74e571b3a2be5fbca334cc14902608`. Image identities are
recorded in the linked CP-PLL record and each retained CDR identity file.
Requested/observed native thread count was 1 before circuit loading.

The production venv intentionally contains no pytest. The first harness attempts
failed before simulation (missing pytest, then a legacy argparse shadow from a
system PYTHONPATH). They remain separately retained and are not numerical trials.
The corrected bootstrap appends pinned image test dependencies after venv/stdlib
paths, disables unrelated pytest plugin autoload and proves `amsforge.__file__`
is under `/opt/amsforge/venv`. Simulation children use that installed interpreter
with `PYTHONPATH=/workspace` and no mounted `src` package. The unchanged test is
`tests/integration/test_cdr_physical.py`; each launcher records its exact command.

A separate full 4096 UI diagnostic used retained installed baseline revision
`e56a167a3a19a1758962fa3db50f0ce4583b3f7c`, image
`localhost/amsforge-cp-pll-ci:diagnostic-e56a167a` (ID
`sha256:d161011d03cad6a2fc69d08771376836b1672b20e08baa11fc1f9089e9627daa`).
Its disposable overlay selects direct resume and `set num_threads=1`; it is a
numerical control, not a production safety/acceptance result. It completed in
201.712554 s. Captured input hashes and all eight semantic/observation streams
matched both supervised launchers: voltages, assignments, sampled voltages,
events, synchronization, raw CDR grid and the two exported CDR observations.
Native message logs differ because the supervised adapter adds policy readback.
This comparison establishes unchanged CDR numerical streams for the tested
inputs and dispatch policy; it does not resolve the control correlation failure.
Commands and hashes are retained as `cdr-baseline-4096ui*` and
`cdr-baseline-comparison.json` in the same task workspace.

Raw failed physical tests, repeated verification/report artifacts, solver audits,
input snapshots, resources and identities are retained in the isolated worktree
`.superpowers/sdd/2026-10-03-cp-pll-production-process-ownership/cdr-qualified-7504f1a/`.
The earlier harness directories `cdr-containers-7504f1a/` and
`cdr-installed-7504f1a/` preserve their startup errors. The compact measured
record is `cdr-summary-7504f1a.json`. Next, diagnose the control waveform beginning
at the first divergent/failed grid points using the saved exact event and native
observation streams. Preserve reference data, solver profiles, step sizes,
synchronization and tolerances; do not describe v0.4 acceptance as complete.
