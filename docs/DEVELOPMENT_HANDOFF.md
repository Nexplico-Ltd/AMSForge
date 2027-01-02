# Development Handoff: v0.4 MVP Accepted

Latest stop-and-transfer instructions: [2026-10-22 native co-simulation handoff](handoffs/2026-10-22-native-cosim.md). Read this before the historical checkpoints below.

## Native Rust/ngspice continuation (2026-10-22)

The native mixed worker now has installed Python-free Docker/Podman evidence
for short mixed fixtures, one source-cross fixture, and the full frozen 4096 UI
CDR profile. The public native CLI passed nominal, repeated nominal and refined
CDR runs on both launchers, with all six reference families and 4,230 precision
checks per launcher. These results qualify only the named profiles and do not
establish performance parity or a default migration. The fair-comparison runner now supports identity-bound RC experiments with
independent worker and CLI invocations, retained failures and per-cell audits.
Its legacy 252-observation worker-only freeze remains unmeasured; the new RC
experiment is still partial and does not qualify performance adoption. Full source-cross coverage and optional external CP-PLL remain open.
See the [native-worker acceptance record](acceptance/native-rust-ngspice-worker.md)
and [continuation handoff](NATIVE_COSIM_HANDOFF.md). Mixed execution remains
Python by default.

Current CP-PLL source scope is defined by ADR-027: copied models are external
optional inputs selected by `AMSFORGE_CP_PLL_SOURCE_DIR`. The CP-PLL commands
below are historical and now require that separately prepared workspace. See
`benchmarks/cp_pll/README.md` for current setup. Required M4.1 qualification uses
three bundled-source stages: packages, broad regression, and Docker/Podman
profiles. CDR tests are excluded from CI under ADR-028; independent
capacitor/native checks remain required.


## Current status and active work

v0.4 / MVP is accepted for the documented supported subset and noise-free
4096 UI CDR. All ten PRD Section 8 criteria and qualification identities are in
[the final MVP record](acceptance/v04-mvp.md). Both Docker/Podman launchers
and development/CI profiles pass the installed offline public workflow with
exact dependency pins and complete environment manifests.

M4.1 prepares the initial public GitHub source release; the first public version is 1.0.0
(notes in `docs/releases/1.0.0.md`). The package version is `1.1.0`
(notes in `docs/releases/1.1.0.md`).
v0.5 development may proceed in parallel with M4.1; M4.1 publication and
release gates remain required before the v0.5 release. The first v0.5
increment is a diagnostic explainer based on existing `amsforge analyze
--format json` output; it does not change compiler semantics. Publication and
public CI remain separate M4.1 gates. Heavy qualification runs sequentially;
native builds use two jobs. See [the release checklist](release/CHECKLIST.md)
for current blockers.

The approved [initial v0.5 diagnostic skill design](superpowers/specs/2026-10-12-v05-diagnostic-skill-design.md)
defines the first increment's data preservation, failure handling, and test
scope. The repository-local `amsforge-diagnostics` skill now wraps the
existing analysis CLI, preserves schema 1.0 reports in a JSON envelope, and
provides category-level links to documented next checks. It does not change
compiler semantics or invoke a backend or simulator. The skill is not included
in the release wheel or sdist and is not automatically installed into an
external agent configuration. The helper's 30-second timeout and exit codes
0/1/2 are documented in [the usage guide](AGENT_SKILL.md). Tests under
`tests/agent` run in pull-request CI; the existing CDR exclusion remains in
place. Focused validation on the implementation branch passed 98 tests with
one CDR-related test deselected; this is not M4.1 release qualification.
Review the [implementation plan](superpowers/plans/2026-10-12-v05-diagnostic-skill.md)
and current branch status before integration. M4.1 publication and release
gates remain pending.

The sections below retain chronological checkpoint and diagnosis history.
Their earlier pending status is superseded by the final MVP record. Raw
evidence remains in the preserved `cdr-vctrl-diagnosis` worktree; Git does not
transfer ignored run directories.

## Accepted starting point

M3 / v0.3 source-to-CLI mixed-signal synchronization is complete under
ADR-012. The explicitly adapted, noise-free CP-PLL loop passed its six-run
Docker/Podman compatibility checkpoint toward M4. Its tested source revision,
container and native library identities, fixed input hashes, measurements,
resource use, and limitations are in
`acceptance/cp-pll-adapted-closed-loop.md`. This does not accept the original
upstream PLL, noise equivalence, the behavioral CDR, or the v0.4 MVP.

The 6-run physical gate passed at source revision `a29050bd8d26a9f3f0280e4d3ab969462b698b3a`.
Later commits adjusted test license headers, the outer container-command
timeout, and an automated check of four immutable acceptance inputs. They did
not change the model, solver policy, reference data, or numerical budgets.
The final broad regression on that later tree passed 1282 tests with one
optional host-library skip; the two expensive CP-PLL primary cases were
excluded because the prior six-run gate and a later accepted Podman three-run
check already covered them. These are distinct validation results, not a
claim that the entire suite passed in one final invocation.

## Move to another Linux machine

Push the locally merged `main` branch from the current machine when ready:

```sh
git push origin main
```

On the other machine, create a fresh checkout and confirm its revision and
clean working tree:

```sh
git clone git@github.com:Nexplico-Ltd/AMSForge-dev.git AMSForge
cd AMSForge
git switch main
git pull --ff-only origin main
git log -1 --oneline
git status --short
```

For an existing checkout, start at `cd AMSForge` and omit the `git clone`
command.

Use Python 3.11 or newer for host tests. The pinned CI container uses Python
3.12.3, ngspice 44.2, and OpenVAF 23.5.0. Install the application and host
test dependencies in a fresh environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e . --no-deps --no-build-isolation
PYTHONPATH=src:. .venv/bin/python -m pytest tests/docs tests/benchmarks/test_cp_pll_policy.py -q
```

For the mandatory physical CP-PLL acceptance, install and enable both Docker
and Podman, and allow access to the pinned OCI base image in
`docker/Dockerfile.ci`. Run from a clean committed checkout:

```sh
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. \
  .venv/bin/python -m pytest tests/integration/test_container_cp_pll_closed_loop.py -q
```

This command rebuilds images for the new revision and executes two 40 us
nominal runs plus one 2 ps convergence run per launcher. It takes substantial
time and disk space; use it for a relevant implementation change or acceptance
gate. Run the full regression with the same required-container environment
before claiming a new release acceptance:

```sh
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. .venv/bin/python -m pytest -q
```

Raw reports under the ignored `.superpowers/` and `artifacts/` directories
remain on the original machine and are not transferred by Git. The tracked
acceptance document preserves their reviewable measurements and identities.
Regenerate physical evidence on the new machine when a new source revision
needs acceptance. `requirements.lock` now pins build, runtime and test
dependencies; the qualified development/CI environment manifests report
`validation_status: complete`.

## Continue after M4

Public `verify RUN_DIR --reference benchmarks/cdr --output-dir VERIFY_DIR`
and `report VERIFY_DIR` are accepted for the frozen nominal CDR. Runs retain
original input snapshots; older runs lacking `cdr_input_evidence` must be
regenerated. See README for numerical-failure versus input-error exit codes
and immutable output behavior.

Preserve the independently repaired reference, archived original bundle,
source/stimulus bytes and numerical policy. Follow the M4.1 deliverables in
[ROADMAP.md](ROADMAP.md) after the completed v0.4 acceptance.

One earlier pure-analog Podman LPF diagnostic produced an unexplained OpenVAF
binary difference. Later clean repeated compiles and physical runs passed;
the original anomalous binary was not retained. The cause is unresolved, so
investigate if it recurs rather than treating it as an established compiler
failure or a resolved issue.

## 2026-09-30 CDR source execution checkpoint

Work continues on `feature/m4-cdr-execution` in `.worktrees/m4-cdr-execution`.
Schema 1.11 source compilation and the approved ADR-019 complementary-edge
exception are implemented. Explicit five-link wiring, topology proofs,
source-before-clock tie handling, and strict observation publication have
construct/synthetic tests. ADR-020 is implemented: the backend emits one
zero-origin analog integral and algebraic modulo per circular integral, with
generated-state provenance. Exact floating representations of rational forced
endpoints retain the requested rational time, including coincident crossings;
adjacent representable times remain subject to strict overshoot validation.

Clean revision `b130ccc28fab7129f8a17abfd9c6c6c52678d8f4` passes the mandatory
generated-model and repeated full-source physical gates in
`localhost/amsforge-cdr:integral-b130ccc`. Both 4.096 us runs publish 4097 Vctrl
samples and 4096 rising-clock decisions with byte-identical observation files.
See [the measured execution record](acceptance/cdr-source-execution.md) for
image/library identities, commands, resources, and retained raw evidence.
The raw native `idtmod` characterization still fails independently. Frozen
inputs, reference data, and numerical budgets are unchanged. Qualification is
limited to the tested finite horizon. Public `verify`/`report` are now implemented;
the first measured six-family correlation fails frequency, control voltage, and
activity. See [the correlation record](acceptance/cdr-correlation.md). Diagnose
native discontinuity integration before proposing solver/backend changes;
clean Docker/Podman system acceptance remains pending.

## Explicit CDR solver precision follow-up

The solver precision work adds a strict project `--solver-profile` input,
current native option audit, saved original profile/runtime deck/listing,
and verification schema 1.1 with legacy report support. The default execution
behavior and frozen inputs/budgets remain unchanged. Nominal and refined
profiles are under `benchmarks/cdr/execution/`; use the flag only with a mixed
project, bridges, and testbench.

Short compiled RC qualification passes, but the first complete nominal
physical attempt still fails Vctrl while the other five families pass. The
second nominal and third refined full runs were not reached. Read
[the numerical failure record](acceptance/cdr-solver-precision.md) before
continuing. The saved first post-D2A sample matches trapezoidal integration
with the pre-update derivative, motivating a focused native discontinuity
notification design. Do not change reference data, tolerances, maximum step,
or synchronization to conceal the failure. The precision infrastructure and
failure record are merged into main; physical qualification remains incomplete.
The approved follow-up now implements the circuit-scoped native discontinuity
notification, final-value D2A batching and strict saved provenance under
ADR-022. Local paired RC/phase gates pass, including the former A2D
half-response case. Native state, retry, lifecycle and compatibility evidence
are retained. Complete physical qualification remains a separate gate; consult
[the current discontinuity record](acceptance/cdr-external-discontinuity.md)
for measured status before deciding the next numerical follow-up. Preserve
the frozen inputs and budgets throughout. The new CP-PLL nominal compatibility
attempts reached approximately 33-35 us of 40 us but hit the unchanged 1800 s
wall limit, so the candidate's full CDR gate was not started. A diagnostic
500 ns prefix is byte-identical between old and corrected runtimes and does
not establish the timeout cause. Isolate that long-run resource failure before
resuming full CDR qualification; the complete Vctrl issue remains unresolved.

## 2026-10-02 CP-PLL throughput checkpoint

The user requested local main integration and deferred further investigation
to another session. The tracked native discontinuity and sample-processing
changes are distinct from the disposable throughput probes. Read
[the current throughput record](acceptance/cp-pll-throughput.md#calling-thread-process-ownership-probe-on-2026-10-02)
before resuming; no diagnostic candidate has passed both readiness gates or
been promoted to production.

The latest calling-thread probe completed 16 children with byte-identical five
trace streams and matching numerical counts against retained evidence. Its
500 ns medians were 15.205796 s at 10 ps and 23.658601 s at 2 ps. The unchanged
22.5 s threshold therefore still fails at 2 ps. Candidate process CPU/CLI wall
ratios were approximately 6.44-7.04 despite OMP_NUM_THREADS=1. Actual native or
library thread attribution remains unobserved; do not assume the wall savings
come solely from removing Python resume threads or reduced total CPU work.

The next session should characterize that CPU/thread behavior before proposing
another native control ABI or production ownership design. Preserve frozen
inputs, references, tolerances, 40 us/1800 s physical gates and resource budgets.
Production foreground timeout, descendant termination, publication and full
CP-PLL/CDR qualification remain outstanding.

Raw probes, immutable source snapshots, exact commands, audits and regression
logs remain in the retained `.worktrees/cdr-external-discontinuity/.superpowers/`
tree. Do not remove this worktree merely because its tracked commits are merged.
The latest diagnostic lives under `sdd/2026-10-02-cp-pll-process-owner/` there.
The pre-integration host regression passed 1652 tests with 57 optional skips;
this is not a new physical qualification result.

## 2026-10-03 CP-PLL thread attribution on the new host

The new machine has four physical cores. Its ignored predecessor probe worktree,
raw evidence and fixed image are absent. A clean image rebuilt from main
revision `e56a167a3a19a1758962fa3db50f0ce4583b3f7c` supported a fresh
100 ns, two-step, two-dispatch diagnostic. The pinned base image's ngspice
`spinit` sets `num_threads=8`; circuit setup calls `omp_set_num_threads` on the
calling thread. Direct resumes activated an eight-thread OpenMP configuration
despite `OMP_NUM_THREADS=1`, whereas threaded resumes largely left those
workers idle. An isolated `set num_threads=1` before circuit setup removed the
extra active threads and CPU load in the direct arm. All five trace streams
matched across the four pairs. See the [thread attribution record](acceptance/cp-pll-throughput.md#openmp-thread-attribution-on-a-four-core-host-2026-10-03)
for measurements, identities and limitations. The new raw evidence is retained
in the ignored `.superpowers/sdd/2026-10-03-cp-pll-thread-attribution/` tree.

This is short-horizon diagnosis, not throughput readiness or physical
qualification. The earlier 22.5 s / 500 ns gate cannot be compared directly
with this four-core host. Before a production change, define and review the
backend thread-count policy, its observable provenance and tests. Preserve
frozen inputs and numerical budgets, and still complete foreground process
safety and the required CP-PLL/CDR physical gates.

The [approved production design](superpowers/specs/2026-10-03-cp-pll-production-process-ownership-design.md)
defines the mixed-project worker, native thread policy, timeout ownership,
publication and qualification sequence. The
[implementation plan](superpowers/plans/2026-10-03-cp-pll-production-process-ownership.md)
was approved and implemented in the isolated `feature/cp-pll-supervised` branch.
The measured code revision is `7504f1ad02b1fb1c7fe759f550cf7ec0fd54736e`;
The branch was integrated into local main by fast-forward to `47753bc`.


## Supervised mixed-project execution checkpoint (2026-10-03)

Mixed-project `simulate` now captures immutable inputs and runs DES/ngspice in
one supervised Linux worker. Native `set num_threads=1` is verified before
OSDI/circuit loading. The parent owns the whole-job deadline, process-group
termination, resource evidence, strict required/conditional artifact checks and
atomic no-replace publication. Input paths, source semantics and exact arrivals
are preserved. Other execution modes retain their current route.

The final clean code candidate passed the full frozen Docker/Podman CP-PLL gate:
7 tests in 5612.32 s, covering two nominal and one refined 40 us run per launcher.
CLI walls were 596.30-609.10 s nominal and 1227.08-1259.99 s refined, all within
1800 s. Nominal concurrent combined peaks were 132,980,736-136,744,960 bytes,
well below 512 MiB. Repeat hashes, lock, reference correlation, refinement and
cross-launcher canonical agreement passed. The first memory failure and its
bounded hashing repair are retained, not overwritten by the successful rerun.
See the [complete measured record](acceptance/cp-pll-throughput.md#supervised-mixed-project-qualification-on-the-four-core-host-2026-10-03).

The code regression passed 1752 tests with 17 optional host skips in 1882.43 s.
The already executed CP-PLL and CDR physical files were excluded from that
regression command; required remaining native/container gates ran. Focused
post-review regression passed 260 tests. Documentation-only follow-up commits
preserve the qualified code snapshot; physical identities refer to `7504f1a`.

Both full first nominal CDR source executions completed, but control/Vctrl
correlation failed while the other five families passed. There were 3377 failed
voltage samples out of 4097, first at 228 ns, with maximum difference
0.041397241417 V. Both launchers saved byte-identical CDR observation hashes.
All eight semantic/observation streams also match a full-horizon retained
baseline with direct resumes and an explicit one-thread setting. Second nominal
and refined CDR runs were not reached. Read the
[CDR follow-up record](acceptance/cdr-external-discontinuity.md#supervised-full-horizon-cdr-follow-up-2026-10-03)
before starting the next numerical diagnosis; complete CDR/v0.4 acceptance is
still unproven. Keep the frozen inputs, references, solver profiles and budgets.

Preserve `.worktrees/cp-pll-supervised` and its ignored
`.superpowers/sdd/2026-10-03-cp-pll-production-process-ownership/` evidence tree.
It contains successful qualification, earlier failed/interrupted stages,
immutable bundles, exact commands, native/image identities and resource records.
Local main integration was authorized and completed. The feature worktree and
branch remain available to preserve the evidence; archival/cleanup remains an
explicit decision. No remote push was requested.

## Remaining Vctrl root-cause diagnosis (2026-10-03)

Saved full-horizon observations identify sample-based A2D clock detection as
the cause of the first wrong-direction pump pulse. Independent RC replay of
the DUT's own pump history agrees with all 4097 Vctrl samples within 34 pV;
the approximately 41.4 mV reference discrepancy is explained by different
pump histories. Independent detector replay matches all 4120 pump transitions.
At the 227 ns data boundary, the falling clock is detected late, changing the
boundary sample and the next pulse from reference DN to DUT UP. Moving only
that observed edge 206 fs earlier in a diagnostic replay restores DN.

The existing sample-time contract is implemented consistently but is too coarse
to preserve this near-boundary physical ordering. The earlier discontinuity
integration correction remains effective; complete CDR acceptance is still
unproven. Read the [cause and reproduction record](acceptance/cdr-vctrl-crossing-diagnosis.md)
before a reviewed backend crossing-resolution design. Preserve frozen inputs,
budgets and native state; changing event timestamps after advancing native
state would not repair feedback chronology. No new native runs or production
behavior changes are claimed by this diagnosis.


## Vctrl Repair and Independent Reference Defect (2026-10-03)

Active repair branch: `feature/cdr-clock-crossing` in
`.worktrees/cdr-vctrl-diagnosis`. Native pre-accept 0.1 fs crossing refinement
corrects the 227 ns wrong-direction pulse. Both clean installed candidates at
`99d7850` completed nominal-1 but failed old frozen control, first at 373 ns;
other five families passed. Preserve these failed runs and their identities.

Independent continuous RC/phase replay finds the frozen reference discards
phase remainder at every clock crossing. Delay accumulates to 229 fs by 372 ns
and 2.545 ps at the horizon, changing the detector decision. A constant-frequency
zero-feedback case independently fails phase conservation. An ignored reference
copy that preserves phase passes its RED/GREEN test and the unchanged 10/5/2.5 ps
independent convergence gate. The user explicitly authorized correction and independent regeneration on
2026-10-03, with preservation of the old bundle and unchanged source/policy.

Fine native trips also exposed unwrapped integral precision loss after 2646 ns.
Exact constant-frequency conditioning (ADR-024) addresses this without changing
the source or tolerances. A diagnostic full 4096 UI overlay passes all six
families against the independently corrected reference candidate, with maximum
Vctrl difference 2.641e-10 V. This is diagnostic evidence, not complete installed
production qualification. Hardened conditioning passes 216 focused tests and
16 physical gates (three optional legacy controls skipped); new v2 evidence is
bound to captured source lowering and v1 saved runs remain readable.

The explicit reference-repair approval has been carried out. The original bundle
is preserved, the repaired reference was independently regenerated, and all six
installed CDR runs plus all six CP-PLL closed-loop runs passed across Docker and
Podman. The recorded results, identities, and numerical limits are in
[the CDR acceptance record](acceptance/cdr-clock-crossing.md). The broad
regression passed with 1824 tests and 24 optional skips; an independent
whole-branch review was the remaining technical gate at this checkpoint; it
subsequently completed before local integration. This
profile result does not claim general noise equivalence or complete v0.4/MVP
acceptance. Read
[the repair record](acceptance/cdr-clock-crossing.md) and retain all ignored
`.superpowers/sdd/2026-10-03-cdr-clock-crossing/` evidence.

## 2026-10-04 CDR Vctrl correlation repair

The active worktree is `.worktrees/cdr-vctrl-diagnosis` on branch
`feature/cdr-clock-crossing`. The Vctrl correlation repair corrected native
clock-trip localization and exact constant-frequency phase conditioning. An
independent investigation also found accumulated phase clamping in the frozen
reference; the user approved its correction, and the original reference bundle
is preserved at `benchmarks/cdr/reference/history/phase-clamping-v1.tar.gz`.
Sources, stimulus, solver profiles, budgets and comparison limits remain
unchanged. Read [the detailed CDR qualification record](acceptance/cdr-clock-crossing.md)
for the diagnosis, decisions, archived reference hash and test history.

Final review found one additional zero-hysteresis edge case: a falling monitor
starting exactly at its voltage threshold was rejected during registration.
Commit `a0091cc` now accepts that baseline and requires a strict below-threshold
destination. The compiled crossing test covers equality, fall/rise/fall
rearming; focused adapter/crossing tests passed 86 tests, and Docker and Podman
compiled physical probes each passed 6 tests with 2 optional legacy skips.
Complete installed CDR requalification on that revision passed all six metric
families for nominal repeats and the refined run on both launchers. The final
clean-checkout broad regression passed `1825` tests with `25` optional skips;
the separate CDR/CP-PLL full physical gates also passed. Scoped independent
review of the final boundary fix found no outstanding issues. Raw physical
evidence is retained under the worktree's ignored
`.superpowers/sdd/2026-10-03-cdr-clock-crossing/` directory.

## Rust mixed execution checkpoint (2026-10-20)

ADR-034 adds explicit project mixed Rust/ngspice execution. The physical
qualification product revision is `57087fdf907e6a61fd227893c2ba39581a4f65c3`; later documentation commits are
separate. See the [retained acceptance record](acceptance/rust-mixed-cosimulation-20261019.md)
for image/package identities, repeated physical cases, regression results and
limitations. Mixed defaults remain Python and event-only defaults remain Rust.
Both matching packages must be rebuilt for live protocol 4. Saved protocol 2/3/4
inspection remains extension-free.

The [mixed performance pilot and fix](performance/rust-mixed-pilot-20261020.md)
measures standard-workload Rust/Python wall ratios of 2.530 in Docker and 2.492
in Podman, with identical ordinary artifacts. An incremental physical-frame byte
bound fixes the observed dense Rust deadline miss: one candidate run completed in
43.168 seconds against the prior 85.525-second timeout, with matching Python
outputs. A follow-up found frame parsing dominant and removed per-commit JSON
round trips while retaining strict numeric checks. Three ordinary trials per Rust
arm reduced the median from 41.969 to 37.111 seconds (11.6%); one Python reference
took 23.728 seconds, and all output hashes matched. The omitted external baseline/
held-sample size-accounting path was also fixed with byte-limit regression tests.
The subsequent [frame-local time follow-up](performance/rust-mixed-time-cache-20261020.md)
uses committed checkpoint `cace94d` as the baseline. It reduces the dense Docker
Rust median from 38.313 to 32.549 seconds (15.0%). Python and optimized Rust each
have three ordinary repeats for dense and 16-probe conditions on both Docker and
Podman; all 27 ordinary trials pass semantic checks and match canonical outputs.
Rust remains slower in both conditions, so mixed defaults remain Python. Combined
density/probe stress, longer horizons, memory and CDR performance remain separate
work.

The [frame JSON decoder follow-up](performance/rust-mixed-json-decode-20261020.md)
profiles the remaining parser work against `ca06ef3` and reuses one strict JSON
decoder per frame. Dense Docker Rust improves from 32.500 to 31.245 seconds
(3.86%); Python takes 24.781 seconds. Duplicate-key/nonfinite rejection, byte
encoding handling and all consuming checks remain unchanged. The diagnostic
reduces decoder constructions from 39,772 to 449 while preserving all JSON reads
and object-hook calls. All 27 ordinary trials across both launchers pass semantic
checks and match canonical outputs. Review found no implementation defect; native-backed
focused regression passed 126 cases. The fast CI scope had 1,758 passes and 11
checkout/Git environment failures; those exact 11 nodes passed on the host.
This is split-environment coverage, not a clean unrestricted suite claim.

The [commit/native framing investigation](performance/rust-mixed-commit-profile-20261020.md)
found that standard-workload `bytes_bound` serialized a header 53,356 times for
449 frames. The [incremental header-bound follow-up](performance/rust-mixed-header-bound-20261020.md)
keeps the same conservative bound and removes per-check allocation. Six new native
edge cases and all 53 native tests pass. Dense Docker Rust improves 5.06% across
three ordinary repeats; all 27 Docker/Podman dense and 16-probe runs pass semantic
checks and match seven outputs. Rust remains slower than Python, so mixed default
stays Python. The broader CI command had 11 environment-dependent failures; those
exact nodes pass on the host, and this is not claimed as an unrestricted analog/CDR
requalification. Keep mixed
Python as the default; combined density/probe stress, longer horizons and memory
remain unmeasured. The
pre-existing native CDR VCO transition failure in the
development builder is separately reproduced on the branch base and remains an
environment/analog capability investigation; no tolerances or golden data changed.
