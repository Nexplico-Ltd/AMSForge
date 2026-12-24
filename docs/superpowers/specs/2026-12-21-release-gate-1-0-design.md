# 1.0.0 Release Gate: Making the First Public Release Verifiable

Date: 2026-12-21. Status: draft for owner approval.
Part 5 of the v1.0 work. Parts 1 to 4 (spec check ADR-043, loop contract ADR-044, agent skill
ADR-045, compatibility policy ADR-046) are merged.

## Intent

The owner decided that **1.0.0 is the first public release** of AMSForge. The M4.1 public-release
work (`docs/release/CHECKLIST.md`) was prepared for 0.4.0, which was never published, and most of
its publication items are still open. 1.0.0 therefore has to carry both the M4.1 publication gates
and the v1.0 promise: an AI agent can drive the pure-analog loop (analyze, compile, simulate,
check) with real tools, and the interfaces named in `docs/COMPATIBILITY.md` are stable.

The repository already has the machinery: staged qualification (`scripts/release/gates.json`,
`qualification.py`: `packages`, `broad`, `profiles`), package build and install checks, release
CI, a checklist, publication-review and third-party records. This work retargets it to 1.0.0 and
adds the one missing piece of evidence: a real-tool run of the whole loop. Approach A of the
brainstorm (chosen by the owner): reuse the machinery, add a v1.0 stage, keep human-only items
visible.

## Goals

- Retarget the release documents (`docs/releases/0.4.0.md`, `docs/release/CHECKLIST.md`,
  `docs/INSTALLATION.md`, README) to 1.0.0 and state the scope accurately: stable pure-analog loop
  and stable interfaces per the registry; everything else provisional.
- Add a gate stage, `loop`, to `gates.json`, `qualification.py` expectations and
  `release-qualification.yml`: inside the pinned container profile, run the real loop on the
  repository's gain fixture with the real `openvaf` and `ngspice`, through the packaged
  `amsforge-harness` helper, and require that the spec check passes, a deliberately wrong model is
  reported `fix_model`, and a tampered spec is reported `stop_human`. The stage's evidence is
  recorded like the other stages (node-ID inventory, JUnit, hashes).
- Make `tests/compat` a named required part of the `broad` stage and of pull-request CI, so a
  compatibility regression blocks a release.
- A version-consistency test: `pyproject.toml`, `amsforge.__version__`, the release notes file
  name, the checklist, the installation guide and the package-smoke expectations agree on one
  version.
- Split the checklist into **agent-verifiable gates** (each names the command or test that proves
  it) and **owner actions** (listed with who must do them and what evidence to record).
- Release notes for 1.0.0 with the stability promise, the supported environment, the known
  limitations and the provisional list, copied or linked from `docs/COMPATIBILITY.md`.

## Non-goals

- Performing the owner actions: rights evidence for historical CP-PLL copies, third-party license
  evidence for the tool image, enabling GitHub private vulnerability reporting, changing
  repository visibility, running the physical Docker/Podman gates on the owner's runners, the
  final publication authorization, and publishing.
- Bumping the version in the working tree before the gates pass (see Version handling).
- PyPI publication, prebuilt registry images, new platforms, new language features.
- A readiness-report tool (brainstorm approach B); it can be added later once the checklist format
  has settled.
- Changing the versions of the separate `amsforge-rust-runtime` distribution, the cosim worker or
  any wire protocol; they are provisional artifacts under the compatibility policy.

## Anti-goals

- Claiming a gate passed without its evidence, or marking a checklist item done on the agent's
  say-so when only the owner can confirm it.
- Weakening a qualification rule (exact node inventory, declared optional skips) to get a stage
  to pass.
- A public claim broader than the registry's stable tier.

## Constraints

- English docs, comments, commit messages; two-line license header on new `.py` files.
- No change to semantics, CLI behavior, schemas or fixtures: this work is documentation, release
  tooling and tests. Frozen fixtures are not touched.
- The `loop` stage must run only where the container tools exist; locally without them its tests
  skip with a stated reason, and the qualification rules treat a skip there as a failure only in
  the stage run with `AMSFORGE_REQUIRE_CONTAINER=1`, as the existing stages do.
- No new runtime dependency.

## Approaches considered

- **A. Retarget the machinery and add a `loop` stage (chosen).** Smallest change; reuses evidence
  handling; gives the real-tool proof the 1.0 promise needs.
- B. A, plus a readiness script that parses the checklist and reports pass/blocked. More
  tooling; needs a structured checklist first. Deferred.
- C. Documentation only. Leaves the central 1.0 promise without evidence.

## Design

### Scope statement of 1.0.0 (my calls)

Stable: the pure-analog verification loop and the registry's stable rows. Provisional: everything
else listed provisional in `docs/COMPATIBILITY.md`, including mixed-signal, cosim, native and
performance features, which remain shipped but carry no compatibility promise. Release notes say
so in the first screen, and keep the 0.4.0 known limitations (not all of Verilog-AMS; unsupported
constructs fail explicitly; the CDR scope).

### Version handling

The working tree stays at `0.4.0` until every agent-verifiable gate has passed on the candidate
and the owner instructs the bump. The bump is one commit that changes `pyproject.toml`,
`amsforge.__version__`, the release notes, README and installation references and the tests that
assert the version; the version-consistency test is written first and, before the bump, asserts
the current version, so the bump commit changes exactly the places it lists. Documents describing
the unreleased state say "1.0.0 candidate" and never "released". The `amsforge-rust-runtime`
distribution and the cosim worker keep their own versions unless a release test forces lockstep;
the builder checks `tests/release` and rules.

### The `loop` stage

- Tests live in `tests/release/test_loop_gate.py` (or a path the builder chooses under
  `tests/container`), reuse the container helpers of `tests/integration/test_container_simulate.py`
  and the gain fixture (`V(b) <+ 2*V(a)` driven by a PULSE deck), and exercise the installed
  package, not the checkout: install the built wheel in the container, install the skill with
  `amsforge skill install`, run `harness.py init` and `stage analyze|compile|simulate|check`.
- Cases: the correct model passes `check` and the helper returns `done`; a model with the wrong
  gain returns `fix_model` with a failing requirement; modifying the spec after `init` returns
  `stop_human` with `HAR-LOCK`; the envelope of every stage validates against loop contract 1.0.
- Qualification: the stage is declared in `gates.json` with `required_node_prefixes`, environment
  flags like `profiles`, and no optional skips. `release-qualification.yml` runs it when
  `run_physical=true`, and final validation requires it in that case.

### Checklist and notes

`docs/release/CHECKLIST.md` becomes two sections. *Agent-verifiable gates*: build and inspect
wheel and sdist, clean-environment install and supported example, full regression with exact
inventory, `tests/compat`, the `loop` stage, profile gates, version consistency, release-docs
consistency, scan for accidental build artifacts. *Owner actions*: each existing open M4.1 item
that needs a human (history rights, tool-image license evidence, private vulnerability reporting,
repository visibility, final authorization, public CI on the published revision), with the
evidence to record. Existing completed items keep their evidence.

### Documentation and decisions

ADR-047 records the decision (1.0.0 is the first public release; gates; what is provisional).
ROADMAP v1.0 status and `docs/DEVELOPMENT_HANDOFF.md` are updated. `tests/release/test_release_docs.py`
and `tests/docs` gain checks that the release notes and checklist name 1.0.0, mention the
provisional list, and no document claims the release happened.

## Risks and open items for the builder

- Where `ngspice` and `openvaf` run (inside the profile container) and how the wheel reaches it;
  follow the existing container test helpers rather than a new mechanism.
- `tests/release` tests that pin `0.4.0` (package smoke, packages, docs) will need the version
  consistency approach; do not loosen them, make them read the single version.
- The physical profile gates cannot run locally; the builder must not claim them passed. Local
  verification is the non-container tests plus a dry run of qualification validation on fixtures.
- Whether the Rust runtime distribution test forces lockstep versioning.

## Left to the builder

File layout of the new test, the exact `gates.json` entry, the checklist wording and the release
notes text, within the constraints above.
