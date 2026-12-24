# M7.1 Performance Baseline Acceptance

Status: Qualified for the balanced M7.1 workloads. M7.2 targets await owner baseline review.

Execution revision: `8b6b18da8465ef3531be77b16e8d732629708464` (clean).
Both launchers completed all 112 trials: 14 warmups, 70 ordinary repetitions,
14 instrumented and 14 profiled trials. Every trial passed execution, measurement
and independent semantic checks. No failed trial was replaced. Qualification
covers this fixed matrix, not arbitrary source programs or general simulator speed.

## Evidence and environment

The durable local evidence root is
`artifacts/performance/m71-8b6b18da8465/` in the main checkout. It is ignored by git;
copy this directory when transferring the qualification record. It is local
filesystem evidence, not an externally hosted or permanent archive. Each launcher
has `baseline/{summary.json,report.md,trials/}`, `execution.json`,
`environment.yaml` and `artifact-hashes.json`. All 2,153 listed artifact hashes
per launcher were rechecked after measurement. The manifest excludes itself;
its SHA-256 is recorded below. `qualification/baseline-summary.json` retains
all ordinary raw samples, distributions, resource coverage and diagnostic ranks.
`executions.json` retains exact launch commands and inspected image identities.

- Python 3.12.3; lark 1.3.1; PyYAML 6.0.2; pytest 8.4.2.
- Intel Xeon E5-2690 v4 at 2.60 GHz; x86_64; Linux 6.8.0-146-generic.
- CPU affinity 0–55; observed cgroup CPU and memory limits `max`.
- `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`; observed native threads 1.
- ngspice 44.2, OpenVAF 23.5.0; installed package under `/opt/amsforge/venv/`.
- Native shared library SHA-256:
  `a062c76bc35fa986f03f99b1cf706c541d999a917e83a0d1b7fca88170d90200`.
- Configured RC maximum and nominal step 1 us; native budget 90 s;
  outer full-trial deadline 300 s; resource interval 0.01 s.

Docker image: `sha256:3a35526cb3770c9fd407c7cb1e48f84aa080f43ab5183177591d04780a99a248`.
Artifact manifest SHA-256: `ff44c792bf808aa6e0207c9ed83cfc2831f400894a2d5ae09bde688120190ca0`.

Podman image: `a424b44e597d37d547c3be3408f8b1120e366097e819ff6e7372d826d905d98c`.
Artifact manifest SHA-256: `54cb6cf49bdae16dc82bb0633eede33861dbd3d93eb8eb224ad281f369bf7c75`.

The launchers ran sequentially without concurrent qualification tests. Whole
matrix orchestration took 2,230.114 s for Docker and 2,155.441 s for Podman;
input generation and postchecks are included in these totals but excluded from
per-trial CLI timings. No cold-cache or exclusive-host guarantee is made.

## Ordinary wall-time distributions

Each row contains five successful fresh-process samples per launcher. Values are
seconds; brackets show inclusive Q1–Q3. Full precision, min/max and every raw
sample remain in the JSON evidence. Warmups and diagnostic trials are excluded.
Launcher distributions are separate; these observations do not establish that
one launcher is intrinsically faster.

| Scenario | Docker median [Q1–Q3] | Podman median [Q1–Q3] |
| --- | ---: | ---: |
| event-center | 5.642 [5.608–5.659] | 5.284 [5.278–5.289] |
| event-delay-1 | 42.180 [42.052–42.252] | 39.501 [39.456–39.569] |
| event-delay-100 | 1.813 [1.779–1.815] | 1.743 [1.729–1.824] |
| event-horizon-2000 | 1.781 [1.772–1.787] | 1.764 [1.737–1.766] |
| event-horizon-200000 | 42.052 [41.800–42.683] | 39.616 [39.363–39.867] |
| event-probes-0 | 3.612 [3.552–3.625] | 3.394 [3.394–3.430] |
| event-probes-16 | 11.943 [11.936–12.088] | 11.453 [11.345–11.476] |
| mixed-center | 6.289 [6.228–6.341] | 6.215 [6.193–6.220] |
| mixed-delay-1000 | 24.065 [23.902–24.577] | 24.482 [24.152–24.872] |
| mixed-delay-100000 | 4.426 [4.416–4.440] | 4.418 [4.353–4.455] |
| mixed-horizon-2000000 | 4.800 [4.789–4.936] | 4.750 [4.733–4.800] |
| mixed-horizon-8000000 | 9.352 [9.270–9.410] | 9.360 [9.328–9.456] |
| mixed-probes-0 | 4.092 [4.072–4.153] | 4.013 [3.990–4.030] |
| mixed-probes-16 | 9.013 [8.950–9.016] | 9.027 [8.870–9.063] |

The frozen axes and 32 fixed scalar candidates are specified in
[PERFORMANCE.md](../PERFORMANCE.md). Probes are selections, not declaration
count changes. Nonzero mixed selections also record the RC voltage.

## Resources and correctness

Example ordinary medians follow. CPU is sampled own-user plus own-system time
(not complete CPU accounting); RSS is the sampled concurrent process-tree sum
(not unique memory or an exact peak). No missing observation is zero-filled.

| Scenario / launcher | CPU s | RSS MiB | Output MiB | Event rows | Events/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| event-center / docker | 5.39 | 42.44 | 18.14 | 68034 | 12059.0 |
| event-center / podman | 5.07 | 42.44 | 18.14 | 68034 | 12876.3 |
| mixed-center / docker | 6.67 | 128.19 | 9.56 | 13634 | 2168.0 |
| mixed-center / podman | 6.51 | 128.19 | 9.56 | 13634 | 2193.5 |

The CPU column is the sum of the two reported component medians; it is not the
median of per-trial summed CPU. Full resources and availability flags are in
every trial record. CPU/context switches may miss terminal increments and
short-lived descendants. RSS may double-count shared pages or miss brief peaks.
Logical synchronization counters are separate from OS context switches.

Event state, counts, blocking/NBA/delta ordering and source coordinates were
checked independently. Mixed runs checked A2D/D2A direction/order, RC values and
exact zero-to-horizon coverage including feedback coordinates. Maximum RC
absolute error over all mixed modes was `2.0991630119704396e-6` V in both
launchers, within the unchanged pointwise `1e-6 + 1e-4 * abs(expected)` policy.
The installed smoke gate also verified measurement-toggle artifact equivalence
and rejection of a truncated waveform. No reference data or tolerance changed.

## Diagnostic findings and proposed M7.2 work

These are diagnostic instrumented values, not ordinary timings or a disjoint
wall-time partition. Exclusive scopes subtract same-thread nested scopes only.
In Docker event-delay-1, dispatch recorded 31.134 s and trace encoding 14.179 s;
in Podman they recorded 30.252 s and 13.609 s. For event-probes-16, recording
append recorded 2.592 s / 2.485 s. This supports investigating dispatch/queue
work, trace serialization and recording append/compression as M7.2 candidates.
Worker cProfile call paths also show dispatch, value commit, physical queue
pop and trace encoding in dense mixed execution.

For mixed-center, Docker worker exclusive scopes recorded trace encoding
0.686 s, dispatch 0.684 s, coordinator cycle 0.446 s and native call 0.407 s;
the corresponding Podman values were 0.663, 0.666, 0.437 and 0.406 s. At the
denser mixed delay, dispatch/encoding/cycle costs grow. Investigate coordination
and callback boundaries only alongside these Python costs. Native calls include
callbacks and other native work; none of these measurements isolate pure solver
CPU. Do not add setup and execution scopes as if disjoint.

Profile coverage erratum: the measured revision labels cProfile coverage as
"invoking thread only". Parent summaries actually contain sampler-thread frames
and cumulative values greater than whole-trial wall time (for example Docker
event-delay-1 `JobResources.sample`: 287.968 s). This label is superseded:
cProfile is enabled on the invoking thread, but thread attribution is not
guaranteed. Raw profiles are preserved. Use call structure and independent
scopes for corroboration; do not use these cumulative values as quantitative
per-thread accounting. A subsequent metadata-only correction changes this label
without changing workloads, instrumentation operations or the measured baseline.
Parent preparation aggregates also omit the earlier `compile_project()` pass;
whole-trial wall time and profiles include it. This Minor remains deferred.

No optimization, speedup target, regression budget or Rust choice is frozen.
The next task is owner review of this baseline, then an M7.2 design with
workload-specific targets and unchanged correctness gates.

## Executed gates and review

- Current execution revision host performance/protocol/worker/publisher/route/
  license gate: 140 passed; installed event/mixed Docker/Podman: 4 passed.
- Metadata wording correction: 139 performance/protocol/worker/publisher/route
  cases passed in the same pinned Python image, plus the host license check
  (1 passed). A combined attempt initially failed only because the minimal
  image has no git for that license check; it is retained as failed evidence.
- Separate pinned profile gate: 22 passed, no skips.
- Broad selected coverage: 2,341 cases, 2,274 passed and 67 expected skips.
  This is composite coverage, not a single uninterrupted green run. The initial
  broad run stopped on a launch-cancellation race; all affected and unfinished
  cases were rerun. Final review corrections reran 141 selected cases; 2,200
  unaffected records retain their actual earlier revisions. Three additional
  cdr-named publisher parameter cases passed outside the broad selection.
  `qualification/m71-final-coverage.json` maps every selected case to real
  JUnit evidence and revision. No compiler/runtime behavior changed between
  the reused results and this qualification revision.
- Expected skips: 23 missing external CP-PLL sources; 26 absent host native
  compiler/simulator/shared-library checks; 2 legacy negative crossing
  characterizations; 6 image smoke cases executed in the separate profile stage;
  8 optional XSPICE image cases; 2 missing optional source-cross selections.
  CDR remains excluded under ADR-028 (136 deselected).
- One independent whole-branch review found no Critical issues. Its Important
  cleanup uncertainty, deadline, generated-ID/evidence-loss and waveform
  coverage findings plus the missing diagnostic-log bound were corrected.
  Nine regression cases were watched fail before fixes, then pass.
- The original reviewer became unavailable after the environment restart.
  Final evidence and acceptance claims were checked by the author, not by a
  second independent reviewer. No duplicate code re-review was dispatched.

Qualification logs/XML, original coverage lineage, review diff and the execution
ledger are retained in `qualification/`. Earlier partial/failed attempts at
`m71-99691e478381` and `m71-2f8dc1afe88f` are explicitly unqualified and are not
pooled into this baseline.

## Execution rulings and deferred work

The following records preserve decisions made during implementation, in order.
Each includes the consequence if the decision proves wrong. The initial nominal-step
ruling was superseded. Historical `/tmp` pilot samples disappeared after the
environment restart; they are not required acceptance evidence. The cProfile
coverage erratum supersedes the earlier thread-coverage wording.

- Native approval includes isolated execution in the plan's required worktree; create it without a redundant consent question — existing authorization covers reversible setup — cost if wrong: unwanted local branch/worktree.
- Use a 1 us nominal deck step with the planned 10 us maximum — 10 us nominal startup produced a first-step backward-Euler error outside the unchanged RC analytic policy — cost if wrong: an unrepresentative startup cost. Native sample evidence is retained in /tmp/m71-native-third.
- Supersede the nominal-step-only ruling with a configured 1 us maximum and nominal step — runtime_deck.py overrides both transient step arguments from max_step_seconds, and fourth-run samples proved the nominal change alone had no effect — cost if wrong: a more expensive analog workload than necessary. Preserve the analytic tolerances and freeze this before the full baseline.
- Complete broad coverage using unaffected passing records plus all affected and unfinished cases, rather than restarting unchanged native lifecycle checks — the interrupted run passed 2094 cases with 67 expected skips, and the correction changes only scripts/performance/runner.py and its tests; src/ is unchanged — cost if wrong: a missed transitive dependency. Mitigation: rerun all performance cases, all four installed performance cases, the remaining collected nodes, and the separate profile gate; reconcile every current collected node against real JUnit records with revision provenance.
- Set the full baseline's explicit outer timeout to 300 seconds, preserving the entire workload matrix — the 120 second pilot recorded an actual event-delay-1 profile timeout, while ordinary trials succeeded; diagnostic profiling is intrinsically more expensive — cost if wrong: slower timeout detection. Default/smoke 120 seconds and native 90 seconds remain unchanged. The interrupted pilot stays under artifacts/performance/m71-99691e478381 and is not qualified evidence.
- Start the single whole-branch code review while long qualification measurements run, then supply final evidence to the same reviewer — code implementation and affected tests are complete; parallel read-only inspection can reveal defects before expensive measurements finish — cost if wrong: incomplete review of late acceptance claims. Mitigation: final evidence goes to the same review thread, with no duplicate reviewer or re-review of fixes.
- Background-thread nested trace attribution remains outside qualification — required benchmark workers execute foreground native calls and callback entry aggregates retain their owner — cost if wrong: broader programmatic profiling could understate nested trace costs. Invoking-thread cProfile coverage and qualified foreground scope are disclosed.
- Correct cProfile coverage wording conservatively after observing parent sampler-thread frames and cumulative values beyond wall time — invocation on one thread does not establish exclusive thread attribution in this qualified runtime — cost if wrong: reduced confidence in profile ranking. Preserve raw artifacts, use independent bounded scopes and separate worker profiles for diagnostic corroboration; no quantitative thread-exclusive or pure-solver attribution. The metadata-only correction does not change measured operations or workloads; baseline remains at 8b6b18d with this explicit erratum.
- Complete pending evidence assessment directly after environment restart — the single independent reviewer agent no longer exists (send_input returned not found), so do not dispatch a duplicate or re-review fixed code — cost if wrong: late acceptance claims have author-only review. Original independent code findings and RED->GREEN fix evidence remain recorded.

Deferred Minor: parent `compile_project()` preparation is absent from the
preparation aggregate; whole wall time and cProfile still include it.
