<!-- Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0. -->
# Native Rust/ngspice worker: provisional acceptance

**Decision: NO-GO for default migration or retirement of the Python/hybrid
paths.** This record describes verified installed execution, not final physical
or performance qualification. The explicit native backend must remain
opt-in. A separate adoption decision is required after the missing gates pass.

## Identity and execution evidence

The installed Python-free container was checked with both Docker and Podman,
using image ID
`sha256:64b2b1d82e6c07f90f55c79b90fca86b4fa7e6fa105803656870b05d5447f2ae`
and claimed source revision
`0408297a6b0fcdcce3c2ff587318245195b6e599`.
The image acceptance records the installed executable and package manifest,
image identity, dynamic dependency closure, and runtime UID `1000:1000`.
The installed worker successfully processed the short prepared mixed fixture
with zero and sixteen probes on both launchers. Seven scientific result files
were byte-identical to the separate Python reference, as was the gzip probe
file in the sixteen-probe cases.

Live `/proc` inspection observed the worker and `libngspice.so` mappings
and an OpenVAF subprocess, with no Python process name or `libpython`
mapping detected during the sampled windows. This is sampled evidence,
**not** a complete syscall-level history of every child `execve`.
The original mapping/process snapshots and both output manifests are saved
under `artifacts/native-cosim-20261022/native-execution-{docker,podman}-probes-{0,16}/`.
Their SHA-256 values are listed in corresponding
`native-execution-{docker,podman}-probes-{0,16}.json` records. The package
acceptance file is `native-cosim-install-acceptance.json` in the same root.
The `provisional-acceptance-index.json` in that directory hashes all
28 independently retained evidence files: four native execution records,
sixteen original mapping/process/manifest files, and eight qualification
logs or audit records. Its verdict is `no-go` with separate false
architecture, correctness, and performance qualification flags.
The evidence is local and ignored by version control; preserving that
directory is necessary for independent re-audit.

## 2026-10-23 fresh installed-image qualification

A fresh Python-free package and runtime image were built from source revision
`9c0599963927f34325ac40a2eaaaf32f8e2dd154` using locked Rust/cargo 1.75.0.
Docker image `sha256:8a12b4835915f09b5d6f8e161a1eb6cac983ac5c008761f0ee5da398e7539451`
and Podman image
`sha256:0910639d335c088277be092194f88229e5d75c1e88c74631c1b43047d3507e1c`
contain the same worker binary SHA-256
`4bb67f8aca24aaf0373810d2a0ad844b6a43525e463331a846e5c2d55a484a9a`
and identity SHA-256
`8161c8ffabd51ad472ea07920ffb1fca7206055aa0c6dc3dd75b1bd1750b3f49`.
Each required installed suite passed with 13 passed and 2 optional local-evidence
skips. It verified the installed package inventory, worker identity, dynamic
dependency closure, UID `1000:1000`, zero- and sixteen-probe parity, and a real
source-cross fixture. Live `/proc` sampling observed ngspice and OpenVAF without
Python.

The fresh installed worker then passed the frozen nominal 4096 UI CDR profile
on both launchers. Independent verification passed all six existing reference
families. Docker measured 96.356 s / 20.60 MiB sampled worker-tree RSS; Podman
measured 98.833 s / 26.69 MiB. The same images passed all six fixed source-cross
cases (cross-only, half-step and feedback, each with and without recording),
including saved-evidence verification and nonempty recorded observations.

Complete `execve` syscall traces for each source-cross worker lifetime were
captured with `strace -f -qq -e trace=execve` in a temporary audit container.
All six cases per launcher recorded the worker, OpenVAF, linker and ngspice
version invocations, and no Python executable. The audit-only strace binary was
read-only mounted from the host; `SYS_PTRACE` and unconfined seccomp were enabled
only on these diagnostic containers. Trace indexes, raw logs and verifier output
are included in the extended archive below. This trace scope covers the fixed
source-cross matrix; it is not an official performance measurement.

The frozen full-horizon CP-PLL worker gate then passed independently in each
fresh image. Each launcher completed two nominal 10 ps trials and one 2 ps
refinement through the Python-free worker, and each trial passed independent
reference verification under the unchanged policy and 512 MiB nominal RSS
limit. The original comparison utility accepted nominal repeatability and
refinement on both launchers; maximum voltage change was
`4.0713047316787154e-06 V`. Docker wall/RSS observations were 231.967 s / 21.82
MiB, 236.401 s / 22.41 MiB, and 532.115 s / 48.75 MiB. Podman observations
were 230.721 s / 30.91 MiB, 247.771 s / 66.95 MiB, and 541.701 s / 66.42 MiB.
The two comparison JSON reports and all accepted raw trial trees are retained
in `artifacts/native-cosim-task14-20261023/cp-pll-python-free-installed-evidence.tar.zst`;
the archive SHA-256 is
`6afd871236302e410f357c051042d4eff4b4d0992074c64ad18b50495ffd06f1`.
Fresh CDR runs, all source-cross results and execve traces are retained in
`artifacts/native-cosim-task14-20261023/fresh-cdr-source-cross-execve-evidence.tar.zst`
(SHA-256 `c45dd1d4ce710b0e6314bb9288e3e544e8c4c1d5891c2e14810c21be759d5624`).
The consolidated ignored report is
`artifacts/native-cosim-task14-20261023/fresh-installed-qualification-summary.json`.

## Recorded verification

| Gate | Observation | Status |
| --- | --- | --- |
| Installed native fixtures, Docker | 4 passed in an isolated artifact directory: identity, 0/16-probe execution, and real source-cross; `full-isolated-docker.log` | Passed for these fixtures |
| Installed native fixtures, Podman | 4 passed with the same immutable image and isolated evidence: identity, 0/16-probe execution, and real source-cross; `full-isolated-podman.log` | Passed for these fixtures |
| Installed real source-cross, Docker | 1 passed with the Python-free worker and separately verified saved evidence; `source-cross-installed-docker.log` | Passed for this fixture |
| Installed real source-cross, Podman | 1 passed with the same immutable image and separately verified saved evidence; `source-cross-installed-podman.log` | Passed for this fixture |
| Saved runtime evidence | 4 JSON records and 16 original files pass SHA-256 checks | Passed for sampled checks |
| Verification, frozen CDR and CP-PLL reference tests | 57 passed in the pinned toolchain image; `focused-reference-no-compiler.log` | Passed for selected tests |
| Documentation and release-document tests | 25 passed on host; `docs-regression.log` | Passed |
| Task 13 project routing and publication regression | 136 passed without deselection in the pinned Rust 1.75 builder with the offline-built protocol 4 extension; `task13-full-rust-regression.log` | Passed for selected tests |
| CI standalone-worker contract tests | Added release evidence and frozen-comparison contract suites to the existing native CI job; CI does not build or execute the required pinned ngspice/OpenVAF image | Contract coverage only |
| Sealed evidence overwrite guard and contract regression | 68 passed; `ci-contract-sealed-write-guard.log` | Passed |
| Focused native physical and prepared regression | 90 passed without skips in the pinned Rust 1.75/ngspice builder with clean Cargo target and offline-built protocol 4 extension; `focused-physical-with-optional-rust.log` | Passed for selected tests |
| Installed Python-free worker full-horizon CDR | Nominal 4096 UI run completed on Docker and Podman; saved output independently passed all six reference families; `cdr-full-acceptance.json` | Passed for frozen nominal profile |
| Public CLI native CDR, Docker | Nominal, repeat nominal and refined 4096 UI runs all passed reference verification; nominal traces are byte-identical; 4,230 existing precision checks passed | Passed for frozen CDR gate |
| Public CLI native CDR, Podman | Same three profiles and reference checks passed; nominal traces are byte-identical; 4,230 existing precision checks passed | Passed for frozen CDR gate |
| Cross-launcher CDR outputs | Docker and Podman `cdr-events.ndjson` and `cdr-vctrl.ndjson` hashes match for all three profiles | Passed |
| Fresh installed Python-free CP-PLL, Docker | Two nominal 10 ps trials and one 2 ps refinement independently passed the unchanged 40 us reference/policy gate; nominal repeatability and refinement comparison accepted; image `8a12b4835915` | Passed for this frozen profile |
| Fresh installed Python-free CP-PLL, Podman | Two nominal 10 ps trials and one 2 ps refinement independently passed the unchanged 40 us reference/policy gate; nominal repeatability and refinement comparison accepted; image `0910639d335c` | Passed for this frozen profile |
| Fresh installed Python-free CDR, Docker and Podman | Nominal 4096 UI run passed all six reference families on each fresh image | Passed for this frozen profile |
| Full installed source-cross worker matrix | All six fixed cases passed per launcher, including recorded/unrecorded cross-only, half-step and feedback variants and saved-evidence verification | Passed for this matrix |
| Source-cross child execution history | `strace -f` captured every child-tree `execve` call for all six cases per launcher; worker, OpenVAF, linker and ngspice probes observed; no Python executable | Passed for this matrix |
| Complete fair performance matrix | Partial RC freeze schedules 252 worker observations; 0 measured. New RC worker/CLI runner is physically tested; full source-cross/CDR/CP-PLL performance cells remain absent | Not qualified |

The reference Python toolchain image lacks a Rust compiler, while the host
does not have all required Python dependencies. The initial physical
regression attempt consequently stopped during fixture setup; its log,
`focused-physical-regression.log`, is retained as superseded evidence.
An existing Rust 1.75/ngspice builder image supplied both toolchains. Its
first run reached 18 passes and 1 skip before test-only coordinator
compilation failed due to mixed cached serde build artifacts. Rebuilding
with a clean Cargo target made the previously failing case pass and the
focused suite finished with 57 passed and 1 skipped. The skip was at
`tests/backend/test_native_cosim_worker.py:157`, where the builder's
Python environment has no `amsforge_rust_runtime` extension to import.
The pinned builder's `maturin 1.8.3` then built the optional extension
offline from the checked-in source using Rust 1.75.0. With that protocol 4
extension loaded from a separate artifact directory, the expanded physical
and prepared suite passed all 90 tests, and the full Task 13 suite passed
all 136 tests. The extension build evidence is retained in
`optional-rust-runtime-offline/` and its log in
`optional-rust-runtime-build.log`. These builder-based tests are useful
regression evidence but do not independently qualify the Python-free
installed runtime.
The installed Python-free worker also ran the checked-in real ngspice
source-cross fixture under Docker and rootless Podman with a live FIFO
supervisor. Each saved result was independently verified in a separate
read-only Python toolchain container; Python did not run in the worker
container. The two passes cover one real source-cross fixture, not the
full source-cross matrix.
Subsequent complete installed-fixture runs passed all four tests per
launcher in separate artifact directories (Docker 4 passed; Podman
4 passed). An independent audit confirmed the existing 28-file
provisional evidence index was unchanged by either run. These newer
full-suite logs are also outside that index.
The shared installation acceptance writer now refuses to execute when
its configured artifact directory contains a sealed acceptance index;
a unit test verifies rejection before any container command starts.
After this fail-closed guard was added, all four installed tests passed
again on Docker (`post-guard-docker.log`) and rootless Podman
(`post-guard-podman.log`). The release, CI, performance-policy, and
documentation regression passed 68 tests. The existing 28-file sealed
index remains valid; these newer results are not part of its inventory.
The initial source-cross runs also caused the shared install-acceptance
helper to overwrite the indexed installation record. Its original
SHA-256 was
`04818d2bc145e6279a0e6a10f341e01106213d444bc506422a873137222898d0`.
The exact original bytes could not be recovered: the `ldd` probe includes
process-specific library addresses. The original index was retained as
`provisional-acceptance-index-before-install-overwrite.json`, and the
active index explicitly records that superseded digest and reseal reason.
Its replacement entry hashes the actual newer Podman installation record,
not a reconstructed original. The added source-cross test now uses its
own artifact directory, preventing further overwrites. This disclosed
evidence replacement does not change the provisional **NO-GO** verdict.
The installed Python-free worker subsequently completed the full 4096 UI
nominal CDR profile on both launchers. A separate fixed-toolchain verifier
validated every saved run against the frozen reference; all six families
passed. The public CLI native path then completed nominal-1, nominal-2 and
refined profiles on each launcher. The accepted nominal repeats have
byte-identical CDR event and control grids, and the unchanged precision
comparison passed 4,230 checks per launcher. Docker and Podman produced
identical CDR event/control bytes for every profile. Wall times were
153.950/160.462/155.578 seconds on Docker and
158.500/163.756/156.482 seconds on Podman; supervised combined peak RSS
was 105,971,712/105,054,208/110,338,048 bytes and
105,971,712/105,971,712/112,631,808 bytes respectively. These are CDR
correctness/resource observations, not a Python/native performance ratio.
The machine-readable summary is
`artifacts/native-cosim-20261022/cdr-full-acceptance.json`; its 68-file
critical-evidence index is `cdr-acceptance-index.json`. Both are local,
ignored artifacts. The CP-PLL gate remains blocked because no directory
matching `benchmarks/cp_pll/external_sources.json` is configured or present.
The image and source revision above identify the tested installed artifact;
they are not evidence of completed full-migration qualification.
The original Python toolchain image bundles an extension with protocol
version 1, whereas this source revision requires protocol version 4.
Its first Task 13 run therefore deselected four Rust-worker reference
parameterizations and passed 132 compatible tests. The separate pinned
builder plus newly built protocol 4 extension resolved this test environment
limitation, as verified by the subsequent 136-pass run. These additional
regression logs and extension build artifacts are retained locally but are
not part of the previously sealed 28-file provisional evidence index.

## Frozen performance status

`artifacts/performance/native-cosim/partial-rc-frozen.json` describes
**only** the seven RC parameter rows for Docker and Podman. It schedules
252 worker-boundary observations across Python, hybrid Rust and native Rust
arms, warmups and ordinary repeats. None has been executed. The freeze
explicitly identifies `matrix_scope=partial-rc-only` and
`full_matrix_qualified=false`. There are no validated per-workload medians,
CLI boundary comparisons, resource caps, source-cross/analog-dominated
measurements, or full CDR/CP-PLL performance results. No Rust speedup,
regression freedom, or timing acceptance can be inferred.

The legacy freeze still writes `runner-preflight.json` with `status=blocked`
and exits 2 without synthesizing observations. The new opt-in
`native_cosim_execution` preparation command binds executable, source, template,
input and library identities, and freezes separate worker/CLI schedules. Each
launcher has 252 independent RC invocations over both boundaries. The runner
retains raw failures; the audit rechecks saved semantic outputs and applies
complete-cell wall/RSS budgets. The sparse approved RC row passed all six
Python/hybrid/native worker/CLI paths in the pinned Docker environment with
byte-identical scientific outputs. This is harness correctness evidence, not a
performance qualification. See [execution and audit policy](../PERFORMANCE.md).
The first new Docker RC experiment was stopped after 174 completed trials:
small unit tests ran concurrently, violating the approved measurement protocol.
All raw data and the reason remain under
`artifacts/native-cosim-task15-runner/docker-rc`; the quarantine audit reports
`qualification_state=invalid-protocol`, 174 observed, 78 missing, and both
performance flags false. The queued Podman experiment never launched. These
observations cannot support official medians, speed claims or adoption. A complete
workload freeze and shipping-Python regression control remain required after
implementation and all verification finish.

## Separate verdicts

- **Architecture complete:** Not yet accepted. A working standalone binary
  and installed image exist, but the required full installed/CI boundary
  and broader physical qualification remain outstanding.
- **Correctness qualified:** No. Only the named installed short fixture
  and selected reference/verification tests are proven.
- **Performance accepted:** No. The frozen partial schedule is unmeasured,
  and the full schedule and both timing boundaries are incomplete.
- **Adoption recommendation:** Keep Python mixed execution as the default,
  retain the hybrid path and saved evidence readers, and permit native
  execution only as an explicitly selected experimental/limited-scope path.

This NO-GO is an evidence-accounting decision, not a claim that native
execution is incorrect. Full qualification requires the outstanding physical
and installed gates, independent all-arm measurements, a completed matrix
audit, and an explicit subsequent adoption decision.


## External CP-PLL inputs resolved

The owner supplied `<cp-pll-checkout>`. Its README and six
original source files match the seven recorded upstream hashes. The remaining
seven adapted benchmark input files were copied byte-for-byte from the local
historical Git objects at `9cb621e^`; every recovered file matches the unchanged
`external_sources.json` inventory. All 14 inputs and per-file recovery provenance
are retained in ignored `artifacts/native-cosim-task15-runner/cp-pll-inputs`.
No adaptation was synthesized and no benchmark source, reference or tolerance was
changed. This resolves the missing-input prerequisite; it does not qualify any
new physical run. The external models remain excluded from tracked sources and
release artifacts under ADR-027.

## Source-cross CLI matrix continuation

The existing cross-only, half-step and same-time feedback cases passed through
the native public CLI with and without passive counter recording on Docker.
All six cases passed independent saved-evidence replay and the unchanged root,
assignment and end-time checks. Existing unsupported-source and large-feedback
refusal controls also remained failures without published results. The existing
physical crossing/discontinuity suite ran within this gate without skips.
Evidence is indexed by the unchanged 659-file
`artifacts/native-cosim-task15-runner/source-cross-native-full-docker/acceptance-index.json`;
its sibling context record binds the installed package wheel, source revision,
and immutable parent image. Earlier environment-preflight failures are retained.
The same six cases also passed on Podman. Its unchanged 659-file index is
`artifacts/native-cosim-task15-runner/source-cross-native-full-podman/acceptance-index.json`.
Both indices were rehashed at the stopping checkpoint; cross-launcher state,
assignments and recorded roots match. The expanded Python-free installed-worker
matrix remains pending. These are correctness results, not official timing data.


## Owner-requested stop and another-PC continuation

See the [2026-10-22 handoff](../handoffs/2026-10-22-native-cosim.md) and
[stopped-checkpoint summary](evidence/native-cosim-20261022-stop.json). Two full
40 us Docker native CP-PLL nominal worker attempts passed independent checks.
The first CLI attempt was cancelled by the owner stop (`cancelled=true`, cleanup
verified); retain its failed raw acceptance status rather than retrying it into
a success. Repetition/refinement comparison, remaining CLI profiles, Podman and
Python-free installed-image CP-PLL qualification remain pending. No complete
CP-PLL or performance acceptance follows. Draft full-matrix preparation, controls
and trial code is saved separately in pushed branch `native-cosim-matrix-20261022`
at `7ab3f70`; it is not integrated into main or approved for official timing.
