# M7.4 Rust Event Runtime Compatibility Expansion

Status: Historical qualification **no-go**; see the later ADR-031 re-qualification
[record](m74-rust-event-parity-adr031-20261019.md), which passed. The owner
subsequently adopted the qualified extension under ADR-032 on 2026-10-19.
Decision recorded: 2026-10-18 (Asia/Taipei); official measurements ran on 2026-10-17 UTC.

The owner approved the [design](../superpowers/specs/2026-10-17-m7-4-rust-event-parity-design.md)
and [native implementation plan](../superpowers/plans/2026-10-17-m7-4-rust-event-parity.md).
All 576 official trials completed successfully, and both added-workload comparisons
passed. The unchanged baseline comparison failed four wall gates in Docker and
three in Podman. Therefore this record does not extend ADR-030's qualified scope.
Python remains the default/reference engine. Mixed and analog execution remain
on Python/ngspice; explicit Rust dispatch does not silently fall back.
M7.2 remains unaccepted. No default change, remote push or release is authorized
by these results. M7.3's historical acceptance and evidence remain unchanged.

The 2026-10-19 re-qualification supersedes the no-go ruling for qualification
status. ADR-032 separately records adoption and source-push authorization.
The original measurements and outcome below remain historical evidence.
Python was the default during these measurements. ADR-033 subsequently makes
Rust the event-only default; release publication remains separate.

## Candidate and frozen experiment

- Clean measured source: `9d24c2f5fc0de3e69c4e359d89fb64d2d7ab5b11`.
- Workload/configuration/oracle freeze: `2acaacc`, before candidate timing trials.
- Implementation: protocol 3, project event IR 1.10/1.11 checked division/ceil,
  bitwise/shifts, computed delays, captured transport updates, multiple/change
  sensitivities, and ADR-019 complementary-edge ownership.
- Public frontend/IR semantics, Python reference, analog solver, trace formats,
  default engine and mixed dispatch boundary are preserved. IR 1.12 is rejected.
- Platform: Linux x86_64, installed Python 3.12.3, Rust/cargo 1.75.0,
  `x86_64-unknown-linux-gnu`, and locked dependencies.
- Host: Intel Core i3-9100F, four logical CPUs/affinity 0-3; container cgroup
  CPU/memory maxima unrestricted. OMP/OPENBLAS thread counts are 1; MKL unset.
- One excluded warmup, five ordinary samples, one instrumented and one profiled
  trial per scenario/engine. Ordinary medians alone determine performance.
- Outer timeout 300 seconds, native budget 90 seconds, RSS sampling 0.01 seconds.
  Unique owner labels and cleanup confirmations are retained. Arms and matrices
  ran sequentially, without concurrent correctness gates/builds.

The baseline has 14 scenarios and 112 trials per arm; the extension has four
scenarios and 32 trials per arm. Each launcher used one immutable runtime image
for both configurations and engine policies. No retries, replacement samples,
pooled launchers/modes, discarded outliers, changed inputs or relaxed budgets
were used. Later documentation commits do not change the measured revision.

| Launcher | Immutable image | Extension SHA-256 |
| --- | --- | --- |
| docker | `sha256:bcac1ea9719080af058216e376dade3cf2b51d1b239ed5a71de5399cde4f0c8f` | `4b2f7dd2013322c184ef6cec788983358c646cc50d8ea0e5c46358a373928520` |
| podman | `sha256:874f655cb64282fd6a864660dfbd0a0e5825fcdcaf5608e38724336247c81515` | `4b2f7dd2013322c184ef6cec788983358c646cc50d8ea0e5c46358a373928520` |

Installed native build/input identities (recorded separately per launcher):

- `source_sha256`: `a43a6d956ffd62d19dfd30fbef6027b003a381e667169b84afcbcf5ca539aeda`.
- `cargo_lock_sha256`: `bb6fade1534e26f0de2608947380b4689723595de9e82e7993b66878690ae5eb`.
- `build_requirements_sha256`: `a2a814e46ad983f204a4d74a88ceb729b134b57f92737f96304c64706ede78f6`.

Captured configuration SHA-256:

- `scripts/performance/baseline.json`: `86a42a48165e716e250d2744167b394b2611a8fd4bf2b136aa8d88ee918bdc18`.
- `scripts/performance/event-compat.json`: `6eb0b79a78b27d0780a079af34ca6799acd3f9ed25b79e83ae458e67d465d3a8`.

## Correctness, packaging and installed gates

| Gate | Result |
| --- | --- |
| Pinned Rust native suite | 28 passed |
| Pinned installed focused suite, each Docker/Podman | 723 passed, zero skips/failures/errors |
| Required FST toolchain/export, each launcher | 20 passed, zero skips |
| Synchronization suite, each launcher, repeated twice | 145 passed per run; four artifacts identical across repeats and launchers |
| Independent physical recording, each launcher | Two passed, unchanged numerical policy |
| Independent mixed RC, each launcher | Actual Python engine; ordinary/instrumented/profiled six-artifact equality |
| Installed feature/mode/offline CSV/FST smoke | 12 passed across both launchers and explicit policies |
| Pinned optional-package rebuild suite, each builder | Seven passed, zero skips |
| Pinned developer broad ADR-028 selection | 2676 passed, 79 optional skips, 136 deselections, zero failures/errors |
| Independent implementation review | 113 passed across eight modules; no migration fix requests |
| Real historical protocol-2 inspection without extension | 4003 observations content-checked successfully |

The focused selection includes `tests/runtime/rust_core`, `tests/performance`,
`tests/probes`, and `tests/integration/test_project_rust_event.py`. Optional
package tests run separately in builders that contain the pinned Rust compiler.
New event/schema-1.11 semantics execute explicitly; the unrelated CDR/external
qualification boundary is not used to skip them.

Reproducibility compares two clean-target wheel/sdist rebuilds from the **same
extracted sdist**, with byte identity, source/license inventory, protocol-3 smoke,
and isolated installation. It does not claim identity between a first-build
archive and an extracted-tree archive containing generated PKG-INFO.
Base-only images have no extension; explicit Rust selection fails without
publication, while default Python succeeds. Live execution requires protocol 3;
saved protocol 2/3 evidence is readable without importing a live extension.
The historical inspection used the real M7.3 `bdabc01` Docker event-center
ordinary-0 recording, without editing its metadata or observations.

The complete broad selection ran with a copied host Python 3.12.3 prefix and
`requirements.lock` in an isolated `/tmp` developer environment. Only ensurepip
was copied from the existing interpreter for bootstrap because the host venv
package is absent; no system installation was changed. Installed/focused/package
qualification uses the untouched pinned images/builders, not this copied prefix.
`broad-skip-reasons.json` retains every broad skip reason. Required native/FST/
package cases have zero skips in their dedicated pinned gates.

## Performance decision

Frozen rules: dense `event-delay-1` and `event-horizon-200000` wall medians must
be at most 0.80 of Python; every baseline and added scenario must be at most
1.05 of Python, with RSS at most `B + max(0.05 * B, 4194304)` bytes.
All dense targets and RSS gates pass. Seven baseline wall gates miss, so the
whole candidate is a no-go despite passing all added-workload gates.

Ratios below are candidate/control ordinary medians. Mixed candidate trials
explicitly resolve to Python; their timing differences do not identify a
Rust-specific cause. Five samples are descriptive, and process-tree RSS is
sampled concurrent memory, not unique memory or an exact peak. No universal
speedup or mixed/analog Rust acceleration is established.

### Existing baseline

| Scenario | Docker wall ratio | Podman wall ratio | Docker RSS ratio | Podman RSS ratio | Wall result |
| --- | ---: | ---: | ---: | ---: | --- |
| event-center | 0.422676 | 0.421378 | 1.022542 | 1.019894 | Pass |
| event-delay-1 | 0.512003 | 0.693863 | 1.029979 | 1.023621 | Pass |
| event-delay-100 | 1.055154 | 0.957282 | 1.025875 | 1.021019 | Miss: Docker |
| event-horizon-2000 | 0.885897 | 1.115044 | 1.018093 | 1.024240 | Miss: Podman |
| event-horizon-200000 | 0.603086 | 0.241302 | 1.009143 | 1.014355 | Pass |
| event-probes-0 | 0.559240 | 0.463098 | 1.016030 | 1.016958 | Pass |
| event-probes-16 | 0.743516 | 0.756772 | 1.011092 | 1.024109 | Pass |
| mixed-center | 0.879608 | 1.139016 | 0.995939 | 0.996169 | Miss: Podman |
| mixed-delay-1000 | 1.066549 | 0.901567 | 1.004209 | 1.000823 | Miss: Docker |
| mixed-delay-100000 | 0.898135 | 1.119163 | 1.000671 | 0.998175 | Miss: Podman |
| mixed-horizon-2000000 | 1.214100 | 0.996218 | 1.000792 | 0.997660 | Miss: Docker |
| mixed-horizon-8000000 | 0.998827 | 0.940122 | 0.978578 | 1.001370 | Pass |
| mixed-probes-0 | 1.188536 | 1.002285 | 1.002037 | 0.992650 | Miss: Docker |
| mixed-probes-16 | 0.976068 | 1.001250 | 0.997265 | 0.999392 | Pass |

### Added compatibility workloads

| Scenario | Docker wall ratio | Podman wall ratio | Docker RSS ratio | Podman RSS ratio | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| event-compat-captured | 0.987019 | 0.985772 | 1.020237 | 1.023024 | Pass |
| event-compat-computed | 1.034722 | 1.045623 | 1.028770 | 1.020030 | Pass |
| event-compat-ownership | 0.969162 | 0.956876 | 1.020230 | 1.020287 | Pass |
| event-compat-triggers | 0.939920 | 0.944853 | 1.023136 | 1.028571 | Pass |

### Ordinary wall medians and complete sample distributions

The four comparison JSON files retain all five wall/RSS samples, quartiles,
minima/maxima, availability counts and exact pass boundaries. No sample is
removed. For example Docker `event-delay-1` Rust ordinary wall samples span
5.828-22.521 seconds; this variability is retained rather than normalized away.
A separately justified investigation is needed to distinguish runtime overhead
from execution-environment variation before another qualification experiment.

| Launcher | Configuration | Scenario | Python median (s) | Candidate median (s) |
| --- | --- | --- | ---: | ---: |
| docker | baseline | event-center | 3.290906 | 1.390985 |
| docker | baseline | event-delay-1 | 25.690194 | 13.153461 |
| docker | baseline | event-delay-100 | 1.066737 | 1.125571 |
| docker | baseline | event-horizon-2000 | 1.057224 | 0.936591 |
| docker | baseline | event-horizon-200000 | 26.097511 | 15.739039 |
| docker | baseline | event-probes-0 | 2.107961 | 1.178856 |
| docker | baseline | event-probes-16 | 7.507297 | 5.581795 |
| docker | baseline | mixed-center | 4.244789 | 3.733751 |
| docker | baseline | mixed-delay-1000 | 16.726812 | 17.839973 |
| docker | baseline | mixed-delay-100000 | 2.917122 | 2.619970 |
| docker | baseline | mixed-horizon-2000000 | 2.836210 | 3.443442 |
| docker | baseline | mixed-horizon-8000000 | 5.614433 | 5.607846 |
| docker | baseline | mixed-probes-0 | 2.402786 | 2.855798 |
| docker | baseline | mixed-probes-16 | 5.573392 | 5.440008 |
| docker | compatibility | event-compat-captured | 0.952111 | 0.939752 |
| docker | compatibility | event-compat-computed | 0.898475 | 0.929672 |
| docker | compatibility | event-compat-ownership | 0.902456 | 0.874626 |
| docker | compatibility | event-compat-triggers | 0.943624 | 0.886931 |
| podman | baseline | event-center | 3.284252 | 1.383913 |
| podman | baseline | event-delay-1 | 29.024298 | 20.138899 |
| podman | baseline | event-delay-100 | 1.062759 | 1.017360 |
| podman | baseline | event-horizon-2000 | 1.065069 | 1.187599 |
| podman | baseline | event-horizon-200000 | 25.616022 | 6.181188 |
| podman | baseline | event-probes-0 | 2.550593 | 1.181176 |
| podman | baseline | event-probes-16 | 7.345333 | 5.558742 |
| podman | baseline | mixed-center | 3.734954 | 4.254173 |
| podman | baseline | mixed-delay-1000 | 16.853617 | 15.194670 |
| podman | baseline | mixed-delay-100000 | 2.611021 | 2.922158 |
| podman | baseline | mixed-horizon-2000000 | 2.809485 | 2.798860 |
| podman | baseline | mixed-horizon-8000000 | 5.948509 | 5.592323 |
| podman | baseline | mixed-probes-0 | 2.355876 | 2.361259 |
| podman | baseline | mixed-probes-16 | 5.354600 | 5.361293 |
| podman | compatibility | event-compat-captured | 0.943459 | 0.930036 |
| podman | compatibility | event-compat-computed | 0.891963 | 0.932657 |
| podman | compatibility | event-compat-ownership | 0.898445 | 0.859701 |
| podman | compatibility | event-compat-triggers | 0.942226 | 0.890265 |

## Execution and retained evidence

Machine-local, git-ignored evidence is retained under
`artifacts/m74-evidence/qualification-20261017/` in the main repository.
Raw official evidence is retained; no unsuccessful comparison is replaced.

| Launcher | Configuration | Arm | Start UTC | Finish UTC | Elapsed (s) |
| --- | --- | --- | --- | --- | ---: |
| docker | baseline | control | 2026-10-17T16:19:45.829286+00:00 | 2026-10-17T16:43:24.781771+00:00 | 1418.95 |
| docker | baseline | candidate | 2026-10-17T16:43:24.820007+00:00 | 2026-10-17T16:59:22.498058+00:00 | 957.68 |
| docker | compatibility | control | 2026-10-17T17:00:08.725089+00:00 | 2026-10-17T17:00:49.773443+00:00 | 41.05 |
| docker | compatibility | candidate | 2026-10-17T17:00:49.809920+00:00 | 2026-10-17T17:01:28.944915+00:00 | 39.13 |
| podman | baseline | control | 2026-10-17T17:01:31.157804+00:00 | 2026-10-17T17:25:31.459249+00:00 | 1440.30 |
| podman | baseline | candidate | 2026-10-17T17:25:31.580340+00:00 | 2026-10-17T17:42:11.086823+00:00 | 999.51 |
| podman | compatibility | control | 2026-10-17T17:43:03.077120+00:00 | 2026-10-17T17:43:45.130037+00:00 | 42.05 |
| podman | compatibility | candidate | 2026-10-17T17:43:45.219053+00:00 | 2026-10-17T17:44:24.052375+00:00 | 38.83 |

`official-driver.py`, each root's `environment.json`, `configuration.json`,
`execution.json`, per-arm exact argv/logs and `sha256.json` bind revision, image,
inputs, engine selection, build and cleanup. `official/*-comparison.json` retain
valid failed baseline comparisons (exit 1) and successful extension comparisons
(exit 0). All trial processes exited successfully. No timing claim reuses M7.3
or host-development measurements.

The official commands were the existing `qualify_rust` API with an inspected
immutable image, followed by `compare_rust` for baseline and
`compare_event_compat` for `scripts/performance/event-compat.json`:

```sh
python -m scripts.performance.qualify_rust --launcher LAUNCHER --image IMMUTABLE_ID --evidence-root NEW_ROOT
python -m scripts.performance.qualify_rust --launcher LAUNCHER --image IMMUTABLE_ID --evidence-root NEW_ROOT --config scripts/performance/event-compat.json
python -m scripts.performance.compare_rust --control ROOT/control/baseline --candidate ROOT/candidate/baseline --output NEW_REPORT
python -m scripts.performance.compare_event_compat --control ROOT/control/baseline --candidate ROOT/candidate/baseline --output NEW_REPORT
```

`fixed-gates-driver.py` and `fixed-env-9d24c2f5fc0d/` retain exact correctness,
physical, offline, installed and package commands. `pinned-broad.xml` and its log
retain the broad run; `pinned-broad-temp.tar.zst` retains its temporary artifacts.
`final-audit.json` records complete official hash-inventory checks and exact
corresponding events, assignments, state, gzip observations, synchronization and
voltages bytes, including paired absence of optional files. IR/origin staging
paths are not stripped indiscriminately: the strict comparators validate captured
logical input/source identity separately. `source-coordinate-audit.json` additionally verifies all 576 IR/origin JSON pairs, mapping only source `path` fields and `/bridges/*/config_path` to the exact descriptor directory plus inventoried filename, with equal captured SHA-256; line/offset/origin IDs and every other value remain exact. The initial source-only auditor omission of bridge configuration coordinates is retained as an auditor failure, not an engine failure. `evidence-manifest.json` inventories
retained regular-file hashes and symlink targets without following external links.

### Preserved development/environment failures

- Initial host Python 3.12.0 results are supplemental only. Its broad run was
  interrupted after 1143 passes/67 skips when pinned 3.12.3 became available.
- A runtime-only pinned broad attempt produced 2637 passes/100 skips/16 failures/
  two setup errors. Failures required developer Git/Rust, pip-download network,
  base dependencies for nested venvs, or an environment without baked image
  identity. The complete pinned developer broad replacement above passes.
- Host profile suite: 113 passes/five optional host FST skips/one PATH failure.
  Correcting PATH passed the failing entrypoint test; real profile image cases
  passed, and the required in-image FST gate has zero skips.
- First historical inspection omitted writable temporary storage and failed;
  adding tmpfs passed. Both logs remain. Reviewer approval-service usage-limit
  interruption was resumed in the same reviewer context.
- Host venv creation initially lacked ensurepip; isolated bootstrap/install logs
  and developer-environment identity are retained. No test or product behavior
  was weakened to accommodate these environment failures.

## Independent review and known limitations

The one fresh-context whole-branch reviewer checked protocol/live versus saved
compatibility, RHS-before-delay error ordering/prefix/span, captured ID digit
boundaries and bounds, same-symbol multi-trigger subscriptions/running-pending
activation, composed initialization/same-value/gzip equality, and frozen complete
comparison policies. Eight independent test modules passed (113 tests). There
were no migration Critical/Important/Minor fix requests; no second full review
was dispatched. The same reviewer independently assessed the final measurements: all 576 original trial/schedule records, five-sample gates and eight-arm execution identities; 1844 file hashes and 32 semantic byte pairs were independently checked. The reviewer supports the no-go and reports no new findings. Full-file, full-origin and broad/package-log audits beyond those spot checks remain executor verification.
`independent-review.md` and the final evidence assessment retain review scope.

The reviewer reproduced a pre-existing shared limitation: a validated programmatic
IR process ID `captured:0` can collide with generated transport IDs and apply an
update early (`x <= #(3) 7; #1;`). Python and Rust match this existing behavior;
normal compiler-generated process IDs do not collide. Fix internal identity
separation or reserve IDs in both engines in a separately scoped change.
General inherited private-protocol hardening was not comprehensively audited.
Frontend initializer expansion and source-unreachable conversion-error cases
remain outside this migration. No deferred minor findings were reported.

## Execution rulings

The following decisions preserve the specification and disclose their costs.

- Approved implementation plan authorizes the isolated worktree, so no repeat consent is needed — create .worktrees/m74-rust-event-parity — cost if wrong: an extra reversible worktree.

- set RUSTUP_TOOLCHAIN=1.75.0 for host commands because cargo --manifest-path does not select a nested toolchain file from repository cwd — enforces the existing pin — cost if wrong: build failure, not unqualified evidence.

- parameter ceil and bitwise variable initializers in the initial test source are not frontend-supported; use supported parameter division/constant initialization and perform bitwise evaluation in the body — no frontend expansion is authorized — cost if wrong: an existing unsupported initializer remains unsupported, explicitly.

- move existing project-schema activation/progress checks for 1.11 forward from Task 6 — admitting 1.11 arithmetic must not temporarily apply legacy process semantics; new reactivation test observed RED (n=1 versus 2) — cost if wrong: incorrect 1.11 process restart, covered by the differential test.

- source-level real-to-integer RHS conversion errors are statically rejected by the existing frontend (confirmed with minimal input); exercise valid-source RHS overflow versus negative delay for runtime precedence instead — preserves no-frontend-expansion boundary — cost if wrong: runtime conversion precedence itself is not reachable through this source test.

- final task-done verifies the changed composition/integration modules rather than repeating the already-passing million-row broad test — no production changes followed that broad run and all added tests are covered — cost if wrong: interactions caused solely by newly added test ordering would wait for the final broad gate.

- installed compatibility smoke keeps the frozen 20000-tick geometry; reduce only repetitions/warmups, not horizon — Task 8 deliberately rejects changed geometry — cost if wrong: smoke is slightly longer, with no semantic compromise.

- commit package tests/README before container checks because the existing image helper requires a clean committed checkout — tests change no runtime code, host package tests run before that commit — cost if wrong: a later fix requires another clean image. A pending acceptance record is created with the README to avoid a broken documentation link.

- host Python is 3.12.0, so host tests/rebuilds are development evidence only; run authoritative focused/rebuild gates on pinned 3.12.3 container images/builders as well — meets the qualification platform boundary — cost if wrong: additional verification time; no timing-claim expansion.

- final task-done validates the retained installed/package/profile XML inventories rather than repeating the identical 8-minute installed test run — all required installed cases already ran on the clean candidate and no code changed — cost if wrong: an evidence-verifier defect could miss an unrelated failure; raw XML/logs remain inspectable.

- captured:0 process-ID collision is pre-existing Python behavior and native matches it — preserve the executable-reference contract in this migration and document a shared-runtime follow-up — cost if wrong: crafted validated IR retains the known early-update behavior.

- a comprehensive audit of inherited private-protocol structural defenses is outside this construct-extension review — new instruction/reference/type validation is tested, but no general hardening claim is made — cost if wrong: unrelated pre-existing malformed private input weaknesses remain.

- do not expand frontend initializer grammar or invent unreachable source conversion-error cases — approved scope keeps existing frontend semantics — cost if wrong: those source forms remain unsupported.

- performance judgment remains pending until all matrices are submitted — implementation review alone cannot qualify M7.4 — cost if wrong: acceptance is delayed rather than overstated.

- independently verify fixed-gate XML inventories as executor because reviewer did not re-audit them — preserve exact logs/argv and distinguish reviewer inspection from executor evidence — cost if wrong: gate evidence audit has one pair of eyes.

- historical protocol-2 CLI inspection was independently executed by the implementer in the base-only image after reviewer approval-service interruption — actual M7.3 archived event-center recording inspected content successfully without the extension; initial missing-tmpfs invocation retained separately — cost if wrong: historical archive compatibility audit has one pair of eyes.

- the runtime image is not a general developer environment — initial pinned broad run retained 2637 passed/100 skipped/16 failed/2 errors, with missing Git/Rust, no-network pip-download fixtures, fixed image environment affecting host-manifest assertions, and child venv base-dependency gaps — execute the complete broad selection in a host-accessible pinned developer Python instead — cost if wrong: additional verification time, no weakened tests.

- interrupt supplemental Anaconda 3.12.0 broad run (1143 passed/67 skips, no failures before interruption) once host /usr/bin/python3.12 was confirmed 3.12.3 — create an isolated /tmp Python-prefix copy and copy ensurepip only for bootstrapping because host venv package is absent; lock both base and dev-venv dependencies to requirements.lock — avoids system package changes and meets the Python/dependency pin — cost if wrong: copied-prefix environment differences must be disclosed; installed qualification still uses untouched pinned images.

- record M7.4 qualification as no-go if any frozen launcher/scenario gate misses — Docker already has four valid wall misses, so passing added workloads does not adopt the extension; finish the remaining frozen matrices without replacement samples — cost if wrong: adoption waits for a separately justified experiment rather than an unsupported promotion.

- full retained hash/semantic audits are executor verification beyond reviewer spot checks — all four inventories and 1344 file pairs pass; preserve raw files and audit scripts/results — cost if wrong: complete-file audit has one pair of eyes, with independent spot checks only.

- timing causation and unobserved activity outside the recorded experiment are not established — report measured ratios and retained own execution history, do not attribute Python-only mixed misses to Rust or claim a universal causal result — cost if wrong: root-cause work remains before another experiment.

- compare IR/origin trees only after exact descriptor-bound coordinate mapping — all 576 JSON pairs match, preserving source filename/hash, all line/offsets/origin IDs and every other field; source path fields plus /bridges/*/config_path mapped only to equal inventoried bridges.json bytes — cost if wrong: a coordinate-auditor defect could hide a coordinate difference, so exact rules, failed source-only attempt and normalized hashes are retained.

- final verification reuses completed candidate runtime/matrix evidence and runs docs/link/record checks after documentation-only edits — no runtime behavior changed after 9d24c2f, and no further timing claim is made for later documentation commits — cost if wrong: documentation-induced packaging byte differences remain unqualified, explicitly.

- preserve the isolated implementation branch/worktree after the valid performance no-go — failed acceptance prevents integration/promotion, while the approved plan permits recording a truthful no-go — cost if wrong: adoption and any new optimization require a separate follow-up rather than an automatic merge.

## Decision and next task

Keep the implementation candidate isolated on `m74-rust-event-parity`; do not
promote M7.4 or change defaults. The implementation and evidence are reviewable,
but the frozen acceptance policy rejects this candidate. Next investigate the
short-event and Python-only mixed timing misses and observed sample variability,
then approve a separately scoped optimization/experiment before new qualification.
Later mixed-runtime migration and default selection are not implemented by this work.
