# CP-PLL throughput investigation

Earlier sections retain the investigation history. The supervised candidate
qualification at the end records a new CP-PLL checkpoint; CDR remains incomplete.
The frozen 40 us horizon, nominal 10 ps and refined 2 ps maximum steps, 1800 s
simulation budget, 512 MiB nominal parent RSS limit, reference data, and numeric
tolerances remain unchanged. See `cp-pll-adapted-closed-loop.md` for the earlier
accepted checkpoint and `cdr-external-discontinuity.md` for the failed later
qualification attempt.

## Baseline and bounded repair

The retained `localhost/amsforge-cdr:precision-90e8272` image was measured with
its installed package on the current host using the frozen full nominal runner.
It failed at 1800.016089 s, with 49,631,232 bytes parent peak RSS. Its final
native observation was at 35.173562201 us. Observed CPU quota was unlimited and
reported no throttling. The advancing trace does not indicate a native stall.
A brief diagnostic overlapped this run, so it is not a perfectly exclusive
environmental baseline. It does not establish when the historical throughput
changed or explain why the earlier accepted checkpoint was faster.

The bounded repair targets repeated sample-processing work: module-level time
serialization import, one float conversion per active rational limit, no
discarded Fraction at an exact forced endpoint, one normalization per selected
vector name, and no redundant copy of the fresh shared callback dictionary.
The adapter still owns its normalized snapshots; all observations and exact
rational timestamp identities are retained.

The separate latest-only/lazy-Fraction experiment was removed after it was
slower than this simple candidate. It is not part of the repair.

## Short diagnostics

These 500 ns runs used the pinned `docker-8cadfc0a2b13` image with source
mounted read-only through `PYTHONPATH`; they are not clean-image acceptance.
Each run made 10,158 synchronous resumes. The original project, deck, bridges,
and numerical policy were retained, with only the diagnostic CLI horizon
shortened.

| Runtime | Wall seconds | User seconds | System seconds |
| --- | ---: | ---: | ---: |
| Unmodified candidate source | 28.320752 | 26.818871 | 2.507023 |
| Simple repair | 24.936628 | 23.364057 | 2.083800 |
| Removed lazy iteration | 26.846475 | 25.498498 | 2.300464 |

All five traces were byte-identical between these runs:

| Trace | SHA-256 |
| --- | --- |
| `voltages.ndjson` | `7fc6bdaf6b5eb6c606d04fa65ab28c503f8ce2e991285211de205cab2be27026` |
| `assignments.ndjson` | `c3b82a8996429cbeee7503ddf7464e1ad4edf957a0dd737d2e55ab583eadb815` |
| `sampled-voltages.ndjson` | `be1a4075730a29e2335329601639e7e7a91466aa08356db131813eaa903687bc` |
| `events.ndjson` | `327f991ea9da237b5e9f5c6d4c44bd47b8c4ada6d12f5ae94a1c0fecc13ac1a2` |
| `synchronization.ndjson` | `e7b7a5c66094a1f46c77f658e64d581964cdb54234432fd4a222b4e957c7af76` |

The approximately 12% observed short-run improvement is not a full-run speed
guarantee. The predeclared conservative 22.5 s proportional diagnostic target
was not met. Setup costs, host load, later loop dynamics, and the refined step
prevent qualification by extrapolation.

A 100 ns diagnostic recorded 2030 resumes and 16,195 data callbacks. Python
3.12 profiling is interpreter-wide, and worker/join cumulative times overlap;
they must not be added as independent CPU contributions. Raw diagnostics are
retained locally in `/tmp/amsforge-cp-pll-debug-20261001` and the ignored
`.superpowers/sdd/2026-10-01-cp-pll-throughput` task ledger.

## Qualification status

The simple candidate is commit
`61cac28b4e96af86469323955af8f314d7c49e71`. Focused semantic regression tests
passed (147 tests), and independent final review found no remaining critical or
important issues. The full host suite passed 1652 tests with 57 optional skips
in 1731.86 s. Those skips are not native qualification.

The required clean committed Docker/Podman execution completed with **2 failed,
11 passed** in 3816.82 s. The six native discontinuity lifecycle and scoped
storage/RC-feedback cases passed. The other five passing cases checked frozen
inputs and required-launcher failure behavior. Both closed-loop cases failed
their first nominal run:

| Launcher | Wall seconds | Last retained native time (us) | Parent peak RSS (bytes) | Result |
| --- | ---: | ---: | ---: | --- |
| Docker | 1800.017969 | 36.837178659 | 49,115,136 | Wall timeout |
| Podman | 1800.026873 | 34.223351288 | 49,258,496 | Wall timeout |

The runner terminated each CLI with return code -15 under the unchanged
1800 s budget. Both parent RSS values were below the nominal 512 MiB ceiling;
separate cgroup peaks were 3,055,337,472 and 2,842,476,544 bytes respectively.
Final retained times come from incomplete private observation streams, not
completed run manifests. No lock or reference correlation result was computed.
Neither launcher started nominal-2 or the 2 ps convergence run after its first
nominal failure, so repeat determinism, refined agreement, and cross-launcher
canonical agreement remain unqualified.

| Identity | Docker | Podman |
| --- | --- | --- |
| Image | `localhost/amsforge-cp-pll-ci:docker-61cac28b4e96` | `localhost/amsforge-cp-pll-ci:podman-61cac28b4e96` |
| Image ID | `sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc` | `1d553b801dbaafe869949a9050a6a8e7036b5cce1402153fb7b24d68cdcff39c` |

The saved environment manifests identify the candidate revision and clean
source state. The required command was:

```sh
env PYTHONPATH=src:. AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 pytest -q -s \
  tests/integration/test_container_cp_pll_closed_loop.py \
  tests/integration/test_container_ngspice_discontinuity.py \
  tests/integration/test_container_ngspice_storage.py \
  --basetemp=.superpowers/sdd/2026-10-01-cp-pll-throughput/qualification-61cac28
```

This command's initial collection attempt omitted the checkout root from
`PYTHONPATH`; it was corrected before any physical run. Raw failed stages,
resource reports, environment manifests, and native probe artifacts remain in
the ignored qualification directory. The resource/time summary is retained
as `qualification-summary.json` in the task workspace.

The bounded repair does **not** resolve the CP-PLL wall-time failure. Larger
runtime changes need a separately reviewed design and measured evidence before
another full qualification attempt. A dedicated reusable resume worker is one
candidate; its timeout/cleanup ownership and actual speed benefit must be
established. Native observation batching has a broader ABI and provenance
scope. Neither approach is implemented or qualified here. Full CDR execution
was not rerun and remains outside this immediate CP-PLL repair scope.

## Reusable worker feasibility experiment

The user approved the reusable-worker specification (`b9f6864`) and its
implementation plan (`941af9d`). Stage 1 is a disposable diagnostic overlay;
production lifecycle changes are conditional on its measured readiness. The
specification fixes that readiness before measurement: all five traces and
native resume/data counts must match, one worker must be reused, and the
candidate median 500 ns wall time must be lower than the baseline and at or
below 22.5 s for **both** 10 ps and 2 ps. This includes setup costs and is a
conservative diagnostic threshold, not full qualification.

The experiment used the retained Docker image
`localhost/amsforge-cp-pll-ci:docker-61cac28b4e96`, ID
`sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc`.
Its identity was checked before and after measurement. The native library
SHA-256 was
`a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e` in
every completed manifest. Read-only mounted source at `941af9d` has no
`src`, `tests`, or `benchmarks` diff against stable `61cac28`; both source
trees have git object `a64e599986ad5a040b1dd38545f647326da0106e`.
The mount and monkeypatch overlay make these diagnostic runs, not clean-image
acceptance. Python was `/usr/bin/python3`, version 3.12.3, with
`OMP_NUM_THREADS=1`. The overlay SHA-256 was
`17cfc7b74f7f7931084b2553b27292aed23db90d5ee3e56f03f3a7f10ea0a2dd`.

The overlay changes only synchronous resume dispatch: one thread executes
each request and signals completion after native command/callback return.
The caller retains original stop setup, history release, and sample
consumption. Instrumentation in both variants counts resumes, data callbacks,
history releases, and thread starts, and checks actual Thread object identity
and maximum native concurrency. It includes the initial data callback in its
count. No profiling was enabled.

Each variant ran in a fresh child process supervised externally at 120 s.
A hung child would be terminated externally instead of raising into the
baseline's unsafe active-call cleanup; no child timed out. These runs do not
test the proposed production timeout/cleanup protocol. The diagnostic CLI
horizon alone was shortened; 2 ps also uses the matching refined deck/bridge
step, as in the existing refined runner. The native deck horizon remains
40 us and the configured wall timeout remains 1800 s. The frozen policy,
sources, reference data, and tolerances were unchanged.

Four 100 ns characterization runs completed first. At each step, baseline and
candidate had byte-identical voltages, assignments, sampled voltages, events,
and synchronization streams, matching counts, and native concurrency one.
Then three paired 500 ns trials per step alternated baseline/candidate order:
baseline first in pairs 1 and 3, candidate first in pair 2. No owned builds,
regression suites, or other simulations overlapped. Host one-minute load
samples ranged from 8.869 to 30.272; host variability and instrumentation
remain limitations. Captured cgroup CPU quota was unlimited, and every
recorded pre-run CPU counter had zero throttled periods.

| Step | Pair | Baseline wall (s) | Candidate wall (s) |
| --- | ---: | ---: | ---: |
| 10 ps | 1 | 25.062134 | 26.974641 |
| 10 ps | 2 | 29.397799 | 27.783559 |
| 10 ps | 3 | 30.178449 | 34.400902 |
| 2 ps | 1 | 49.501694 | 55.502104 |
| 2 ps | 2 | 50.245120 | 52.926163 |
| 2 ps | 3 | 49.201222 | 54.926477 |

| Step | Baseline median wall (s) | Candidate median wall (s) | Observed median change | Readiness |
| --- | ---: | ---: | ---: | --- |
| 10 ps | 29.397799 | 27.783559 | -5.49% | Failed 22.5 s threshold |
| 2 ps | 49.501694 | 54.926477 | +10.96% | Slower and failed 22.5 s threshold |

No slow trial was discarded. The nominal candidate won only one of its three
pairs despite its lower unpaired median; the measurements do not establish a
reliable nominal speed improvement. The refined candidate was slower in all
three pairs on this host.

| Step / variant | Median user CPU (s) | Median system CPU (s) |
| --- | ---: | ---: |
| 10 ps baseline | 27.296011 | 2.386071 |
| 10 ps candidate | 26.031114 | 0.797735 |
| 2 ps baseline | 46.603160 | 3.168877 |
| 2 ps candidate | 52.306314 | 1.859453 |

Parent peak RSS across all 16 runs ranged from 47,591,424 to 49,082,368 bytes.
These short-run resource results are not full-horizon RSS acceptance.

All six 500 ns pairs preserved all five traces byte-for-byte. Each run made
10,158 resumes and 10,158 history releases, with 80,886 data callbacks at
10 ps and 279,790 at 2 ps. Native concurrency was one. Baseline thread starts
were 10,158; the candidate started one thread and used that same Thread object
for every resume. Native and captured input identities matched within every
pair. The nominal trace hashes match the earlier short-diagnostic table;
refined hashes are:

| Refined trace | SHA-256 |
| --- | --- |
| `voltages.ndjson` | `26cc148f369f8636f3e532b281422da75a57ae7d33c7d1132494696c6b5405cf` |
| `assignments.ndjson` | `faa20b5cf3f01373b4a3bd658db401c63521335443ea03dae059bd587c69b51e` |
| `sampled-voltages.ndjson` | `2d1e374d72300aa141b6b7d8d420a7962c82d1b1b367e782fe1758671556ef00` |
| `events.ndjson` | `327f991ea9da237b5e9f5c6d4c44bd47b8c4ada6d12f5ae94a1c0fecc13ac1a2` |
| `synchronization.ndjson` | `462a89d3e4c1947fccf13d552e57abf52568a757403556c74660d1177d7d5cc0` |

The supervisor exited with status 1 because readiness failed. A separate
verifier exited with status 0 after reconstructing every pair comparison,
count, manifest horizon/step/budget, script digest, median, and readiness result
from the retained files. Verification of failed evidence does not mean the
readiness gate passed.

Scripts, raw streams, per-child logs/resources, `readiness.json`,
`verified-summary.json`, image/source identity, and the progress ledger remain
under `.superpowers/sdd/2026-10-01-cp-pll-resume-worker/`. Reproduce the matrix
inside the same pinned image with `/workspace` mounted read-only, the workspace
mounted read-only at `/probe`, and a fresh writable directory at `/artifacts`:

```sh
env PYTHONPATH=/workspace/src:/workspace OMP_NUM_THREADS=1 \
  python3 -B /probe/measure.py --output /artifacts
```

The approved Stage 1 stop condition was reached. No production reusable worker,
session-admission change, or cleanup/publication change was implemented. No
new full CP-PLL gate or full host suite was run for this documentation-only
production diff. The earlier qualification failures remain unresolved; the
results do not justify another 40 us attempt or extrapolation to full refined
throughput. A different architecture, such as native observation batching,
needs separate design review and measured evidence before implementation.

Independent read-only review found no Critical or Important evidence issues.
It additionally checked actual source/input hashes and alternating execution
order, which the standalone verifier does not fully reconstruct itself. That
automation gap is a deferred Minor; it did not change this experiment's result.
The external supervisor's abnormal termination path was not exercised because
all children finished normally. Production cancellation/cleanup, full-horizon
qualification, long-run RSS, and Podman/CDR performance remain untested here.
Historical image checks and owned-job non-overlap rely on the executor's saved
identity, tool results, and ledger; review cannot independently reconstruct
those past conditions. No conclusion of universal worker slowdown or full-run
speed benefit is warranted.

## Callback attribution on 2026-10-02

Four fresh 100 ns diagnostic children measured the unchanged stable runtime
at 10 ps and 2 ps, each with count-only and callback-body timing modes. All
five traces matched the corresponding retained stable-source characterization
byte-for-byte. Native data/resume counts matched, and numerical callback counts
were equal between count-only and timed modes. Configured solver, 40 us native
deck horizon, 1800 s budget, sources, policy, references and tolerances remained
unchanged; only the diagnostic CLI horizon was 100 ns.

| Callback | 10 ps count | 2 ps count |
| --- | ---: | ---: |
| Observation data | 16,196 | 55,950 |
| External voltage lookup | 64,848 | 223,864 |
| Time synchronization | 32,398 | 111,906 |
| Vector initialization | 2,031 | 2,031 |
| Synchronous resume | 2,030 | 2,030 |

Observation transfer represents about 14.28% of data/source/sync callback
invocations, while its measured Python body accounts for 32.3%/36.6% of timed
resume thread CPU at 10 ps/2 ps. Counts are not CPU shares; callback-body timers
exclude native-to-Python entry cost and include downstream validation and trace
serialization that must remain. The encompassing resume time includes callback
body times, so they cannot be added as independent costs or treated as a
guaranteed speed improvement. No optimization candidate was run in this phase.

An initial driver assertion included elapsed-time-dependent progress message
counts and failed after both 10 ps children completed with identical data.
The driver was corrected to compare numerical callback counts, reused those
completed children, and ran only the two remaining 2 ps children. The corrected
driver completed successfully. Frozen input hashes and all four manifest
horizons, steps, script identities and trace comparisons were verified.

The existing native callback signatures can accept a separate C bridge without
new ngspice exports. The next proposed experiment combines complete observation
batching with explicitly held D2A values and the existing sync-limit arithmetic;
observation-only batching and new native batch exports remain alternatives.
See the [attribution and proposed probe design](../superpowers/specs/2026-10-02-cp-pll-native-bridge-design.md)
for identities, timing limitations, source findings, eligibility and stop gates.
Raw evidence is retained under
`.superpowers/sdd/2026-10-02-cp-pll-callback-investigation/`.

At the end of attribution, this proposal was not implemented or qualified. The failed reusable-worker plan
remains stopped; full CP-PLL and CDR qualification remain unresolved.

## Isolated native callback bridge probe on 2026-10-02

The approved [probe design](../superpowers/specs/2026-10-02-cp-pll-native-bridge-design.md)
and [implementation plan](../superpowers/plans/2026-10-02-cp-pll-native-bridge.md)
were executed in the ignored diagnostic workspace. A separate C shared object
occupied the existing data, voltage-source, and sync callback slots on the first
native initialization; ngspice itself was not patched or rebuilt. It copied
every selected observation, used explicitly held validated D2A values, and
implemented the existing sync limiter arithmetic. Python retained metadata,
messages, current-source callbacks, per-row adapter processing, exact Fraction
normalization, validation, serialization, and one new thread per resume.

All 16 fresh children completed normally under the external 120 s supervisor.
Four 100 ns children established parity at both steps before twelve 500 ns
children ran. For each step, pair order was baseline/candidate, candidate/baseline,
baseline/candidate. Each pair's five traces were byte-identical, all numerical
data/source/sync/init counts matched, and actual resume/thread counts matched.
Fresh scalar 100 ns traces also matched the retained stable-source baseline.
No trial was discarded or replaced. Independent verification reread the raw
files, input/provenance records, manifests and launch order and reported no
semantic or provenance errors.

| Step | Horizon | Pair | Baseline CLI wall (s) | Candidate CLI wall (s) |
| --- | --- | ---: | ---: | ---: |
| 10 ps | 100 ns | 0 | 8.596521 | 8.371378 |
| 2 ps | 100 ns | 0 | 12.781852 | 10.057679 |
| 10 ps | 500 ns | 0 | 30.687455 | 27.014605 |
| 10 ps | 500 ns | 1 | 28.689789 | 23.306033 |
| 10 ps | 500 ns | 2 | 31.090945 | 27.807753 |
| 2 ps | 500 ns | 0 | 49.444683 | 37.599232 |
| 2 ps | 500 ns | 1 | 48.953104 | 36.574592 |
| 2 ps | 500 ns | 2 | 50.800063 | 36.488029 |

| Step | Baseline 500 ns median (s) | Candidate median (s) | Median reduction | Readiness |
| --- | ---: | ---: | ---: | --- |
| 10 ps | 30.687455 | 27.014605 | 11.97% | Failed: above 22.5 s |
| 2 ps | 49.444683 | 36.574592 | 26.03% | Failed: above 22.5 s |

The candidate was faster in every measured 500 ns pair. Both medians nevertheless
exceeded the predeclared proportional threshold. Overall `ready=false` is the
expected failed readiness decision, not a simulation error. This experiment
supports a short-run throughput benefit for this fixture, while providing no
evidence that this bridge alone can meet the unchanged qualification budget.
Production implementation stops here; CP-PLL remains unresolved.

| Native boundary, per 500 ns child | 10 ps | 2 ps |
| --- | ---: | ---: |
| Observation data rows | 80,886 | 279,790 |
| Voltage-source evaluations | 323,820 | 1,119,332 |
| Sync evaluations | 161,811 | 559,593 |
| Current-source evaluations | 0 | 0 |
| Vector initializations | 10,159 | 10,159 |
| Resumes and new resume threads | 10,158 each | 10,158 each |

Candidate Python data/vsrc/sync callback entries were zero; the same native
evaluation counts occurred in C. Complete row replay used 2,031 drains at
100 ns and 10,159 at 500 ns, with 24,576 peak row-buffer bytes in every candidate,
below the 1 MiB ceiling. Parent peak RSS across all children was
49,090,560-50,675,712 bytes. CPU quota was unlimited (`max 100000`) and
all captured throttled-period deltas were zero. One-minute host load ranged
from 8.87 to 18.16; these are paired observations under the recorded conditions,
not a universal speed guarantee. Per-child user/system CPU time, load, quotas,
throttling, remaining Python callback counts and external-supervisor time are
retained; CLI wall excludes probe preparation and supervisor startup.

Tracked runtime/test/benchmark/native-build files remained unchanged from `61cac28`.
The retained Docker image ID was
`sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc`,
with native SHA-256
`a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e`.
The actual native file hash was checked against each manifest. Frozen reference
and policy hashes passed the existing independent verifier. All source/compiler,
header, bridge binary and overlay identities were captured and checked across
trials. The bridge was built with GCC 13.3.0 and the predeclared flags; its
SHA-256 was `fbf03472c9186d44824196fb3ffb4bc50fa29807d16e25be3d6c73f7d650f0aa`.
The actual helper binary hash matched its build record, and source/header hashes
matched the build inputs. The deck retained 40 us and configuration retained 1800 s; only the
diagnostic CLI horizon and matching 10 ps/2 ps step changed. References, numeric
tolerances, discontinuity patch and native storage implementation were untouched.

Host focused probe and existing-backend verification passed 171 tests before
measurement; final host focused verification passed 198 tests. The experiment
suite passed 86 tests in the retained image's
Python/compiler environment. The image had no pytest, so existing pure Python
test packages were copied into the ignored test workspace; speed children did
not use them. The container's noexec `/tmp` prevented shared-object loading;
test builds used the executable diagnostic mount. These test-environment failures
were resolved before any native matrix child launched. No speed trial had
callback-body profiling timers or an overlapping owned heavy job.

Raw evidence and handwritten prototype files remain in
`.superpowers/sdd/2026-10-02-cp-pll-native-bridge/`, including `results/launches.json`,
`results/readiness.json`, complete streams/manifests/resources, build identity,
`container-command.txt`, the independent verification output and the ledger.
The exact measured sources/tests are retained separately in `measurement-source/`.
The corrected verifier uses that explicit script-identity snapshot when auditing
original trials; raw reports, input files, traces, helper binary and speed samples
were not rewritten or rerun.
For revalidation from the worktree, set `PYTHONPATH=src:.` and
`AMSFORGE_PROBE_MEASURED_SOURCE=.superpowers/sdd/2026-10-02-cp-pll-native-bridge/measurement-source`,
then run the diagnostic `verify.py` with its `results` directory argument.
Its exit status remains 1 for the expected failed readiness threshold;
`errors=[]` and complete per-step comparisons establish semantic verification.

Independent code/evidence review supported the measured failed-readiness conclusion
and found no Critical issue. Two Important gaps were corrected: the verifier now
binds manifest project/source paths, hashes, membership and order to recorded
benchmark inputs, and integration tests exercise real updates/advance/notification
counts, complete drain/history/reset/consumption/arrival ordering, and real project
publication success/failure paths with only the external solver/compiler replaced.
Six new provenance negative cases failed before the verifier correction and passed
after it. Controlled test-process mutations of signed-zero copying, early sync
reset and swallowed replay errors each caused the new integration tests to fail;
the unchanged measured overlay passed them. The corrected verifier accepted all
original consumed source hashes and retained the same failed speed decision.
Minor hardening to reject deletion of CPU/RSS/load/cgroup record fields remains
deferred; every actual child record contains those fields and was audited.
After the review corrections, final host focused verification passed 208 tests
and the retained-image experiment suite passed 96 tests. The initial 198/86
results describe the state before the ten additional review tests.

No 40 us qualification, Podman bridge trial, production helper packaging,
generic-provider acceleration, reusable worker, or foreground timeout-cleanup
repair was performed. Short-run RSS and containment do not prove long-run
native lifetime or cancellation safety. Future work needs a separately reviewed
approach that addresses the remaining overhead and the original lifecycle hazard;
the frozen six-run acceptance remains required.

## Per-resume control attribution on 2026-10-02

Following the user's approval to investigate the remaining per-resume cost, a
throwaway timing overlay measured the unchanged scalar path and the completed
native-bridge prototype. This was an attribution spike, not an optimization or
a new qualification attempt. No product code, existing prototype, native binary,
reference, or tolerance changed.

Eight fresh supervised children ran for 100 ns: control and timed modes for each
variant at 10 ps and 2 ps. The 10 ps order was control scalar, control bridge,
timed scalar, timed bridge; the 2 ps order was reversed. The pinned Docker image,
native library, helper binary, runtime source, frozen project/source inputs and
diagnostic input adaptations matched the preceding bridge experiment. The deck
still specified 40 us, the runtime timeout stayed 1800 s, and the external child
supervisor retained its 120 s kill boundary. Every child completed normally.
All five trace files and all numerical callback/resume/thread counts matched the
corresponding retained 100 ns evidence byte-for-byte/count-for-count. Each child
made 2030 resumes, started 2030 threads, installed 2030 time-stop conditions and
released history after each joined call. Data counts remained 16196/55950 at
10 ps/2 ps.

Timers use a separate stack per thread and record inclusive wall/thread CPU and
exclusive wall/thread CPU. Nested intervals are subtracted only within the same
thread. Thread start and join wall time can overlap worker execution; they must
not be added to worker wall time. The encompassing adapter/native-call times
also contain the narrower buffer and command measurements below.

| Bridge boundary, cumulative thread CPU for 100 ns | 10 ps | 2 ps |
| --- | ---: | ---: |
| Main-thread stop installation plus history release | 1.630968 s | 1.597802 s |
| Shared wrappers inside those controls, including native calls and validation | 0.245823 s | 0.242407 s |
| Main-thread worker start | 0.367868 s | 0.365612 s |
| Source snapshot conversion/set, both threads | 0.397263 s | 0.395593 s |
| Worker init-data handling, including layout installation | 0.389477 s | 0.359920 s |
| Worker call-end drain, including owned row copy and Python replay | 0.654784 s | 1.680798 s |
| Worker shared `resume`, excluding measured nested init handling | 0.811978 s | 1.270433 s |

The rows are intentionally not additive: source setup is inside control/native
calls, and the shared control wrappers are inside stop/history handling.
Bridge source snapshots were set 6092 times on the main thread and 2030 times
on workers, despite only 2030 resumes. The extra two main-thread setups occurred
outside the repeated advance controls. Layout installation ran once during
initialization and again on all 2030 resumes. Control costs stayed approximately
constant between steps, while call-end drain cost grew with row count. These
observations identify repeated setup and Python replay as separate investigation
targets; they do not establish that a particular cache or batching change is
correct or fast enough.

| CLI wall time, attribution only | Control scalar | Timed scalar | Control bridge | Timed bridge |
| --- | ---: | ---: | ---: | ---: |
| 10 ps | 8.527355 s | 9.340595 s | 8.505643 s | 9.958251 s |
| 2 ps | 12.261660 s | 13.411033 s | 9.869024 s | 11.499683 s |

Timed bridge runs were 17.08%/16.52% longer than their single control runs;
timed scalar runs were 9.54%/9.37% longer. These are observed perturbations with
one child per condition, not isolated timer-cost estimates or a speed result.
Host load also varied (one-minute readings 6.79-14.87). All cgroups reported
`max 100000` CPU quota and zero additional throttled periods. Peak parent RSS
ranged from 49213440 to 50470912 bytes. The previous paired 500 ns readiness
failure remains authoritative; no extrapolation from these timers replaces it.

The timing arithmetic tests passed three cases: nested exclusive intervals,
exception cleanup and separate concurrent thread stacks. A separate raw-artifact
audit rechecked all eight manifests, consumed identities, native/helper hashes,
trace bytes, numerical counts, resource-field presence and timing boundaries.
It also checked that exclusive CPU sums did not exceed recorded process CPU.
The simulation supervisor and final audit both exited zero. Product regression
tests were not rerun because product sources remained identical to the already
verified stable runtime.

Raw children, logs, profiles, the copied immutable helper and throwaway scripts
are retained under `.superpowers/sdd/2026-10-02-cp-pll-resume-control/`. The
directory's `README.md` records the audit command and the measurement invocation.
No files from that ignored directory were committed.

The recommended next probe is to avoid rebuilding unchanged held-source tables
and validated layout storage in the isolated bridge while preserving callback
validation, signed-zero bits, flush boundaries and source-change notification.
Python row-copy/replay remains a material second target, especially at 2 ps.
Neither change is implemented or approved by this attribution result. Reusable
worker reuse is not implied: its earlier readiness failure still stands. CP-PLL
qualification remains unresolved, and the original 40 us/1800 s gates remain
required before claiming a fix.

## Isolated bridge setup-reuse probe on 2026-10-02

The user approved the recommended follow-up feasibility experiment. A new
ignored workspace copied the completed bridge prototype and added a Python
subclass that reuses unchanged source and layout storage. The original prototype
and attribution evidence remain unmodified. No production source changed.

Source signatures include normalized ASCII names and exact binary64 value bits;
numeric equality never merges positive and negative zero. Every request still
validates names, duplicates and finite values, rejects active source mutation,
and checks latched errors before accepting a cache hit. Changed signatures use
the original copying implementation. Every vector-init callback still checks
real-vector eligibility and passes through the original metadata handling. The
subclass drains old rows before comparing copied names, selection flags and
time flags; only an identical validated layout skips native reallocation.
Changed order or selection rebuilds the layout. Row transfer, per-row adapter
processing, exact timestamp normalization, canonical output, flush barriers,
discontinuity notification and one thread per resume are unchanged.

The baseline arm is the existing C bridge with reuse disabled, not the scalar
backend. Both arms add the same request/write counters and retain the original
callback counters. No callback-body timing instrumentation is enabled. Thus
these paired times describe the two instrumented probe variants; they do not
establish production speed or a cross-experiment improvement.

The helper source, header and binary were byte-identical to the preceding
probe, including binary SHA-256
`fbf03472c9186d44824196fb3ffb4bc50fa29807d16e25be3d6c73f7d650f0aa`.
The pinned Docker image/native identities, compiler flags, source/runtime
hashes and consumed inputs matched the preceding evidence. The native deck
still specified 40 us, the configured timeout remained 1800 s, and the external
child supervisor retained its 120 s boundary. Only diagnostic CLI horizons and
the matching 10 ps/2 ps step adaptations were used.

Four fresh 100 ns children and three alternating 500 ns baseline/candidate
pairs per step completed normally. All five trace files and numerical
data/source/sync/init/resume/thread counts matched each other and the
corresponding retained original bridge children. The independent raw-artifact
audit checked all 16 children and recomputed the same readiness decision.

| 500 ns step/pair | Uncached bridge CLI wall | Reuse candidate CLI wall |
| --- | ---: | ---: |
| 10 ps, 0 | 28.664681 s | 28.042844 s |
| 10 ps, 1 | 29.609109 s | 27.853242 s |
| 10 ps, 2 | 28.891621 s | 28.157084 s |
| 2 ps, 0 | 36.779483 s | 36.358568 s |
| 2 ps, 1 | 36.923927 s | 35.753771 s |
| 2 ps, 2 | 37.232027 s | 34.329008 s |

Candidate medians were 28.042844 s versus 28.891621 s at 10 ps (2.94% shorter),
and 35.753771 s versus 36.923927 s at 2 ps (3.17% shorter). All six 500 ns
pairs favored the candidate, but neither median met the unchanged 22.5 s
readiness threshold. The supervisor's final exit status was one for this
expected readiness failure; every child exited zero and the semantic/provenance
error list was empty. No trial was replaced or discarded.

At either step, the 100 ns candidate reduced source table writes from 8122 to
16 and layout writes from 2031 to one. At 500 ns it reduced source writes
from 40634 to 76 and layout writes from 10159 to one. Request and native
vector-init counts remained unchanged, so validation/notification boundaries
were not removed to achieve the reuse. Peak buffer storage remained 24576 bytes.
Parent RSS ranged from 48861184 to 50876416 bytes. One-minute host load readings
ranged from 6.53 to 15.57; all recorded quotas were `max 100000`, with zero
additional throttled periods. No owned heavy job overlapped the speed matrix.

Tests first demonstrated eight missing-reuse/error-propagation failures while
nine preservation cases passed. After implementation all 17 cache cases passed,
including signed-zero changes, copied ownership, old-row drain, changed order
and selection, invalid inputs, active mutation and error latches. Twelve new
evidence-negative cases first failed, then passed after the verifier required
actual reuse, balanced counters, correct variant identity, absent Python
numerical callbacks and complete resource-field presence. This hardens the new
probe verifier without changing any previous experiment's verifier or records.
The final host focused suite passed 196 tests in 102.90 s. The retained-image
probe suite passed 125 tests in 120.76 s, with one read-only pytest-cache write
warning. Product regression was not repeated because the product/runtime tree
remained identical to the already verified stable source.

Raw children, logs, adapted inputs, helper/build record, sources, tests, exact
container command and a 14-file immutable measurement snapshot are retained in
`.superpowers/sdd/2026-10-02-cp-pll-bridge-cache/`. The audit command is in that
directory's `README.md`; `results/audit.json` contains the independent comparison
and median recomputation. These ignored artifacts were not committed.

The experiment answered the setup-reuse question: it preserves this fixture's
outputs and provides a modest measured improvement, but it does not meet
readiness. Production advancement stops. Per-row copy/replay is the recommended
next investigation target, especially at 2 ps; no such change was bundled into
this experiment. The foreground timeout/lifetime hazard and unchanged six-run
40 us qualification remain outstanding. CP-PLL remains unresolved.

## Scoped replay attribution on 2026-10-02

The user approved investigating and optimizing the remaining copy/replay work.
Before another candidate, two fresh 2 ps/100 ns children compared the unchanged
setup-reuse probe with and without call-end CPU profiling. The existing native
helper, runtime, input identities, 40 us deck, 1800 s configuration and external
120 s supervisor were retained. Corrected children both completed and matched
all five trace bytes and numerical callback counts. There were 2030 worker
call-end scopes, 2031 total drains and 55949 post-initialization adapter calls.

The first control simulation completed and published matching traces, but final
reporting failed because `pstats.Stats` rejects an inactive empty profile. The
failed child, log, command and source snapshot remain separately retained.
A regression test reproduced this reporting error; empty-mode and active-profile
tests passed after correction. Two corrected children used a new output directory,
and a separate artifact audit verified them and the failed child's matching
simulation traces. No failed report was treated as a successful measurement.

| Profiled worker call-end boundary, inclusive thread CPU | Seconds |
| --- | ---: |
| Call end | 10.929562 |
| Drain, including copy and replay | 10.869265 |
| Row replay | 9.944285 |
| Adapter observation handling | 9.713890 |
| TraceSink append inside observation handling | 2.694824 |
| Fraction.from_float inside observation handling | 1.395829 |
| Fraction ordering inside observation handling | 1.343016 |

These times nest and must not be added. The CPU profiler used
`thread_time_ns`; control/profile CLI walls were 9.939945/19.834551 s.
Substantial instrumentation overhead makes these function times attribution
evidence, not estimates of achievable savings. They motivated testing the
repeated generic row-processing boundary rather than assuming C row copying
alone is dominant. Complete function records and binary profiles remain under
`.superpowers/sdd/2026-10-02-cp-pll-replay-investigation/results-corrected/`, with
the first failed report and its source under separate retained paths.

## Isolated batch-replay probe on 2026-10-02

The authorized follow-up tested Python replay in a new ignored workspace.
Both arms enabled the preceding source/layout reuse. The baseline retained
scalar adapter callbacks; the candidate normalized copied column names once per
batch, used public binary64 `as_integer_ratio` with `Fraction(n, d)` and compared
timestamps using exact integer cross-products. Raw duplicate-name insertion and
last-value semantics were preserved before canonical names merged. Per-row
locks, finite/missing checks, monotone filtering, state/history mutation,
endpoint normalization, TraceSink serialization and error ordering remained.
Only an exact ordinary adapter with its original bound observation method was
eligible; subclasses and replaced callbacks retained scalar dispatch.

The owned C row copy, helper binary, held sources, synchronization limiter and
one-thread-per-resume lifecycle were unchanged. Helper source/header, base
bindings and cached bridge matched the prior probe byte for byte. Image/native,
runtime, consumed inputs, frozen references and build identities also matched.
Native deck horizon stayed 40 us, configured timeout stayed 1800 s and external
supervision stayed 120 s. No callback-body profiler ran in the speed matrix.

Four 100 ns children and three alternating 500 ns pairs per step completed.
All five trace files and numerical data/source/sync/init/resume/thread counts
matched each other and the corresponding retained setup-reuse candidates.
The candidate replayed every native data row through the batch path; the
baseline replayed every row through scalar callbacks. Both arms retained the
same source/layout request and write counts. An independent artifact audit
checked all 16 children against prior evidence and recomputed the decision.

| 500 ns step/pair | Cached scalar replay CLI wall | Batch replay CLI wall |
| --- | ---: | ---: |
| 10 ps, 0 | 27.203359 s | 27.050917 s |
| 10 ps, 1 | 27.016982 s | 27.172310 s |
| 10 ps, 2 | 28.255826 s | 27.257830 s |
| 2 ps, 0 | 36.222162 s | 34.762019 s |
| 2 ps, 1 | 35.715562 s | 34.241300 s |
| 2 ps, 2 | 35.304047 s | 35.301088 s |

Medians were 27.203359/27.172310 s at 10 ps (0.11% shorter), and
35.715562/34.762019 s at 2 ps (2.67% shorter). Five of six pairs favored the
candidate; one 10 ps pair was slower. Neither median met the unchanged 22.5 s
threshold. The supervisor exited one for failed readiness, while every child
exited zero and the semantic/provenance error list was empty. No trial was
replaced or discarded. This small experiment does not establish a statistically
robust speed improvement or production throughput.

Peak buffer storage remained 24576 bytes. Parent RSS ranged from 49299456 to
50692096 bytes. One-minute host load readings ranged from 3.14 to 10.14;
recorded CPU quotas were `max 100000` with no additional throttled periods.
No owned heavy job overlapped the matrix.

Four new replay expectations first failed against scalar dispatch. Preservation
tests covered endpoint and binary64 conversion, duplicate columns, row ordering,
validation, sink/error behavior and fallback. Five new evidence-negative tests
first failed, then passed after replay identity, scope and row-balance checks
were required. The initial host focused suite passed 224 tests in 111.79 s;
the initial pinned-image probe suite passed 149 in 132.81 s.

One independent read-only review found no Critical issue, one Important method
identity issue and two Minor coverage gaps. A regression reproduced a class
method replacement being bypassed. One bounded correction pass anchored the
original method identity, checked class/instance replacements, added ordinary
bulk advance and publication success/failure cases and covered binary64
subnormal, normal and maximum finite boundaries. Corrected host replay and
integration tests passed 35 cases in 12.09 s. The corrected pinned-image probe
suite passed 155 in 136.73 s, with the pytest cache provider disabled. All
corrections preceded the speed matrix. Product regression was not repeated
because tracked product/runtime sources remained unchanged.

Raw children, resources, logs, adapted inputs, helper/build record, tests,
review record, exact invocation and a 17-file immutable source snapshot remain
under `.superpowers/sdd/2026-10-02-cp-pll-batch-replay/`. Its `README.md` records
the audit command; `results/audit.json` retains the comparison and recomputation.
No ignored probe artifact was committed.

Production advancement stops at this failed readiness result. Repeated local
optimizations have not closed the required throughput gap; the next useful
step is an architecture-level review of work performed at each synchronization
and resume boundary, with exact observation/source/discontinuity semantics
preserved. Combining unqualified candidates or retrying the 40 us gate is not
justified by this result. The foreground timeout/lifetime hazard and unchanged
six-run Docker/Podman qualification remain outstanding. CP-PLL is unresolved.

## Process ownership architecture review on 2026-10-02

The user authorized the architecture review following the batch-replay result.
The [proposed process ownership design](../superpowers/specs/2026-10-02-cp-pll-process-owner-design.md)
compares complete-job ownership, a typed native advance transaction and a
continuously active native analysis. The recommended diagnostic keeps DES and
ngspice in one externally supervised child and executes each resume on its
calling thread. It introduces no IPC at synchronization arrivals. This differs
from the failed persistent-thread experiment, which retained a caller/worker
handoff at every resume.

The design retains the existing native library and all accepted-state, row,
source and synchronization boundaries. Both diagnostic arms would use the
same retained cache/batch substrate; only resume dispatch would differ. Thread
counts would intentionally change from one per resume to zero, while all native
numerical counts and five trace streams remain required to match. The 22.5 s
readiness threshold and full physical gates remain unchanged.

At this architecture review checkpoint, no new diagnostic or product
implementation had started. Ownership overhead was a hypothesis, not an
established root cause or promised speed improvement.
The user approved the written design on 2026-10-02 for diagnostic implementation
planning. The [diagnostic implementation plan](../superpowers/plans/2026-10-02-cp-pll-process-owner.md)
requires review before execution. The previously selected inline execution with
one independent review before measurement is retained.


## Calling-thread process ownership probe on 2026-10-02

The user approved the diagnostic plan and its inline execution with one
independent review before measurement. A fresh externally supervised child
owned the complete DES/ngspice job in both arms. Both enabled the exact retained
source/layout cache and corrected batch replay. The baseline created and joined
a fresh Python thread for each resume; the candidate executed synchronous resume
on the calling thread. Both released command history only after normal return.
No per-arrival IPC, solver change, native rebuild or production change was made.

Four 100 ns characterization children passed self, pair and prior checks before
the longer trials. Three alternating 500 ns pairs per step then completed in
B/C, C/B, B/C order. All 16 children exited zero, stayed within external 120 s
supervision and were reaped. No child failed or timed out. Every trial was
retained; no owned heavy verification or profiler overlapped measurement.

| 500 ns step/pair | Threaded batch baseline CLI wall | Calling-thread candidate CLI wall |
| --- | ---: | ---: |
| 10 ps, 0 | 26.398241 s | 15.205796 s |
| 10 ps, 1 | 26.681470 s | 15.183195 s |
| 10 ps, 2 | 26.443392 s | 15.655903 s |
| 2 ps, 0 | 34.406709 s | 23.894386 s |
| 2 ps, 1 | 32.863414 s | 23.658601 s |
| 2 ps, 2 | 34.959019 s | 23.189649 s |

Median CLI walls were 26.443392/15.205796 s at 10 ps (42.50% shorter), and
34.406709/23.658601 s at 2 ps (31.24% shorter). All six pairs favored the
candidate. The 10 ps median passed 22.5 s; the 2 ps median exceeded it by
1.158601 s and would require a further 4.90% reduction from this measured value.
Aggregate readiness is false. The supervisor exited one solely for failed
speed readiness, with an empty semantic error list. The separate raw audit
exited zero, verified all 16 children and independently recomputed this result.
These short trials do not establish full-horizon throughput or qualification.

All five trace streams matched byte for byte between arms and against the
corresponding retained batch-replay candidates. Six native numerical counts
also matched every corresponding prior child:

| Horizon/step | data | vsrc | isrc | sync | init | resumes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 ns / 10 ps | 16196 | 64848 | 0 | 32398 | 2031 | 2030 |
| 100 ns / 2 ps | 55950 | 223864 | 0 | 111906 | 2031 | 2030 |
| 500 ns / 10 ps | 80886 | 323820 | 0 | 161811 | 10159 | 10158 |
| 500 ns / 2 ps | 279790 | 1119332 | 0 | 559593 | 10159 | 10158 |

The intentional resume-thread difference was 2030/0 at 100 ns and 10158/0 at
500 ns for baseline/candidate, in both Python and bridge ledgers. Actual
execution identity recorded worker_resumes=resumes and caller_resumes=0 for
baseline, and caller_resumes=resumes and worker_resumes=0 for candidate.
History releases equaled resumes in both arms. This counts Python resume
threads, not every native or library thread in the process.

Both arms replayed all native data rows through the same batch path, with zero
scalar rows and zero Python data/vsrc/sync callbacks. At 500 ns, source requests
remained 40634, writes 76 and hits 40558; layout requests remained 10159, writes
one and hits 10158. The same setup/replay counters matched prior candidates.
No accepted sample, source request, vector initialization or synchronization
boundary was removed.

Peak owned buffer storage remained 24576 bytes, below 1 MiB. Parent peak RSS
ranged from 49336320 to 50712576 bytes. Python remained 3.12.3 and the recorded
OMP_NUM_THREADS setting remained one. One-minute host load readings ranged
from 6.91 to 18.01. Recorded cgroup CPU quota was `max 100000`, memory limit
was `max`, and throttled-period deltas were zero for every child.

An important resource difference limits causal interpretation:

| 500 ns step | Threaded median process user + system CPU | Calling-thread median process user + system CPU |
| --- | ---: | ---: |
| 10 ps | 26.793777 s | 98.061057 s |
| 2 ps | 34.694844 s | 164.989632 s |

Candidate process CPU/CLI wall ratios were 6.44-6.46 at 10 ps and 6.96-7.04 at
2 ps, compared with approximately one in the baseline. Per-child cgroup CPU
usage deltas corroborated the substantially higher candidate CPU use. Thus
OMP_NUM_THREADS=1 is evidence of the configured environment, not proof of
single-core execution. The source-level changed variable was resume dispatch,
but the resulting resource behavior differs markedly. The actual contributing
native/library threads were not observed in this frozen experiment. Removing
Python thread creation alone is not an established explanation of the wall
savings, and reduced total CPU work is not supported by these measurements.
No gate was weakened and no additional performance trial was added to explain
this finding.

Dispatch expectations first failed in eight cases, then passed. Preservation
tests covered real ordinary-adapter advance, rational endpoints with adjacent
binary64 callbacks, terminal callback errors, resume errors and Thread.start
failure. Supervision tests covered a non-returning request, external kill/reap
without native cleanup, a deterministic late-zero timeout race and retained
launch failure. Evidence tests covered actual caller/worker ownership, thread
counts, malformed ledgers, immutable identities and immediate prior-check stop.

One independent read-only review found no Critical issue, one Important issue
and no Minor issues. A final-child prior mismatch could leave readiness=true
although the process failed and semantic-failure.txt existed. A full synthetic
matrix regression reproduced it; the verifier now latches that retained failure
before computing speed readiness. The regression went RED to GREEN in one
correction pass. Corrected host focused verification passed 259 tests in
155.43 s; the corrected pinned-image probe suite passed 184 in 178.45 s. Both
finished before snapshot capture and measurement. Product regression was not
repeated because product/runtime paths stayed unchanged.

Image ID, actual native library digest, runtime, consumed/frozen inputs, header,
helper binary and build identities matched prior evidence. The image remained
`sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc`;
native digest remained
`a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e`;
helper digest remained
`fbf03472c9186d44824196fb3ffb4bc50fa29807d16e25be3d6c73f7d650f0aa`.
Copied C/H, base/cache/batch bindings and helper/build bytes remained identical.
The 40 us native deck and 1800 s configured timeout were preserved. Snapshot
verification confirmed all 22 captured handwritten files and live measured
sources unchanged; the live progress ledger is separately updated. Before/after
SHA-256 verification confirmed 12764 retained prior files unchanged, including
prior sources, snapshot, raw results and test artifacts. Product/runtime paths
still match `61cac28b4e96af86469323955af8f314d7c49e71`.

Raw evidence remains under
`.superpowers/sdd/2026-10-02-cp-pll-process-owner/`: exact invocations, host/image
logs, review, regression evidence, immutable `measurement-source/`, hash
inventories, `results/launches.json`, child resources and five-stream outputs,
`results/readiness.json`, `results/audit.json` and `immutability.json`.
Its README retains the independent audit command. Only this throughput record
and the implementation plan are committed; the ignored probe remains local.

Production advancement stops because 2 ps readiness failed. Before considering
another control ABI or production ownership design, the next investigation
should characterize the candidate's actual CPU/thread behavior and distinguish
native integration, control and replay costs under a verified resource contract.
No additional optimization is justified by this record alone. Production
foreground timeout safety, descendant termination, publication, combined worker
and supervisor memory, RC/discontinuity qualification and the unchanged six-run
Docker/Podman CP-PLL gate remain outstanding. CP-PLL remains unresolved; CDR
precision and correlation remain separate work.

## OpenMP thread attribution on a four-core host, 2026-10-03

The previous probe's ignored worktree, raw evidence and pinned image were not
present on the new machine. A clean image was rebuilt from main revision
`e56a167a3a19a1758962fa3db50f0ce4583b3f7c` (image ID
`sha256:d161011d03cad6a2fc69d08771376836b1672b20e08baa11fc1f9089e9627daa`,
native library SHA-256
`142242e5a488f1efcd4b9d31d3dba5fc23591c12635ca424c5afb93428656f55`).
This host has four Intel Core i3-9100F physical cores, with one hardware thread
per core. Its wall times and CPU/wall ratios are not directly comparable with
those from the previous host.

A disposable, externally supervised 100 ns probe compared the production
threaded resume with a direct calling-thread resume, first under the image's
normal startup configuration and then with `set num_threads=1` issued after
ngspice initialization and before circuit setup. The only second-run change
was the ngspice thread setting. Both experiments used `OMP_NUM_THREADS=1`, the
same clean image, frozen CP-PLL project/deck/policy with the diagnostic horizon
shortened, and 10 ps and 2 ps step settings. All four threaded/direct pairs
and each corresponding normal/one-thread pair had byte-identical hashes for
all five trace streams. Every child exited successfully. One trial per cell
was made; these are attribution diagnostics, not speed qualification.

| Step | Resume | ngspice setting | Wall (s) | Process CPU (s) | Sampled peak threads | Sampled peak runnable threads |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 10 ps | threaded | startup | 5.837 | 3.627 | 8 | 1 |
| 10 ps | direct | startup | 5.871 | 7.731 | 8 | 7 |
| 10 ps | threaded | `num_threads=1` | 3.756 | 3.626 | 2 | 2 |
| 10 ps | direct | `num_threads=1` | 3.321 | 3.181 | 1 | 1 |
| 2 ps | threaded | startup | 5.410 | 5.231 | 9 | 2 |
| 2 ps | direct | startup | 12.748 | 20.097 | 8 | 8 |
| 2 ps | threaded | `num_threads=1` | 5.325 | 5.163 | 2 | 2 |
| 2 ps | direct | `num_threads=1` | 4.873 | 4.690 | 1 | 1 |

The pinned base image's `spinit` sets `num_threads=8`. In the locked ngspice
source, `CKTsetup` reads that variable and calls `omp_set_num_threads`, and
OSDI evaluation enters an OpenMP parallel region. The OpenMP routine updates
the current task's thread-count setting; `OMP_NUM_THREADS` supplies an initial
value and does not prevent this explicit update. Circuit setup on the calling
thread therefore lets direct resumes use an eight-thread configuration, while
the new Python resume thread follows its one-thread initial setting. The
one-variable override eliminated the extra active threads and CPU use in the
direct arm without changing trace bytes. This identifies ngspice/OpenMP
thread-count inheritance as the cause of the excess CPU observed in this new
probe and a concrete explanation consistent with the prior probe's high
CPU/wall ratio. The absent prior raw evidence prevents direct thread attribution
on the old host. This does not establish a production throughput fix or
full-horizon numerical qualification.

The ignored raw evidence and both exact probe versions are retained under
`.superpowers/sdd/2026-10-03-cp-pll-thread-attribution/`. Initial and override
probe SHA-256 digests are respectively
`69eafe8fb2b442193dc05c7551aeaeeb7268516b485b031c99ae586aa892dcfd`
and `4aa842507237c07a26c6c3b32c687fd5447d251501fd80912f47cebdd288d2c7`.
The sampler reads `/proc/PID/task` every 5 ms, so it can miss short-lived
threads; process CPU is independently measured from child resource usage.
The diagnostic did not reuse the old cache/batch overlay because its raw
worktree was unavailable. The next decision is whether to define a bounded
backend thread-count policy and test it with the existing physical gates.

## Supervised mixed-project qualification on the four-core host (2026-10-03)

The approved process-ownership design is implemented in the isolated
`feature/cp-pll-supervised` branch. The physically qualified code revision is
`7504f1ad02b1fb1c7fe759f550cf7ec0fd54736e`. Mixed-project `simulate` captures
original input bytes, supervises the complete DES/ngspice worker, verifies
`set num_threads=1` before OSDI/circuit loading, and validates private results
before parent-owned atomic publication. Event-only projects, legacy single-source
mixed simulation and ordinary programmatic adapters retain their execution mode.

The parent samples resources from input capture through the publication decision.
Worker/group CPU totals retain sampled work from exited descendants; parent CPU
is measured relative to the job start. RSS and CPU are sampled observations,
not exact counters for processes that start and exit between polls. The nominal
512 MiB gate includes concurrent parent, worker and descendant RSS without
subtracting shared mappings. Separate parent VmHWM and cgroup peaks remain visible.

### Retained failure and bounded memory correction

The first clean `787a4cd` Docker nominal attempt failed the unchanged parent RSS
gate at 575.910779 s with 554,545,152 bytes VmHWM. Whole-file trace hashing in
both the worker and parent validator materialized large artifacts. No completed
run was published. The subsequently started Podman attempt was intentionally
stopped; its exit 137 is an interruption, not an independent numerical failure.

Commit `a544fb4` replaced those allocations with 1 MiB streaming hash chunks.
A clean 5 us diagnostic reduced observed parent peak RSS from 205,594,624 to
42,229,760 bytes; worker peak was 58,167,296 bytes and combined peak was
133,021,696 bytes. All five trace hashes matched the pre-fix 5 us run.
Independent review then identified exceptional descendant cleanup, incomplete
whole-job accounting and missing conditional artifact checks. The final fix pass
added RED/GREEN tests and corrected all three Important findings plus CPU
accounting. Its focused regression passed 260 tests in 94.04 s.

### Local short comparisons

The retained `e56a167a` installed-image diagnostic baseline used direct resumes
and an explicit native one-thread setting. Clean `787a4cd` 100 ns trials at
10 ps and 2 ps matched all five baseline traces. The final `7504f1a` 100 ns
trials also matched all five streams and recorded combined peaks of 132,194,304
and 135,221,248 bytes respectively.

One local 500 ns pair per step compared that diagnostic baseline with the clean
`787a4cd` supervised candidate. Baseline/candidate walls were 8.680160/11.624739 s
at 10 ps and 16.315842/18.193349 s at 2 ps. All five hashes matched in each pair.
These single pairs include capture/setup/validation costs and do not establish
a statistical speed improvement. The old-host 22.5 s threshold is not applied
to this four-core host. Full qualification below uses the final corrected code.

### Complete unchanged CP-PLL gate

Both launchers completed two nominal 10 ps and one refined 2 ps run at the frozen
40 us horizon. Lock, reference correlation, repeated nominal trace hashes,
nominal/refined agreement and cross-launcher canonical artifacts all passed.
An additional complete-file comparison confirmed all five nominal trace streams
match across both repeats and both launchers.
Every CLI run finished within 1800 s; every nominal combined peak was below
536,870,912 bytes. Frozen policy, reference data, sources and tolerances were
unchanged. The full required command passed 7 tests in 5612.32 s (1:33:32).

| Launcher | Run | CLI wall (s) | Parent VmHWM (bytes) | Worker sampled peak (bytes) | Combined sampled peak (bytes) | Cgroup peak (bytes) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| docker | nominal-1 | 598.585494 | 42000384 | 56631296 | 135868416 | 3531603968 |
| docker | nominal-2 | 609.095421 | 42459136 | 57360384 | 136744960 | 3518398464 |
| docker | convergence | 1259.986374 | 42373120 | 57868288 | 186257408 | 4957614080 |
| podman | nominal-1 | 599.672780 | 42823680 | 56389632 | 136417280 | 3528065024 |
| podman | nominal-2 | 596.301331 | 42262528 | 56770560 | 132980736 | 3528249344 |
| podman | convergence | 1227.078788 | 42913792 | 56815616 | 133324800 | 5820682240 |

The native thread policy records requested/observed count 1, the pre-load setup
phase, actual library digest and `OMP_NUM_THREADS` separately. Environment alone
is not treated as proof of ngspice thread count. The Docker nominal-1 maximum
control error was 4.211177e-6 V, divided-edge error 2.3e-14 s and frequency error
0.003062214 ppm; all frozen budgets passed. Cgroup peaks include memory outside
the supervised process RSS accounting and are retained as separate evidence.

| Identity | Docker | Podman |
| --- | --- | --- |
| Image | `localhost/amsforge-cp-pll-ci:docker-7504f1ad02b1` | `localhost/amsforge-cp-pll-ci:podman-7504f1ad02b1` |
| Image ID | `sha256:153b508325234a29d6cbe8dfed9d0dc2f7c890e1b3687c1dbc845eb531493061` | `8403dc53edeef9f953a57ca26980880059caa8f3f3989298ee6fc409cd1b6eba` |
| Native library SHA-256 | `142242e5a488f1efcd4b9d31d3dba5fc23591c12635ca424c5afb93428656f55` | `bf3ea6c5705eaa688f818440f4d82c78fa74e571b3a2be5fbca334cc14902608` |

```sh
env AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest \
  tests/integration/test_container_cp_pll_closed_loop.py -q -x \
  --basetemp=.superpowers/sdd/2026-10-03-cp-pll-production-process-ownership/full-cp-pll-7504f1a
```

### Regression and remaining qualification

The final code regression passed 1752 tests with 17 optional host skips in
1882.43 s (0:31:22), including required native/container lifecycle, storage,
block and CLI gates. The separately executed CP-PLL closed-loop file and CDR
physical file were excluded to avoid repeating the retained expensive results.

```sh
env AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 \
  AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 \
  PYTHONPATH=src:. python3 -m pytest tests -q \
  --ignore=tests/integration/test_container_cp_pll_closed_loop.py \
  --ignore=tests/integration/test_cdr_physical.py \
  --basetemp=.superpowers/sdd/2026-10-03-cp-pll-production-process-ownership/regression-7504f1a
```

The subsequent installed-image CDR first nominal executions completed on both
launchers, but control/Vctrl correlation still failed while the other five
families passed. Nominal-2/refined CDR runs were not reached. See
[the CDR follow-up record](cdr-external-discontinuity.md#supervised-full-horizon-cdr-follow-up-2026-10-03).
This CP-PLL acceptance does not establish complete CDR or v0.4 acceptance.

Raw commands, immutable input bundles, environment manifests, failed stages,
paired diagnostics, identities and full reports remain in the ignored worktree
`.superpowers/sdd/2026-10-03-cp-pll-production-process-ownership/` directory.
`full-cp-pll/` retains the first failed/interrupted attempts;
`full-cp-pll-7504f1a/` retains successful final qualification. Summaries are
`qualification-summary-7504f1a.json` and `cdr-summary-7504f1a.json`. Preserve this
worktree and its evidence until an explicit archival or cleanup decision.
