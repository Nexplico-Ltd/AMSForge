# Native Rust/ngspice handoff: 2026-10-22

The owner requested stopping, merging the reviewed checkpoint into main, pushing,
and resuming remaining work on another PC. Read this document first on restart.
This is a saved checkpoint, not completed migration or performance adoption.

## Subsequent comparison checkpoint

The separately implemented comparison infrastructure and its mandatory development
smoke now pass all 160 combinations on Docker and all 160 on Podman after a
pinned OpenVAF optimizer correction. See the [correction and complete evidence
record](2026-10-23-cp-pll-repeatability.md). This closes comparison-plan Task 9;
it does not alter the historical records below or complete native-worker Task 14,
official performance qualification or adoption by inference.

## Repository state

Main includes `1138041` (identity-bound RC worker and CLI comparisons) and
`15ce201` (invalid-protocol quarantine and full native CP-PLL correctness helper),
plus this handoff. No mixed/analog default changed: Python remains the default;
explicit `--cosim-backend rust-native` remains available at its qualified scope.
Architecture completion, full correctness qualification and performance acceptance
all remain false. The approved plan and design remain authoritative:

- [Implementation plan](../superpowers/plans/2026-10-21-native-rust-ngspice-worker.md), Tasks 14-16.
- [Approved design](../superpowers/specs/2026-10-21-native-rust-ngspice-worker-design.md).
- [Acceptance record](../acceptance/native-rust-ngspice-worker.md).
- [Machine-readable stopped checkpoint](../acceptance/evidence/native-cosim-20261022-stop.json).

Unintegrated code is separately pushed to `native-cosim-matrix-20261022` at
`7ab3f70`. It is deliberately not merged into main. Its
`NATIVE_COSIM_MATRIX_WIP.md` identifies unfinished behavior:

- `native_cosim_controls.py`: exact tracked Git package snapshots, including data
  files; original shipping-Python raw-worker/CLI commands and paired schedule.
- `native_cosim_matrix.py`: all 16 fixed workloads, shared prepared/raw bundles,
  and independent scientific oracle adapters. No simulator is run by preparation.
- `native_cosim_full_trial.py`: draft prepared-worker and separate full-CLI trial
  adapter. Its tests replace process/oracle operations; physical integration and
  complete freeze/audit/control wiring are unfinished.

Known draft defects to address before integration: compare case deadlines against
the decoded bundle; retain a failure record for nonfinite metrics; retain RSS on
unsuccessful attempts when observed; add a real oracle-exception test; review
verification-view immutability on exception paths. Do not start official timing
from this draft.

## Physical evidence and stop status

Existing full 4096 UI CDR installed-worker and public CLI results on Docker and
Podman remain recorded in the acceptance document.

The native public CLI source-cross matrix now passes all six existing cases
(cross-only, half-step, feedback, each with/without passive counter recording)
on each launcher. Both saved 659-file indices were rehashed before this handoff.
Cross-launcher state and assignments match, with identical recorded roots for
these cases. This extends CLI correctness only: the expanded Python-free
installed-worker source-cross matrix and complete child-exec history remain open.

Full 40 us CP-PLL Docker correctness execution stopped as follows:

| Attempt | Recorded outcome | Worker execution wall | Sampled worker-tree peak RSS |
| --- | --- | --- | --- |
| 10 ps worker nominal 1 | Independently accepted | 359.301880874 s | 66,060,288 bytes |
| 10 ps worker nominal 2 | Independently accepted | 368.677353295 s | 64,684,032 bytes |
| 10 ps CLI nominal 1 | Cancelled by owner stop | Not a successful timing sample | Not qualification evidence |

The CLI raw measurement has `cancelled=true`, `cleanup_verified=true`, exit 1,
and `timed_out=false`. The helper reports `failed: process exit failure`; retain
that raw status and its cancellation evidence. This is not evidence of an
unexplained runtime regression. The Docker container was stopped and its running
absence verified. No queued Podman qualification, ordinary timing or agent work
remains active. Neither nominal-repeat equivalence nor refinement has yet been
qualified for CP-PLL. The 2 ps profiles and all Podman CP-PLL profiles are pending.

These CP-PLL workers ran directly inside the installed-parent toolchain image;
this does not establish CP-PLL execution in the Python-free installed image.
Their wall/RSS values are correctness diagnostics, not formal speed comparisons.
Container-wide cgroup peaks include other work and are explicitly excluded from
the owned worker-tree RSS cap. Nominal 512 MiB and original 1800 s caps, the
full 40 us horizon, policies, references and tolerances remain unchanged.

The initial Docker RC comparison is entirely quarantined: 252 scheduled,
174 observed, 78 missing. Concurrent unit tests violated the approved isolation
rule. `qualification_state=invalid-protocol`; both performance acceptance flags
are false and ratios are suppressed. Preserve every failed/cancelled attempt.
Do not resume, retry, replace, or adopt these observations. The queued Podman
experiment was stopped before launch. A later official experiment needs a new
freeze after all implementation, tests, builds and physical gates are finished.

## Another-PC prerequisites and local artifacts

Git transfers code and this small evidence summary, not external benchmark models,
container images, wheels or complete raw scientific evidence. The source PC keeps
the worktrees because they contain unique ignored artifacts. Do not remove them.
The two original artifact trees are approximately 28 GiB combined:

```text
<amsforge-checkout>/.worktrees/native-cosim-finish/artifacts/native-cosim-20261022/
<amsforge-checkout>/.worktrees/native-cosim-finish/artifacts/native-cosim-task15-runner/
```

Copy these trees separately if independent re-audit of prior physical evidence is
needed. Use a byte-preserving copy such as rsync, keeping relative paths. Saved
run identities contain canonical container paths; remount copied inputs at their
recorded paths rather than rewriting sealed evidence. Rebuild/qualify images on
the new machine or transfer the exact images separately; image tags alone are
not identity evidence. New binaries/images need their actual hashes recorded.

A small local continuation kit is ready for manual transfer:

```text
<amsforge-checkout>/.worktrees/native-cosim-finish/artifacts/native-cosim-handoff-20261022.tar.gz
SHA-256: 7d37818d889291d6f056e8b9281fa311cdf279bdc2327281d257edb9d3aebc2d
```

It contains the 14 exact external CP-PLL files, per-file recovery provenance,
qualification drivers, image recipe and small stopped-run records. It does not
contain the full evidence trees, wheel files, native builds or container images.
Its internal `manifest.json` hashes the 39 payload files. Keep this kit and the
external models out of Git and release artifacts under ADR-027.

The owner supplied `<cp-pll-checkout>`; its README and six original
models match the seven upstream hashes. The other seven historical adapted files
were copied exactly from `9cb621e^` and match the unchanged external inventory.
No source adaptation was synthesized. A plain upstream clone alone is insufficient
because it does not contain the recorded adapted layout. After transferring and
extracting the kit, configure an explicit absolute path:

```bash
export AMSFORGE_CP_PLL_SOURCE_DIR=/absolute/path/native-cosim-handoff-20261022/cp-pll-inputs
PYTHONPATH=src:. python3 -c 'from tests.cp_pll_workspace import configured_source_directory; print(configured_source_directory())'
```

For CP-PLL physical container runs, copy the authored `benchmarks/cp_pll` fixture
and overlay all 14 exact external files into an ignored union workspace. Mount
the whole union read-only at `/workspace/benchmarks/cp_pll`; it must include the
root `lpf_inout.vams`, not only the adapted/upstream directories. The retained
`qualify-cp.py` records canonical `/artifacts/runtime.bridges.json` and
`runtime.cir` paths; supply a new output directory for a new attempt.

## Restart sequence

1. Fetch main and read this handoff, root `AGENTS.md`, the approved design and
   Task 14-16 requirements. Keep unrelated local files intact.
2. Create a fresh worktree from main. Review the saved draft, then cherry-pick
   it into that worktree to continue, rather than directly onto main:

   ```bash
   git fetch origin
   git worktree add -b native-cosim-next .worktrees/native-cosim-next origin/main
   git -C .worktrees/native-cosim-next cherry-pick 7ab3f70
   ```

3. Set up the Python development environment and pinned toolchain using
   [Installation](../INSTALLATION.md). The hybrid comparison also requires the
   matching optional Rust extension. `docker/build-native-cosim-worker.sh` and
   the installed acceptance tests document the Python-free image prerequisites.
4. Validate the explicit CP inputs, rerun focused tests below, then review/fix
   the draft issues and integrate full freeze/runner/audit plus shipping-Python
   before/after regression controls. Preserve historical `trial.py` semantics.
5. Complete CP-PLL CLI/repeat/refinement and both-launcher installed qualification,
   expanded installed source-cross replay/recording and child-execution evidence.
   Keep previous cancellation and failure evidence; create new correctness
   attempt directories instead of overwriting them.
6. Only after code, reviews, tests, builds and physical gates finish, create the
   full immutable performance freeze. Retain P/H/N and shipping-Python controls,
   separate worker/CLI boundaries, all 16 fixed workloads, one excluded warmup
   plus five ordinary observations, fixed caps and balanced order. Run Docker
   and Podman sequentially without concurrent tests/builds/profilers.
7. Independently audit every successful trial and all failures/completion counts.
   Publish separate architecture, correctness and performance verdicts. Any
   default change or hybrid retirement needs its separately accepted decision.

## Verification at the stopping checkpoint

Fresh verification before saving the checkpoint:

```bash
PYTHONPATH=src:. python3 -m pytest -q -p no:cacheprovider \
  tests/backend/test_native_cp_pll_acceptance.py \
  tests/performance/test_native_cosim_comparison.py \
  tests/docs tests/release/test_release_docs.py
```

With the explicit CP source directory configured: 133 passed, 1 skipped (live RC
requires the pinned native/Python/hybrid runtime). Draft controls/matrix/trial
tests on the separate branch: 52 passed, including explicit CP input preparation;
the draft trial tests are contract tests, not physical execution proof.

Earlier broader runs remain limited: host performance tests had eight failures
from the absent optional Rust extension; the minimal pinned image had 13 failures
and six errors from missing Git in repository-identity/license tests. Focused
complementary host/container checks passed, but these do not constitute an
unqualified full-suite green result. No new complete performance qualification or
full installed CP-PLL acceptance is claimed.

## Fresh comparison infrastructure continuation

The owner approved a fresh comparison implementation rather than integrating
`7ab3f70`. The design and implementation plan are
`docs/superpowers/specs/2026-10-22-native-cosim-comparison-design.md` and
`docs/superpowers/plans/2026-10-22-native-cosim-comparison.md`. Native in-session
execution was selected. The implementation branch is `native-comparison-v2` in
`.worktrees/native-comparison-v2`; it is not merged into main by this work.

The new `scripts.performance.native_comparison` package has separate version-2
capture, freeze, commands, single-trial, sequential runner and independent audit
paths. Historical RC modules and invalid-protocol evidence remain unchanged.
See `docs/PERFORMANCE.md` for inputs, prerequisites and commands. No official
freeze or ordinary performance experiment is authorized by this checkpoint.

On this PC, the historical read-only workspace
`<amsforge-checkout>/.worktrees/cp-pll-closed-loop/benchmarks/cp_pll`
matches all 14 hashes in the external inventory. Explicitly configuring that
path supplies exact inputs without editing it or acquiring models. This path
is machine-local and must not become a default or a portable evidence identity.
The earlier source-PC artifact paths and stopped trials remain historical.

Physical v2 smoke still needs explicit immutable Docker/Podman images and full
development freezes with matching native/extension/tools/package identities.
The required smoke command fails clearly when that configuration is absent;
a mock route test is not physical execution evidence. Keep all migration and
performance verdicts provisional until the remaining gates actually pass.

### Verification after the independent comparison review

Code checkpoint: `05b1973` on `native-comparison-v2`. The independent reviewer
identified seven Important findings, with no Critical or Minor findings. All
seven were reproduced before fixes and corrected in one test-driven pass:
selected CLI engine, fixed recording obligations, decoded qualification receipts,
observed tool identities, cleanup failure measurements, shipping Git-tree joins,
and malformed/substituted CPU evidence. Shared monitor exceptions retain their
existing type/message and unsafe outcome while attaching available measurements.

| Verification | Actual outcome |
| --- | --- |
| New harness plus shared runner/resources/timing, supervisor and docs/release docs, exact external inputs enabled | 154 passed in 83.83 s |
| All host tests, excluding `tests/container` and `tests/integration/test_container*.py`, exact external inputs enabled | 3,167 passed, 450 skipped, 10 failed in 851.54 s |
| Same ten failing cases on unchanged main | All reproduced; nine lack the optional Rust extension, one retains the parent design object |
| Required v2 Docker/Podman smoke | Two explicit prerequisite failures: no configured pinned images/development freezes |
| Earlier full suite before review fixes | Interrupted after 907.51 s: 1,351 passed, 147 skipped, 6 failed; one missing new-test header was fixed, five container/network failures remain outside this host result |

The ten host failures are the four parameterizations of
`test_compat_workloads_are_frozen_and_semantically_checked`, `test_event_oracle`,
the three parameterizations of
`test_event_oracle_rejects_state_time_and_order_corruption`,
`test_mixed_project_routes_captured_bytes_through_supervisor`, and
`test_non_cdr_artifacts_unchanged`. Do not call the full regression suite green.
No tolerance, golden, default backend or production runtime semantics changed.

The owner confirmed that no v2 physical smoke configuration exists on this PC.
Cached older Rust images and Rust 1.75 were found, but the historical pinned
`1ba9114922e4` runtime image and current native worker image were unavailable.
Locked offline native Cargo metadata failed to resolve `sha2`; different package
versions were not substituted. Preparing a matching native/extension/tool image
and canonical development freeze is required before the real 160-combination
smoke on each launcher. This is not Task 14 completion or official timing.

Full local logs, the review package and execution rulings remain under
`.superpowers/sdd/2026-10-22-native-cosim-comparison/` in this worktree. Retain them
while the physical gate remains open. `final-focused-suite.log`,
`final-host-suite.log`, `main-baseline-failures.log`,
`main-verification-baseline.log`, `task-9-required.log`, `full-suite.log`, and
`offline-native-metadata.err` distinguish successes, baseline failures,
interruption and missing prerequisites.

Implementation rulings: physical evidence is never replaced by synthetic tests;
the initially absent CP kit was superseded by the hash-verified historical
workspace; code review preceded the unavailable physical gate; shared cleanup
measurement attachment avoids duplicating monitoring; versioned qualification
receipts require adapters for existing evidence producers; shipping re-audits
require the recorded Git object database at its canonical path. Review does not
establish physical correctness, full-suite success, host exclusivity or Task 14
completion. The branch and its unique evidence worktree remain preserved.

### Environment preparation and numerical blocker, 2026-10-23

The owner subsequently authorized preparing the missing environment. Pinned
native/extension builds, a shared immutable Docker/Podman image, exact captured
inputs and a development freeze are now available. Missing configuration is no
longer the current blocker. The physical attempt exposed an intermittent CP-PLL
numerical divergence, including a failing full hybrid run and a divergent short
native repeat. Full smoke and official qualification remain open.

See [the detailed repeatability handoff](2026-10-23-cp-pll-repeatability.md) for
exact images, artifact paths, successful coverage, failed/cancelled attempts,
short diagnostics and the separately scoped correction. No runtime semantics,
goldens, tolerances or production budgets were changed. The comparison fixes
cover strict canonical scientific JSON and exact Podman digest normalization.
The focused comparison/monitor regression after these fixes passed 122 tests in
78.90 seconds; its log is
`artifacts/native-comparison-v2-physical/canonical-json-green.log`.
