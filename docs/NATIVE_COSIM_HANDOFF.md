# Native Rust/ngspice Continuation Checkpoint

Current adoption: ADR-036 makes Rust native the project-mixed default after the
completed Docker/Podman development comparison (1,920 valid trials, zero audit
issues). Python and hybrid execution are frozen reference backends. See the
[archive policy](REFERENCE_BACKEND_ARCHIVE.md) and
[migration design](superpowers/specs/2026-10-26-rust-default-migration-design.md).
Earlier checkpoints below describe their original defaults and verdicts.

Latest stop-and-transfer instructions: [2026-10-22 native co-simulation handoff](handoffs/2026-10-22-native-cosim.md). Read this before the historical checkpoints below.

Latest comparison execution: [2026-10-23 CP-PLL correction and completed comparison gate](handoffs/2026-10-23-cp-pll-repeatability.md).
The pinned OpenVAF call-equality defect is corrected. The mandatory development
comparison gate passes all 160 combinations on each launcher, including full
CDR and CP-PLL at both boundaries. Comparison Task 9 is complete; Task 14
installed qualification has since passed on fresh Python-free Docker and Podman
images: full nominal CDR, the six-case source-cross worker matrix with recording,
worker-tree execve audits, and the frozen CP-PLL worker gate. Official
performance acceptance remains separate.

Date: 2026-10-22

## Scope and status

The approved implementation plan is
`docs/superpowers/plans/2026-10-21-native-rust-ngspice-worker.md`.
The integrated worker checkpoint is main `cdbfb01`; work continues in branch `native-cosim-finish-20261022`, under
`.worktrees/native-cosim-finish`. This is an internal implementation checkpoint,
not completed migration, installed qualification, or performance acceptance.

The native worker now connects prepared owned bytes, OpenVAF compilation, the
shared event core, direct ngspice adapter, coordinator, scientific output,
recording, runtime evidence, full result scans and terminal publication. Normal
mixed and 16-probe results match Python scientific artifacts byte for byte,
including the complete gzip stream. Source-cross output passes independent saved
replay after the original sources/project/config/deck have been removed, without
loading the Python Rust extension. Explicit solver settings are bound to actual
native readback and captured runtime deck bytes.

The CDR renderer uses initial values from the shared native core and streams
source-mapped observations with bounded staging. It matches the complete dynamic
Python oracle and rejects missing endpoints, duplicate clocks, NaN, altered
origins and correlated null source paths. The worker validates the exact 4096 UI
grid before loading tools and connects grid observations and final rendering.
The later checkpoint below records full physical CDR execution; CP-PLL remains
unqualified.

Five missing prepared fixture files were restored from their original bytes,
verified against the unchanged descriptor sizes and SHA-256 hashes. Narrow ignore
exceptions now preserve them in clean checkouts; worker target outputs are ignored.
No golden data, numeric tolerance, default backend, or published reference changed.

## Failure and identity guarantees exercised

- Missing compiler, compiler failure and supervisor loss do not publish success.
- Compiler and version children are monitored, killed and reaped on failure.
- Version responses are limited to 16 KiB and must contain recognized tool lines.
- Static manifest seeds reject runtime-evidence injection before native loading.
- Every result file is checked against its sealed digest/inventory; directories
  are synchronized from children to parents before terminal publication.
- Terminal publication uses atomic no-replace rename. Existing records and lossy
  Unicode aliases remain intact; errors after rename remove only the owned record.
- Deadlines and supervisor state are checked through final publication.
- Native build evidence records compiler, source, locks, dependency inventory,
  actual linked zlib and verified ngspice identities.

Task 13 has a tested internal executable discovery/snapshot/command helper in
`runtime/rust_core/native_worker.py`. It validates the actual executable and
pinned build identity without loading PyO3, and never falls back on a missing
explicit executable. The independent parent validator accepts explicit captured
native expectations and rejects rehashed executable/core/bundle/build substitutions.
Legacy callers retain their existing validation path. Saved schema-2 readers and
source-cross replay remain extension-free; legacy schema-1 protocols 2/3/4 keep
their existing contract.

The public project-mixed CLI now accepts explicit `--cosim-backend
python|rust-hybrid|rust-native`. Omitted selection retains the existing route;
conflicting `--event-engine` selections and event-only/single-source use fail
clearly. Explicit Python and hybrid workers consume the prepared bundle and
record a bundle/build identity; native selection snapshots the installed worker,
supervises it with the existing whole-job deadline, rechecks its identity before
publication and validates its native evidence without importing the optional
extension. Real pinned-container CLI tests passed for Python and native workers;
the hybrid physical CLI case also passed after building the existing optional
extension with the pinned compiler and supplying matching temporary distribution
metadata. This debug test setup is not installed qualification. Native
instrumented/profiled measurement requests now record the supervised
process-group run; Rust execution remains outside Python profile frames.

Task 13's public routing and parent-validation scope is implemented. Shared
supervision tests cover worker deadlines, parent cancellation, descendant
termination/reaping, and resource accounting; publication tests reject expired,
failed, or descendant-contaminated outcomes before public rename. Native identity
revalidation is skipped when the supervised outcome is unsafe. Native measurement
requests were exercised in instrumented and profiled modes. The pinned Rust worker
suite passed 72 tests with 12 explicitly ignored external-oracle cases using a
clean Cargo target directory. Reusing the shared target produced stale dependency
artifacts with incompatible `serde_json::Value` identities; the locked dependency
graph had no duplicate serde versions, and a clean offline rebuild passed without
source changes.

## Verification evidence

Ignored build and test evidence resides under
`.superpowers/sdd/2026-10-21-native-rust-ngspice-worker/` and
`artifacts/native-cosim-20261022/` in the worktree. Use actual final log results,
not earlier RED logs or an unobserved background session.

- `native-final-docker.log`: all 72 ordinary Rust worker tests and 137 required
  Python integration/regression cases passed after the Task 12/13 review fixes.
  Rust ignored tests have explicit mandatory Python launchers.
- `task-13-parent-green.log`: two actual native/Python artifact and independent
  parent-validation cases passed, including rehashed identity substitutions.
- `native-final-host.log`: 130 parent/protocol/supervisor/identity/docs/release
  checks passed after the internal Task 13 review fixes.
- `task-13-discovery-green.log`: 36 discovery/identity/backend-selection cases passed.
- `resume-podman-worker-corrected.log`: the earlier 21 new worker/CDR/identity cases
  passed. The later `resume-podman-review-final.log` passed all 35 expanded
  worker/CDR/identity/discovery cases after the Task 12 review fixes. The expanded
  final `native-final-podman.log` passed all 41 expanded cases after the Task 13
  review fixes, including descendant PID cleanup and complete capability binding.

After public routing and review fixes, focused host regression passed 181 tests
with 19 native-environment skips. In the pinned Docker image, real public CLI
routes passed for Python, hybrid and native workers. The hybrid route used the
existing extension built with pinned Rust 1.75 and temporary matching dist-info;
this checks routing and semantics, not packaging or release qualification. The
native CLI test blocks extension imports in the parent process. Docker reported
only pytest's expected cache-write warning for the read-only checkout.
The later measurement-specific host suite passed 93 tests with two skips.

All native runs use the pinned tool image
`sha256:d315a3547ca440275c49915b2ef38a0d0d947a0e0cbec8b4f124d5d61f7782f1`,
Rust/cargo 1.75.0, required native capability flags and `OMP_NUM_THREADS=1`.
Docker requires socket access; rootless Podman uses `--userns keep-id` with UID
1000 so it can share the host-owned build cache. Initial permission/setup failures
were preserved and corrected; they are not qualification passes.

## Remaining work, in dependency order

1. Complete Task 14 packaging and the Python-free native worker image, inspect
   transitive loaded libraries and child execution, and run all installed gates
   on Docker and Podman. Internal worker tests do not prove this installed boundary.
   Run the full CDR/CP-PLL profiles with unchanged policies and resolve/report
   baseline capability or external-source prerequisites explicitly.
2. Implement and test Task 15 freeze/runner/audit. Freeze release binaries,
   fixtures, images, complete arm schedules and both timing boundaries before
   ordinary timing. Do not use debug builds or these correctness trials as speed
   evidence. No official native/Python performance matrix was executed here.
3. Record Task 16 architecture, correctness and performance verdicts separately.
   Keep Python as the mixed default until the separately approved adoption gate.

The detailed local ledger also records the fresh review and each RED-to-GREEN
fix. Do not mark Tasks 12-16 collectively complete from this checkpoint.

## 2026-10-22 CDR qualification continuation

The previous pending CDR statements above are superseded by the completed
physical runs. The installed Python-free worker completed the frozen nominal
4096 UI CDR on Docker and Podman. Independent verification passed all six
reference families. The public native CLI also passed nominal, repeated nominal
and refined profiles on both launchers, including 4,230 unchanged precision
checks per launcher; accepted nominal repeats were byte-identical, and the
event/control outputs matched across launchers. Exact run identities, timing,
RSS, output digests and verifier reports are indexed in
`artifacts/native-cosim-20261022/cdr-full-acceptance.json` and
`cdr-acceptance-index.json`.

Current scope remains provisional NO-GO for default migration. One real
source-cross fixture is qualified per launcher, but the complete matrix is not.
The owner has supplied the original CP-PLL workspace. All 14 original and
exact historical adapted inputs are now hash-verified in ignored
`artifacts/native-cosim-task15-runner/cp-pll-inputs`; full native qualification
remains pending. The frozen RC-only performance schedule
contains 252 worker observations and has zero measured cells; the CLI boundary
and full workload matrix have no measurements. The legacy freeze retains its fail-closed preflight. New identity-bound RC
experiments execute both worker and CLI boundaries and independently audit
retained outputs; they remain partial. See `docs/PERFORMANCE.md` for commands. Do not infer a Rust/native speed result from CDR
correctness or resource observations. Keep Python mixed execution as the default.

Task 16's separate architecture/correctness/performance verdict is recorded in
`docs/acceptance/native-rust-ngspice-worker.md`. Remaining work is: execute the full external CP-PLL profile, qualify all frozen
source-cross rows, extend the RC runner to every remaining workload and shipping-Python control,
and run the full frozen matrix. The earlier checkpoints in this file remain
historical records of what was pending at their dates.


The initial new RC experiment was stopped and quarantined after 174 completed
Docker observations because unit tests ran concurrently with ordinary trials,
contrary to the approved design. `protocol-deviation.json` and
`quarantine-audit.json` preserve the reason and all counts; no official ratio or
performance qualification follows. The queued Podman experiment was stopped
before launch. Finish all implementation and verification before a new official
freeze; then run each launcher sequentially without concurrent tests/builds.

## 2026-10-23 fresh installed-worker checkpoint

Task 14's fresh Python-free package was built from revision
`9c0599963927f34325ac40a2eaaaf32f8e2dd154`. Docker image
`sha256:8a12b4835915f09b5d6f8e161a1eb6cac983ac5c008761f0ee5da398e7539451`
and Podman image
`sha256:0910639d335c088277be092194f88229e5d75c1e88c74631c1b43047d3507e1c`
installed the identical worker binary (SHA-256
`4bb67f8aca24aaf0373810d2a0ad844b6a43525e463331a846e5c2d55a484a9a`). The
required installed test suite passed on both launchers. Each fresh image also
passed the complete frozen CP-PLL worker profile: repeated nominal and 2 ps
refinement runs independently passed reference verification, then the unchanged
comparison accepted repeatability and convergence. The same images passed the
full nominal 4096 UI CDR reference gate and all six fixed source-cross worker
cases, with and without recording. `strace -f` captured each child execve in all
twelve source-cross worker trees, with no Python executable observed. See
`docs/acceptance/native-rust-ngspice-worker.md` and the ignored archived run
evidence under `artifacts/native-cosim-task14-20261023/`.

Task 14 installed qualification is complete for the recorded Linux x86_64
subset. This does not qualify native/Python performance or default migration.
Task 15 performance measurement and Task 16 adoption remain separate and
incomplete.
