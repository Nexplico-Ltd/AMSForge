# Public Release Checklist

Release version: `1.1.0`

The state of the 1.1.0 gates is in [1.1.0-checklist.md](1.1.0-checklist.md). The rest of this file
defines the gates and records the evidence of 1.0.0.

1.0.0 is the first public release (ADR-047). The package version in the tree was bumped to `1.0.0`
by the owner's instruction (2026-12-22); before that, it stayed `0.4.0`. Qualification
evidence is bound to one exact revision, so the order is: a rehearsal of the full qualification on
the current revision to find problems early; then the version bump commit; then the final full
qualification on the bump revision, which is the revision that is published. The workflows read
the version from `pyproject.toml`, so the bump needs no workflow edit. Nothing here records a
release as done unless its evidence is named.

## 1.0.0 release evidence

- Released commit: `ddeb4a76a377be2a476d2c2f29729437e10dc7f7` of `Nexplico-Ltd/AMSForge`, tag `1.0.0`,
  [GitHub release](https://github.com/Nexplico-Ltd/AMSForge/releases/tag/1.0.0) of 2026-12-25 (UTC).
- Full qualification: run 51601856793 on that commit (`run_physical=true`), all four stages passed.
  `packages`: 27 passed. `broad`: 4000 passed, 100 declared optional skips. `profiles`: 28 passed on
  Docker and Podman, no skips. `validate`: passed.
- Public CI: run 51601853118 on that commit, passed.
- Package build identity: Python 3.12.3, Linux x86_64, glibc 2.39.
- `amsforge-1.0.0-py3-none-any.whl` SHA-256:
  `2c6827f12b7d95da652697e6a67aee116e8e44f0fce3330ff6ca895feded8978`
- `amsforge-1.0.0.tar.gz` SHA-256:
  `b63157fe7baee91e18ec86d6df94228dc2f4d847d7c85947a83d35763ddbb800`
- After publication, both files were downloaded without credentials and their hashes matched the
  qualified packages.

## Agent-verifiable gates

Each gate names the command or test that proves it. An agent may run these and report the exact
result; it must not mark a gate done when the command was not run.

- [x] Run a redacted credential scan on reviewed history and the working tree.
- [x] Exclude copied upstream/adapted CP-PLL models from the current source tree.
- [x] Resolve ngspice patch attribution and redistribution terms in the
  [third-party inventory](third-party-inventory.md).
- [x] Configure unprivileged pull-request CI and release qualification CI.
- [x] Document current supported behavior, installation, contribution steps, release scope, and
  known limitations (`tests/release/test_release_docs.py`, `tests/release/test_version_consistency.py`).
- [x] Build the wheel and sdist from a clean committed revision, inspect archive members, rebuild a
  wheel from the sdist and exercise both installed distributions outside the checkout
  (`tests/release/test_packages.py`, `tests/release/test_package_smoke.py`; stage `packages`).
- [x] Record package SHA-256 hashes and build/runtime identity (see the release evidence above).
- [x] Pass the full applicable regression with the exact node inventory and recorded skip reasons
  (stage `broad`, which requires `tests/compat/`).
- [x] Pass the compatibility tests (`tests/compat`): registry scan, frozen fixtures, additive
  output formats, CLI snapshot.
- [x] Pass the real-tool loop gate on every launcher (`tests/container/test_loop_gate.py`, stage
  `profiles`): correct model passes, wrong model reports `fix_model`, tampered spec reports
  `stop_human`.
- [x] Pass the Docker and Podman profile gates on the exact candidate revision (stage `profiles`,
  `run_physical=true`).
- [x] Check source archive, wheel, release notes, and repository contents for accidental generated
  artifacts. The extracted wheel and sdist (470 files) had no bytecode, environment files, private
  keys or local home paths.
- [x] Measure fresh public-runner storage, memory, native build time, and both launcher behavior on
  the standard `ubuntu-24.04` runner (the build wrappers record the samples).
  First rehearsal (2026-12-21, run on `a3c42cd`, `run_physical=false`): `packages` passed in 2
  minutes; `broad` ran out of disk after about 2 hours (11.4 GiB free at the start, about 20 MB at
  the end; memory was not a constraint). The release workflow now frees preinstalled runner
  software before the heavy stages, writes a disk trace and streams stage logs to files. Second
  rehearsal (run on `0f16fa0`): disk was no longer a constraint (37 GiB free after freeing, 26 GiB at
  the end; `broad` finished in 59 minutes) but 16 tests and 2 setup errors failed: 14 because the
  release `broad` job had no Rust runtime and no cosim worker installed (now built like the CI
  native job), 2 because a fixture file ignored by `.gitignore` was not committed (now tracked and
  guarded by a test). Third
  rehearsal (run on `18135cf`): `broad` took 54 minutes with 3873 passed and 6 failed; the 6 were
  container `simulate --project` tests that ran in the Python-only CI image without the native
  worker, now pinned to the explicit reference backend (`--cosim-backend python --event-engine
  python`). Fourth
  rehearsal (run on `e3a5cde`, `run_physical=false`): `packages` and `broad` passed (3879 passed, 212
  skipped, at least 20.8 GiB free). Fifth rehearsal (run on `e3a5cde`, `run_physical=true`):
  `packages`, `broad` and `profiles` passed (28 profile tests, about 40 minutes) but `validate`
  failed because 165 broad skips had no optional-skip rule. Tool-dependent tests now run on the
  runner, and only the inputs it cannot have are optional (ADR-047). Sixth rehearsal (run on
  `67cf649`): the tool install step worked and all 100 broad skips matched a rule, but `broad` had
  1 failure and 17 errors: two tests depended on the environment (`CARGO_TARGET_DIR` being set, and
  no shared library being selected on the host). Seventh rehearsal (run on `f65d36a`): 3994 passed
  and 1 failed; the environment test still found the library now installed under `/opt`, so it
  selects an absent library explicitly. Eighth rehearsal (run 50841871380 on `79d8ee1`,
  `run_physical=true`): all stages passed, including `validate`. `broad`: 3995 passed and 100
  optional skips in 49 minutes, at least 23 GiB disk free. `profiles`: 28 passed on Docker and
  Podman in 43 minutes, at least 30 GiB free. The runner had 7.7 GiB of memory. This is rehearsal
  evidence on `0.4.0`. The first qualification on the bump revision (run 50921055271 on `42c6baa`)
  failed in `broad` with 198 failures: the `amsforge-rust-runtime` and worker packages were still
  `0.4.0`, and the loader requires them to match the AMSForge version. They are now `1.0.0`.
  Full qualification on the bump revision (run 51037989990 on `021844a`, `run_physical=true`): all
  four stages passed, including `validate`. `packages` took about 1.5 minutes, `broad` about 2
  hours 5 minutes, `profiles` about 57 minutes and `validate` about 25 seconds. The
  released commit was qualified separately; see the release evidence above.
- [x] Pass clean-environment package, supported-example, and test workflows (stages `packages`,
  `broad` and `profiles` on fresh public runners).
- [x] Complete incremental review of all release-candidate changes and repeat the history and
  artifact-aware scans. Gitleaks 8.30.1 found no leaks in the public history (two commits), the wheel
  or the sdist.

## Owner actions

These need the owner. The agent prepares the procedure and records evidence only when the owner
supplies it.

- [x] Confirm the intended public refs and inspect their complete Git history. The public refs are
  `main` and the tag `1.0.0`, both at the released commit, with two commits of history.
- [x] Record owner approval to preserve author metadata on `main`.
- [x] Resolve historical CP-PLL copies for the intended public refs through adequate rights
  evidence or an initial source snapshot excluding affected history; see
  [the publication review](publication-review.md). The owner selected the snapshot built by
  `scripts/release/snapshot.py` and authorized making it public (2026-12-24): commit
  `a1dfd9791c5e3e946682e1041f8ea778304a715e` of `Nexplico-Ltd/AMSForge`. The development repository
  keeps its history privately as `AMSForge-dev`. The full qualification passed on the exact
  commit that is released.
- [x] Enable GitHub Private Vulnerability Reporting when the repository is public, verify it, and
  replace the pending notice in `SECURITY.md` with the confirmed route and supported-version policy
  (2026-12-24; see [the publication review](publication-review.md)).
- [x] Review the final candidate refs, artifact hashes, and qualification evidence; give explicit
  authorization for publication (2026-12-25).
- [x] Instruct the version bump to 1.0.0 (one commit; `tests/release/test_version_consistency.py`
  must pass afterwards). The full qualification (`run_physical=true`) must then pass on the bump
  revision; a rehearsal on the earlier revision is not publication evidence.
- [x] Publish only the reviewed `main` history, the `1.0.0` release notes, wheel, and sdist. No
  registry image or PyPI publication is in scope.
- [x] Run the configured public CI on the published revision and record the successful public
  workflow evidence.

### Deferred: required before any tool image is distributed

The owner deferred this item on 2026-12-25. Version 1.0.0 distributes no container image; users build
it themselves from the source repository. It was not completed for 1.0.0.

- [ ] Record actual third-party license evidence for the pinned tool image. Evidence: the license
  texts and image digest reviewed.

M4.1 is complete only after every required item is checked and all blocking
findings are resolved. For 1.0.0 every required item is checked; the deferred item above gates image
distribution, not this release.

Qualification independently collects the expected pytest node IDs before each
stage and compares that inventory with its JUnit results. Extra test selection
filters are rejected; only exact declared optional skip reasons are allowed.
The package stage installs the actual attached wheel and a wheel rebuilt from
the actual attached sdist into separate environments without host site packages.
Both are exercised outside the checkout, using the downloaded locked wheels.

Pull-request CI runs the fast compiler, IR, runtime, bridge, benchmark, and
documentation regression set on Python 3.11 and 3.12, and builds and inspects
the wheel and sdist. It does not run the broad suite or physical Docker/Podman
gates. The manual release-qualification workflow defaults to packages and broad
regression only. Set `run_physical=true` to add Docker and Podman profile
checks. CDR tests are excluded from every CI pytest stage with `-k "not cdr"`;
the CDR-specific verification package is also excluded from broad regression.
The `run_cdr` input and dedicated CDR jobs have been removed. Final validation
checks the three required stages when profiles are requested.
Broad regression defers its four profile image smoke cases to the required
profiles stage to avoid rebuilding the same profiles twice. CDR tests remain
available for local execution. CP-PLL is an optional external benchmark
under ADR-027, selected by `AMSFORGE_CP_PLL_SOURCE_DIR`. Only its named
source-dependent tests may skip when the external workspace is absent;
independent capacitor and native checks remain required.

## Local minimal-container evidence

The [candidate record](../acceptance/m41-minimal-container.md) identifies
`e3252c0a63e4978d55e38b339e73a94ab825661e`: all four profile workflows, twelve
CDR runs, six CP-PLL runs, native ABI, installed packages and credential scopes
have local evidence. Broad pytest passed 1937 tests with 25 skips; the
subsequently corrected host applicability policy documents every reason and
adds exact-scope regression tests. The skipped native/ref-generation cases
also passed in both pinned CI images. Earlier failures are separately retained.

These supporting results are historical and are not the evidence for the checked items above, which
rest on the qualification of the released commit.
