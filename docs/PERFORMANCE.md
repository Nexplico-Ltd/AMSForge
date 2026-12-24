# Performance Engineering

## Standalone native Rust/ngspice worker: provisional result

The standalone Python-free worker has passed installed mixed fixtures and a
full 4096 UI CDR run in Docker and Podman. The public CLI completed the frozen
nominal/repeat/refined CDR profiles on each launcher; reference and precision
gates passed with 4,230 unchanged-policy checks per launcher. These are
correctness and resource observations, not Python/native performance results.
The independent comparison
freeze at `artifacts/performance/native-cosim/partial-rc-frozen.json` covers
only seven RC parameter rows and schedules 252 arm/launcher observations.
The audit currently reports **0 measured, 252 missing**, and
`performance_accepted=false`; neither the complete workload matrix nor the
CLI boundary has been measured. Do not compare an excluded warmup with an
ordinary trial or pool worker and CLI timings.

The evidence locations, installation gates, outstanding source-cross/CP-PLL
coverage, and explicit **NO-GO** default-migration recommendation are recorded
in [native worker provisional acceptance](acceptance/native-rust-ngspice-worker.md).
Python mixed execution remains the default; neither Python nor hybrid
execution may be retired on this evidence.

The [Rust mixed pilot](performance/rust-mixed-pilot-20261020.md) records the first
explicit Python/Rust mixed comparison after ADR-034 and an incremental frame-bound
fix. Standard-workload medians were about 2.5 times slower with the original Rust
implementation; the fix cut one dense trial from an 85.5-second deadline failure
to 43.2 seconds, with byte-identical output. A follow-up removing per-commit JSON
round trips reduced the dense Rust median from 42.0 to 37.1 seconds across three
trials per Rust arm (11.6%); a single Python reference took 23.7 seconds. This remains exploratory evidence,
not a repeated speed qualification or a reason to change defaults.


The [frame-local time follow-up](performance/rust-mixed-time-cache-20261020.md)
reduces repeated exact time decoding within each Rust physical frame. Against
checkpoint `cace94d`, the dense Docker Rust median fell from 38.313 to 32.549
seconds (15.0%). Three repeats per engine on Docker and Podman cover dense and
16-probe conditions, with matching canonical outputs in all 27 ordinary trials.
Rust remains slower than Python in both conditions; defaults are unchanged.

The [frame JSON decoder follow-up](performance/rust-mixed-json-decode-20261020.md)
reuses strict decoder setup within each frame. Against `ca06ef3`, dense Docker
Rust improves from 32.500 to 31.245 seconds (3.86%), versus Python at 24.781
seconds. The 16-probe Docker medians are 9.741 seconds for Rust and 9.039 for
Python. Podman dense medians are 31.806 and 24.931 seconds respectively. These
remain exploratory comparisons; Podman 16-probe medians are 9.791 and 9.039
seconds. All 27 ordinary trials pass semantic checks and match seven canonical
outputs. Strict validation and engine defaults are unchanged.

The [commit/native framing investigation](performance/rust-mixed-commit-profile-20261020.md)
partitions the remaining validation work without changing product code. Native
header-bound calculation serializes a header 53,356 times for 449 frames in the
standard diagnostic workload. The subsequent incremental header-size change and
its measured results follow below.

The [incremental header bound follow-up](performance/rust-mixed-header-bound-20261020.md)
removes repeated JSON allocation from native frame-size checks while preserving
serialized bounds. Docker dense Rust median improves 5.06% (31.697 to 30.092
seconds). Docker and Podman dense and 16-probe comparisons cover 27 matching
ordinary trials. Rust remains slower than Python; defaults are unchanged.

M7.1 measures the existing production project workflow. It does not optimize the
runtime, select a Rust engine, or claim faster analog solving. The engineering
runner lives in the repository; simulation uses the installed `amsforge` package.
Python >=3.11 and Linux procfs are required for the trial handshake. Qualification
uses the pinned Python/native toolchain and both Docker and Podman.

## Run a measurement

From a clean committed checkout in a pinned environment:

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m scripts.performance.runner \
  --config scripts/performance/smoke.json --output-dir /artifacts/smoke
python -m scripts.performance.runner \
  --config scripts/performance/baseline.json --output-dir /artifacts/baseline
```

Use the pinned environment's Python. For container use, mount this checkout at
`/workspace` read-only and an output parent at `/artifacts` writable. Set
`AMSFORGE_BENCHMARK_LAUNCHER` and `AMSFORGE_BENCHMARK_IMAGE_ID` to the actual
launcher and inspected image ID. Native dependencies and installed package
identity are recorded separately. Do not set `PYTHONPATH=src` in installed
qualification. Container startup and image building are outside CLI timing.

The destination must be new and its parent must exist. Successful and complete
failed reports publish atomically without replacing another writer. A cleanup
failure, cancellation or operational report failure retains a private `.NAME.performance-*` directory and
prints its location. Exit codes are 0 for a fully successful matrix, 2 for invalid
configuration, 1 for operational/execution/measurement/semantic failures, and 130
for cancellation. Failed repetitions are retained, never silently retried.
Trial directory IDs use a deterministic SHA-256 fallback when a valid scenario
ID plus its mode/repetition suffix would exceed 128 characters. The original
scenario ID remains in every record. Diagnostic stdout/stderr capture is limited
to 1 MiB; `log_truncated_bytes` declares discarded diagnostic bytes. Simulation
traces are separate and are not truncated by this limit.

## Workloads and trial modes

`baseline.json` contains seven scenarios per family: a center and one-axis
variations in source-event density, simulation duration and scalar probe count.
All sources retain 32 scalar candidates. Mixed nonzero selections additionally
record the derivative-backed RC output voltage at accepted samples. Requested
sampling is disabled. Bridge identities are distinct from variable identities.

The event family exercises blocking writes, same-value NBA commits, zero-delay
continuations and positive delays. The mixed family adds real RC state, binary
A2D hysteresis and D2A feedback. Its nominal and maximum step are 1 us;
the finer startup step is needed to satisfy the existing independent
analytic RC policy, not to weaken tolerances. The adapter derives the native
transient step from this configured maximum, overriding the deck step.
The RC check uses absolute
tolerance `1e-6` plus relative tolerance `1e-4`, inherited from physical RC tests.
Source-event density counts recurring activations per tick, not DES dispatches.

Each scenario runs sequentially in fresh processes: one excluded warmup, five
ordinary repetitions, one instrumented trial and one profiled trial. The outer
deadline defaults to 120 seconds; the full baseline explicitly uses 300 seconds
to accommodate diagnostic profiling at the largest event scale. The mixed
production budget remains 90 seconds and
resource sampling to 0.01 seconds. `smoke.json` runs one shorter scenario per
family, no warmup and one trial per mode. It cannot qualify a full baseline.

Ordinary trials install neither internal timers nor cProfile. Instrumented trials
aggregate timers/counters; profiled trials additionally save parent and mixed
worker cProfile output. cProfile is enabled in the invoking Python thread.
Qualification parent profiles also contain sampler-thread frames and cumulative values exceeding wall time;
thread attribution is not guaranteed. Use profiles as diagnostic call-structure
evidence, not quantitative per-thread or wall-time partitions. Native callback
aggregate timers capture the owning collector across threads.
Never pool profiled and ordinary timings or different launcher/environment groups.
Warm caches are possible; no OS cold-cache guarantee or system cache flush occurs.

## Timing and resources

Wall time includes launch, Python startup, production preparation, fresh native
compilation, simulation, production verification/publication and exit. Input and
probe-plan generation, post-run semantic/analytic validation and report generation
are excluded. Internal stage timers identify process scope and inclusive versus
exclusive duration. Nested same-thread children are subtracted for exclusive
values; cross-thread and cross-process durations can overlap. Uncovered time
remains unattributed. A native call includes callbacks and other native work;
neither it nor an arithmetic residual proves pure solver time.
The coordinator execution scope includes initialization; the separate setup
scope records adapter construction and circuit initialization. Their cumulative
totals are not disjoint phases and must not be added into a wall-time partition.

Diagnostic finalization scopes expose durability synchronization separately:
`trace.finish` covers a trace sink's lock, final buffered flush, stream flush,
fsync and close; its nested `trace.fsync` covers the `os.fsync` invocation.
`recording.fsync` is nested inside the existing `recording.finish` scope and
covers synchronization of the completed gzip stream. These timers retain
process ownership: mixed worker finalization is reported as worker telemetry,
not parent work. Per-file rename and final directory publication are outside
the sink finish scopes. See [finalization metrics](performance/m74-finalization-metrics.md).

Finish counters count invocations, including calls on an already closed sink;
fsync counters count synchronization attempts only when a sink needs finishing.
Failed attempts close their active scopes before propagating the original error;
failed runtime jobs retain the existing telemetry-publication policy. Historical
metrics lack these names, and historical `recording.finish` exclusive time
included synchronization that is now attributed to its nested scope. Missing
historical values are unmeasured, not zero. The private telemetry shape remains
schema `1.0`; strict older readers may reject the expanded name vocabulary.
Use matching software revisions to read newly generated telemetry.

Elapsed fsync time includes kernel work and scheduling, not solely storage wait.
Nested inclusive timings overlap, as do parent/worker waits. These scopes are
diagnostic observations and do not change ordinary qualification budgets.

Resource collection follows ancestry across process groups and retains observed
PID/start-time identities after reparenting. CPU is the sum of observed cumulative
own user/system counters; parent child totals are not added again. Short-lived
unobserved descendants and terminal increments can be missed, so sampled CPU and
OS context switches are explicitly partial. Logical synchronization counts are
separate from actual OS context switches.
Cleanup checks each known PID/start-time identity independently of sampled
resource scans. Unreadable process state cannot establish termination; uncertainty
prevents publication and subsequent trials. Monitoring waits are bounded by the
remaining deadline, and expired handshakes do not release production work.

RSS is summed concurrently at each snapshot, then maximized. It is not the sum
of per-process peaks or exact unique memory: shared pages can repeat and short
peaks can be missed. The requested interval and sample count are recorded.
Sampler CPU is excluded because it is outside the trial tree, but external
sampling can perturb execution. Missing metrics carry null and a reason, never
a synthetic zero. Internal collectors retain fixed-name aggregates, not a
per-event history.

Event throughput is validated event-trace rows divided by end-to-end wall time.
Output bytes count only simulation artifacts, excluding profiles/reports.
Callbacks, analog advance calls and named coordinator operations are measured
only in diagnostic trials; ordinary traces supply event/assignment counts.
These are operation-entry counts and include initialization where that operation
is invoked. The internal `sync.*` counters do not imply OS context switches.
Aggregate preparation scopes cover `_prepared()`. Event-only project simulation
reuses the parent's prepared design and IR, so it prepares once. Mixed execution
still prepares captured input independently in the supervised worker; parent and
worker preparation scopes are separate process observations. Historical M7.4
qualification predates this optimization: its first parent `compile_project()`
pass is absent from the preparation aggregate. Do not compare these aggregate
values across revisions as if their coverage were identical. See the
[preparation investigation](performance/m74-preparation-investigation.md).

## Artifacts, provenance and interpretation

Strict JSON schema `1.0` rejects unknown configuration fields, duplicates, invalid
numeric types, unsupported versions and nonfinite values. A report contains
resolved configuration, environment identity, captured workload inputs, per-trial
records/logs, simulation directories, telemetry/profiles, `summary.json` and
`report.md`. Input paths saved by simulation refer to the original staging
location; after report publication use the retained inputs to regenerate runs,
rather than treating those historical source paths as live commands.

Provenance includes source revision/dirty state when available, actual benchmark
file hashes, captured input hashes, package/dependency/native tool identities,
image identity, CPU/OS, affinity, cgroup limits and selected thread settings.
Minimal images can use their pinned build revision when git is absent; missing
observations remain explicit. Unrelated environment variables are not collected.

Every trial remains in JSON. Distributions use successful non-warmup samples,
minimum/maximum/median and `statistics.quantiles(method='inclusive')` quartiles;
a singleton uses its own value for both quartiles. Missing metrics are excluded
from numerical distributions with availability counts and limitations retained.
Timings and resource values naturally vary; deterministic behavior applies to
workloads, semantic artifacts and aggregation for fixed trial records.

Review ordinary distributions and separate worker profiles together before
choosing M7.2 work. Freeze workload-specific improvement targets and regression
budgets after baseline review, before evaluating an optimization. No performance
threshold is added to CI. CDR remains local and optional under ADR-028; external
CP-PLL inputs retain ADR-027's boundary.

See [M7.1 acceptance](acceptance/m71-performance-baseline.md) for executed gates,
recorded evidence, and qualification status. The first bounded trace/recording
optimization unit and its incomplete target result are recorded in
[M7.2 acceptance](acceptance/m72-trace-recording.md). Its full comparison helper
reports each target and regression/RSS criterion separately; its failed status
means a valid measurement missed a frozen improvement target, not invalid evidence.

## M7.3 Rust event core

M7.3 is complete: ADR-030 adopts the optional event-only Rust engine after
revision `bdabc01` passed the frozen correctness, performance and memory gates
in Docker and Podman. Python was the default at qualification and remains the
reference engine; ADR-033 subsequently changes the event-only default. See
[M7.3 acceptance](acceptance/m73-rust-event-core.md).

The qualification helper (`scripts/performance/qualify_rust.py`) and comparator
(`scripts/performance/compare_rust.py`) produced the 112-trial matrices recorded in the
acceptance record. Only those complete, same-image matrices support a timing claim; M7.2
samples are not reused.

## M7.4 original event compatibility qualification

The candidate implements extended event features with four frozen repository
workloads in `scripts/performance/event-compat.json`. They use independent
closed-form semantic oracles. Select that configuration with `qualify_rust
--config scripts/performance/event-compat.json` and compare complete matrices
with `python -m scripts.performance.compare_event_compat --control CONTROL
--candidate CANDIDATE --output NEW_REPORT`. Baseline comparison still uses
`compare_rust`; its inputs and budgets are unchanged.

All 576 trials completed successfully. Added-workload wall/RSS gates passed in
both launchers; seven existing baseline wall gates missed (four Docker, three
Podman). This original frozen experiment was a valid performance no-go. Its later
ADR-031 re-qualification passed all frozen baseline, compatibility and two-wheel
regression gates in both launchers. See the
[original M7.4 record](acceptance/m74-rust-event-parity.md) and the
[ADR-031 re-qualification record](acceptance/m74-rust-event-parity-adr031-20261019.md).
The owner subsequently adopted the qualified extension under ADR-032. Mixed
candidate trials use Python in both arms; their wall ratios are reported as noise
controls, not gates. Python remains the reference; ADR-033 subsequently makes
Rust the default for event-only simulation. Benchmark runners continue to pass
explicit engine policies, so their default Python policy is unchanged.
No samples were retried, replaced or pooled in either experiment.

## M7.4 finalization cost reductions

Diagnostics under `artifacts/m74-fsync-os-20261018` attribute the large run-to-run
variation of the observed M7.4 misses to final-trace and recording `fsync` calls
that wait for ext4 journal commits (`jbd2_log_wait_commit`). Both engine arms issue
the same synchronization, so the variation is not a Rust runtime cost. Mixed
scenarios resolve to the Python engine in both arms and cannot show a Rust gain.

Two behavior-preserving changes reduce common cost for both engines:

-   Event-only runs prepare the project once in the supervising parent and reuse
    the result (`prepared=` argument). Mixed runs still prepare in the parent and
    again in the worker process. This is intentional: elaboration (about 0.18 s of
    a 0.20 s preparation on the mixed benchmark; IR construction is about 0.014 s)
    is needed by the parent to choose the execution route, and the worker rebuilds
    from the captured source bytes so its result does not depend on parent-supplied
    objects. Handing the elaborated design across the process boundary would add a
    serialization trust boundary for a gain of roughly 5-7% on runs that the Rust
    engine does not accelerate.
-   All staged streams (trace sinks and the probe recording) are sealed and
    synchronized concurrently (`runtime/durable_sync.py`) before publication, so
    the `fsync` calls can share one journal commit. Publication still waits for
    every synchronization to succeed, and a failed synchronization aborts the run.
    Durability is unchanged. Instrumented runs still record `trace.fsync` and
    `recording.fsync` per stream, now overlapping across threads; `trace.finish` and
    `recording.finish` of the concurrent path cover only the work after the shared
    synchronization, so they no longer include it.

Development A/B measurements (Python engine, fresh process per run, arms
alternated, one host, not qualification evidence):

| Change | Condition | Result |
|---|---|---|
| Single preparation | quiet host, 7 runs per arm | wall median 0.74-0.81 of before on three event workloads |
| Concurrent synchronization | quiet host, 30 runs per arm | wall ratio 0.995-0.998; no slow `fsync` occurred |
| Concurrent synchronization | competing `fsync` writer on the same ext4 device, 30 and 50 runs per arm | wall median ratio 0.67-0.83; means and p90 lower in every comparison (Mann-Whitney p 0.0007-0.035 for the 50-run set) |

The competing load is synthetic and weaker or different from the host stalls in
the diagnosis. Docker, Podman, the Rust engine policy and mixed scenarios were not
measured. These numbers do not change the Python default, any threshold or
tolerance. A qualification decision requires the complete frozen matrix; see the
later ADR-031 re-qualification record for its measured environment and limitations.

## M7.4 re-qualification tooling under ADR-031

ADR-031 (accepted on `main`, 2026-10-18) treats the Python-versus-Python wall ratio of
mixed scenarios as a noise control instead of a gate. The tooling below applies it
without touching product code or the historical drivers, configurations and
comparators, which remain valid for the M7.3 and M7.4 records.

-   **Interleaved arms.** `python -m scripts.performance.runner --config CONFIG --arms
    ARMS.json --output-dir NEW_DIR` runs two arms in one process, alternating which arm
    goes first on every repetition, and writes one complete report tree per arm label
    under `NEW_DIR`. An arms file is `{"schema_version":"1.0","arms":[{"label",
    "pythonpath","event_engine"},{...}]}` with exactly two arms; `--arms` cannot be
    combined with `--event-engine`. Each tree records `loaded-code.json`, the digest
    of the `amsforge` package files its trials import.
-   **Configurations.** `baseline-adr031.json`, `event-compat-adr031.json` and
    `regression-adr031.json` use one warmup and fifteen ordinary samples. The earlier
    five-sample configurations keep their hashes.
-   **Engine comparison.** `python -m scripts.performance.compare_adr031 --control
    DIR --candidate DIR --config baseline|event-compat --output NEW_REPORT` keeps the
    event gates (wall 1.05, dense 0.80, RSS) and requires identical trace artifacts.
    Mixed scenarios report wall ratios, pair ratios and a Mann-Whitney p value without
    gating on wall time; RSS and output identity still gate.
-   **Regression comparison.** `compare_regression` compares two installed wheels with
    the Python engine over six frozen scenarios using the same formulas, and requires
    each arm's loaded-code digest to equal the frozen one.
-   **Environment probe.** `env_probe` records pressure, disk statistics, load and a small
    `fsync` sample around each execution. It never gates and never substitutes zero for an
    unreadable source.
-   **Freeze and driver.** `freeze_adr031` refuses a dirty tree or any difference in
    `src/` and `native/` from the frozen candidate base and records wheel digests.
    `qualify_adr031` runs the three executions per launcher and keeps every log, probe and
    hash.

-   **Audit.** `python -m scripts.performance.audit_adr031 --evidence-root DIR --output
    NEW_REPORT` re-checks a finished evidence tree: the hash inventory, the three
    executions and their exit codes, that the freeze revision, wheel hashes and the
    execution start times agree with the freeze commit, that each arm's resolved
    configuration equals the frozen file, that every scheduled trial exists once, succeeded
    and equals its original `trial.json`, that no private stage was retained, and that
    every probe exists. The G1 correctness suites are the existing ones, run on the freeze
    revision with their documented commands; the acceptance record lists the exact
    commands and results.

Timing noise is handled by interleaving and sample count, not by retries, replacement
or exclusion. The environment records may be cited to explain a miss; they never
invalidate it.

## Native mixed RC comparison (Task 15, partial)

The legacy `native-cosim.json` freeze remains a worker-only, preflight-only
schedule: 252 observations over two launchers, with no executable identity
binding. It does not execute measurements. New experiments first prepare the
seven approved RC rows in one pinned launcher environment:

```bash
python -m scripts.performance.native_cosim_execution \
  --config scripts/performance/native-cosim.json --inputs NEW_INPUTS \
  --launcher docker --image-id sha256:ACTUAL_IMAGE_ID
python -m scripts.performance.native_cosim_freeze \
  --config NEW_INPUTS/comparison-config.json --output NEW_FROZEN.json
python -m scripts.performance.native_cosim_runner \
  --frozen NEW_FROZEN.json --artifacts NEW_RUNS
python -m scripts.performance.native_cosim_audit \
  --frozen NEW_FROZEN.json --artifacts NEW_RUNS
```

Use a matching installed optional Rust extension and a release native worker
selected by `AMSFORGE_NATIVE_COSIM_WORKER`. Run Docker and Podman separately,
sequentially; pass each actual immutable image ID. Input paths must retain their
absolute container locations for execution and audit. Preparation binds package,
harness, templates, Python, extension, worker, compiler and ngspice bytes before
timing. The compiler PATH is frozen and checked. All worker arms read identical
prepared bundle bytes. CLI arms independently invoke the public command and
include frontend preparation, supervision, production validation and publication.
The worker boundary includes fresh process startup, compilation, simulation,
sealed private results and terminal completion; external input preparation,
selection and independent validation are outside its timing.

Each launcher schedules 252 independent invocations: seven rows, two boundaries,
three arms, one excluded warmup and five ordinary trials in the approved rotation.
The production budget remains 90 seconds; the CLI outer deadline is 120 seconds.
Independent worker validation has a separate bounded 120-second budget. Procfs
sampling uses 0.01 seconds and the existing ancestry/cleanup monitor. Concurrent
RSS sums can count shared pages repeatedly and miss short peaks; sampled CPU can
miss short-lived descendants and terminal increments. Worker observations exclude
the external measurement/validation parent. No cache flush or cold-cache claim
is made. No internal telemetry or profiler is enabled in these ordinary trials.

Run ordinary measurements without concurrent builds, tests or profilers, as
required by the approved design. Finish implementation and verification before
creating the official freeze.

Every completed attempt retains its command, raw process outcome, wall time,
resource observations, validation results and scientific digests. The exclusive
journal prevents retries/resume; cancellation or uncertain cleanup stops further
trials. The audit reopens saved records, reruns independent RC semantics and
waveform checks, and compares scientific bytes across arms. Failed, missing,
profiled, incorrectly typed, identity-mismatched or unsafe observations prevent
cell qualification. Medians exclude only the frozen warmups. Per-cell native/Python
wall and RSS budgets are reported separately for worker and CLI boundaries.

These RC experiments remain `matrix_scope=partial-rc-only`, with
`performance_accepted=false` even when all RC cells pass. Full source-cross,
analog-dominated, CDR/CP-PLL performance cells and the shipping-Python regression
control remain required. The Python mixed execution default is unchanged.

An experiment carrying `protocol-deviation.json` with `status=invalid-protocol`
is quarantined: the audit retains observation/completeness counts, suppresses
performance ratios, and refuses qualification; the runner cannot resume it.
Independent semantics are not revalidated by this quarantine summary. Keep the
raw data and reason, and use a new freeze/output directory after correcting the
protocol. Never replace a slow or failed trial within an existing experiment.

The initial Docker RC experiment under
`artifacts/native-cosim-task15-runner/docker-rc` was stopped after 174 completed
observations because small unit tests ran concurrently with ordinary trials.
Its 174 observations and 78 unexecuted cells are retained in
`quarantine-audit.json`; both performance acceptance flags are false. The queued
Podman experiment was stopped before launch. These are diagnostic artifacts and
provide no official timing qualification. A fresh isolated experiment remains
required after implementation and verification finish.

## Full native CP-PLL correctness helper

`tests.backend.native_cp_pll_acceptance` prepares and checks the existing full
40 us CP-PLL profile; it does not create ordinary performance distributions.
Use a read-only union of the authored `benchmarks/cp_pll` files and all 14
explicitly configured, hash-verified external inputs, mounted at the historical
`/workspace/benchmarks/cp_pll` path. No automatic acquisition is performed.

```bash
python -m tests.backend.native_cp_pll_acceptance prepare --step-ps 10 \
  --output /artifacts/prepared-10
python -m tests.backend.native_cp_pll_acceptance run \
  --case /artifacts/prepared-10/case.json --boundary worker \
  --output /artifacts/worker-nominal-1
```

Run two separate nominal attempts for each worker/CLI boundary, then prepare
2 ps refinement after the nominal runs finish. Use `compare` with their three
run directories. Every execution keeps the 1800-second cap; nominal CLI parent
high-water RSS and sampled concurrent process-tree RSS independently retain
512 MiB limits. Independent verification has a separate bounded budget.
The CLI wrapper records actual final parent `ru_maxrss`; direct worker scope
excludes that external verifier. Container cgroup peaks are separate observations.

A fresh attempt identity, native executable/core/build identity, complete CLI
publication seal, raw measurements, parent memory, terminal evidence and saved
scientific bytes are bound into acceptance records. Final comparison rejects
reused directories/results, duplicate attempts, changed native implementations,
and modified execution evidence. Independent normalization writes only into a
separate verification view, preserving sealed worker outputs. External CLI
orchestrators must seal their publication immediately after execution with
`seal_case_output` and retain the same attempt identity in `measurement.json`.
These helper contracts do not replace the required real installed physical runs.

## Full comparison infrastructure, format 2.0

The prepared local environment and the current CP-PLL numerical repeatability
blocker are recorded in the [2026-10-23 handoff](handoffs/2026-10-23-cp-pll-repeatability.md).
The partial physical observations do not qualify the complete matrix.

The fresh `scripts.performance.native_comparison` package is independent of the
historical partial RC harness. It does not adopt or resume the quarantined RC
observations. Its full schedule contains 16 workloads, separate worker/CLI
boundaries, P/H/N plus original shipping-Python before/after controls, and 960
attempts per launcher (1,920 across Docker and Podman). One warmup per arm is
recorded but excluded from the five ordinary observations. Run launchers
sequentially, without concurrent builds, tests or profilers.

Prepare exact inputs and explicit full shipping commit IDs outside timing:

```bash
PYTHONPATH=src:. python3 -B -m scripts.performance.native_comparison.capture \
  --output artifacts/comparison-v2/inputs \
  --cp-pll-sources "$AMSFORGE_CP_PLL_SOURCE_DIR" \
  --shipping-before "$SHIPPING_BEFORE_COMMIT" \
  --shipping-after "$SHIPPING_AFTER_COMMIT"
```

Capture validates all external CP-PLL hashes and never acquires or adapts models.
The existing fixture horizons, solver/numerical policies, recording bytes and
production limits remain authoritative. Shipping snapshots include tracked
package data and execute original raw-worker/CLI routes. Their `repo` records the
canonical Git object database location; freeze and audit compare every package
file to the immutable commit tree, so transferred re-audits must retain that Git
object database at the recorded mount path. An unsupported old
snapshot is an explicit compatibility failure, not a fallback to prepared P.

Supply an execution JSON object with exactly `python`, `native_worker`, `tools`,
`images`, `environment`, `packages`, `dependencies`, `build` and `cache_policy`.
Paths must refer to their actual execution locations. `tools` names python,
native_worker, openvaf, ngspice, zlib and extension; each value has absolute
resolved `path` and `sha256`. `images` maps docker/podman to immutable `sha256:`
image IDs. `packages` is a list of `{root, inventory}` objects with complete
relative-file SHA-256 inventories, including the loaded AMSForge package.
Do not include generated Python caches in captured package roots; use `-B`.
Scientific JSON objects are compared through strict canonical JSON hashes;
sealed inventories still bind their original bytes. Scientific streams and
required gzip recordings retain exact byte comparisons.
`dependencies` is the installed name/version mapping. `environment` specifies
the complete effective child environment, including `OMP_NUM_THREADS=1`, Python
selection paths and tool paths; new inherited variables are rejected.

`build` contains `source` and `release` SHA-256 identities, `native_engine` and
`native_build` from the selected executable's identity probe, `prepared` mapping
python/rust-hybrid to production prepared-worker build identities, `hybrid_engine`
from the matching extension, and `closure`, a list of nonempty `{root, inventory}`
evidence inventories covering transitive libraries and child execution. These
records are consistency evidence, not authenticated attestations. Freeze validates
the selected executable and product identities rather than accepting labels alone.

Prerequisites JSON contains `stages`, with required stage names implementation,
review, tests, release-build, installed-mixed, installed-source-cross,
installed-cdr and installed-cp-pll. Each entry has exactly `stage`, `status`,
`build`, `images` and `evidence`: status must be passed, build/images must match
execution, and evidence is a nonempty list of complete `{root, inventory}`
records. Each evidence root must contain a hashed `qualification.json` receipt
with the comparison format/schema (2.0), kind qualification, stage, status passed,
mode qualification, launcher, build, image, capture_sha256 (canonical digest of
the capture cases), exact ordered case_ids and checks. Installed receipts cover
each launcher separately and bind its observed image; global receipts use null
launcher/image. Development or failed reports cannot satisfy these receipts.
The checks object maps required check names to passed: implementation requires
interfaces-complete; review whole-branch-review; tests focused/regression;
release-build release-identity/dependency-closure; installed-mixed
worker/cli/recording/cleanup; installed-source-cross adds saved-replay and
child-execution; installed-cdr requires worker/cli/nominal-repeat/refinement/
reference-families; installed-cp-pll requires worker/cli/nominal-repeat/refinement/
reference-correlation. The source-cross set is worker/cli/saved-replay/recording/
child-execution. Receipt case IDs cover the stage family (all eight RC, all six
source-cross, full nominal CDR or CP-PLL); global receipts cover all 16 cases.
These are machine-readable qualification records, not a permission to relabel
smoke observations. Installed stages cover both launcher identities. Official execution
requires a release native build and all prerequisite evidence. An empty stages
list is permitted only for an explicitly nonqualifying development freeze.

```bash
PYTHONPATH=src:. python3 -B -m scripts.performance.native_comparison.freeze \
  --capture artifacts/comparison-v2/inputs/capture.json \
  --execution artifacts/comparison-v2/execution.json \
  --prerequisites artifacts/comparison-v2/prerequisites.json \
  --mode development --output artifacts/comparison-v2/frozen.json
```

Freeze binds the complete schedule and harness/validator source hashes before
any trial. Development results never become official by relabeling their mode;
required prerequisite checks run again on loading and single-trial execution.
Creating an official freeze and running official timing remain later activities,
after implementation and physical qualification are finished.

The runner executes a complete launcher slice in the configured environment;
it does not launch a container implicitly. Preserve canonical captured paths
when preparing container mounts. For official execution the launcher wrapper
supplies `AMSFORGE_COMPARISON_IMAGE_ID` matching the actual inspected image.

```bash
PYTHONPATH=src:. python3 -B -m scripts.performance.native_comparison.run \
  --frozen artifacts/comparison-v2/frozen.json --launcher docker \
  --artifacts artifacts/comparison-v2/runs
PYTHONPATH=src:. python3 -B -m scripts.performance.native_comparison.run \
  --frozen artifacts/comparison-v2/frozen.json --launcher podman \
  --artifacts artifacts/comparison-v2/runs
PYTHONPATH=src:. python3 -B -m scripts.performance.native_comparison.audit \
  --frozen artifacts/comparison-v2/frozen.json \
  --artifacts artifacts/comparison-v2/runs \
  --output artifacts/comparison-v2/audit.json
```

Commands use exclusive outputs. A run directory cannot be resumed or retried.
The journal durably records start before launch and finish after sealing the
attempt. Unfinished starts remain interrupted; never-started rows remain missing.
Failures, cancellations, cleanup problems and available failure RSS are retained.
Nonfinite metrics become explicit diagnostics and cannot qualify. A local launcher
lock prevents overlapping harness executions sharing that experiment root; it
does not establish host-wide inactivity.

Worker time includes compilation, execution, recording and durable terminal
output. CLI time also includes preparation, supervision, production validation
and public publication. Independent analytic/reference checks and hashing run
after timing. Validators receive private copies; original inventory checks run
on exception paths as well. The frozen retention policy is
`validated-summary-only`: after the independent check passes and the source
inventory is rechecked, the runner records the complete result-file inventory,
byte count, scientific digests, validation summary, process measurements, and a
compact receipt bound to the frozen manifest. The complete compact summary is
durably written before the result or verification-copy trees are deleted. Failed
or interrupted attempts retain their available output for diagnosis and cannot
qualify.

The audit verifies each compact receipt against the retained measurement, trial
record, frozen identity, output inventory digest and scientific-validation
summary. It compares arm digests and computes medians from the retained ordinary
measurements. Because large output trees have been removed, a later audit cannot
replay the simulator or independently rerun the physical reference checks; those
checks ran immediately for each trial before deletion. The receipt chain detects
accidental or partial changes, but is not a cryptographic signature. Reports
state `raw_result_replay_available=false`. Keep the compact records, frozen
inputs, source inventories, bounded logs and launcher journal together.

For successful trials, this retention policy bounds disk use by the largest
single trial plus captured fixtures and compact records, rather than the sum of
every simulation output. Failed or interrupted trials retain their available
outputs for diagnosis, so their sizes can accumulate across attempts. The trial
must still have enough temporary space for both its result and the independent
validation copy. If that check fails, the trial is incomplete and
the runner does not replace or retry it. Architecture/correctness prerequisites
and performance are reported separately. Shipping before/after effects are
reported without a new threshold.

Physical development smoke is a separate required gate, with one nonqualifying
attempt for all 160 case/arm/boundary combinations per launcher. Supply
`AMSFORGE_NATIVE_COMPARISON_V2_CONFIG` pointing to JSON with docker and podman
objects, each containing `image` (immutable ID), `frozen` (absolute in-container
path to a full development freeze) and `mounts` (list of absolute host `source`
and container `target` paths, mounted read-only). The helper mounts this checkout
at `/workspace` read-only and a new private artifact directory at `/artifacts`.
Use prebuilt images containing the matching native executable, optional extension,
OpenVAF, ngspice and Python dependencies. The helper does not build products.

```bash
PYTHONPATH=src:. AMSFORGE_REQUIRE_NATIVE_COMPARISON_V2=1 \
  python3 -m pytest -q tests/integration/test_container_native_comparison_v2.py
```

Missing configured images/freezes fail this required gate. Optional discovery
skips do not establish physical integration. This infrastructure checkpoint has
no official measurements and does not establish complete installed qualification.

The independent code review identified and corrected selected-engine validation,
mandatory recording, qualification receipt decoding, observed library/extension
binding, cleanup measurement retention, Git-tree snapshot provenance and raw CPU
record validation. Shared monitoring retains its unsafe cleanup exception and
now attaches available sampled measurement for callers that preserve it.

The required development smoke subsequently passed all 160 combinations on Docker and all 160 on Podman after correcting the pinned OpenVAF call-expression
equality defect. All sixteen cases, all five arms and both boundaries were
exercised; full 4096 UI CDR and 40 us / 10 ps CP-PLL outputs passed independent
validation and required scientific comparisons. See the [complete correction
and evidence record](handoffs/2026-10-23-cp-pll-repeatability.md) for immutable
identities, separate launcher environment freezes, preserved setup failures and
verified archives. Comparison-plan Task 9 is complete. These development results
do not establish Task 14 installed qualification or accept official performance.
