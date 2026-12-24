# 1.0.0 Release Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Retarget the M4.1 release machinery to a first public release of 1.0.0, add a real-tool loop gate and make the compatibility tests a required gate, without bumping the version.

**Architecture:** Documents (release notes, checklist, installation guide) name the target version `1.0.0` and describe the build as a candidate; a consistency test ties the package version, the target version and the candidate wording together so the later bump commit is mechanical. A stdlib driver script runs the packaged harness loop inside the pinned container profile; a host test runs it as part of the existing `profiles` stage (no new CI job). `tests/compat` becomes a named required prefix of the `broad` stage and part of the pull-request fast set.

**Tech Stack:** Python 3.11 stdlib, pytest, existing `scripts/release` qualification and GitHub workflows, Docker/Podman helpers in `tests/integration`.

**Spec:** `docs/superpowers/specs/2026-12-21-release-gate-1-0-design.md`

## Global Constraints

- English docs, comments, commit messages; two-line license header on new `.py` files.
- Do NOT change `__version__` or `pyproject.toml` version: the package stays `0.4.0`; documents say "1.0.0 candidate" and never "released". The bump is a later commit on the owner's instruction.
- Never weaken a qualification rule (exact node inventory, optional-skip reasons) or loosen a release test; update expectations only to the new, stricter shape.
- No change to semantics, CLI behavior, schemas or frozen fixtures; no `src/` change except none needed.
- Physical Docker/Podman gates and public CI cannot be claimed passed; report only what ran.
- Work on a branch, not `main`; `docs/superpowers/` is gitignored (`git add -f`). Run tests with `PYTHONPATH=src:. python3 -m pytest`.
- Known failures that also fail on `main`: `tests/frontend/test_parser_tables.py::test_staleness_the_shipped_tables_match_the_grammar`, `tests/verification/test_evidence.py::test_non_cdr_artifacts_unchanged`.
- The separate `amsforge-rust-runtime` distribution and cosim worker versions are not changed.

## Review Focus

- After the later bump (simulated in a temp copy by changing the version in `pyproject.toml` and `__init__`), the version-consistency test still passes once the candidate wording is removed, and fails when the three places disagree.
- A document that says the release already happened ("released", "published") fails the docs test; "candidate" wording is required while the package version differs from the target.
- The `profiles` stage definition in `gates.json`, the workflow command and the contract tests must agree on the new test file; a mismatch must fail `test_ci_contract.py`.
- The loop driver must fail (non-zero, named scenario) when a scenario's expected `next` action differs, and the host test must not turn a missing launcher into a pass when `AMSFORGE_REQUIRE_CONTAINER=1`.
- `tests/compat` missing from a `broad` run (for example deleted or deselected) must fail qualification validation.

---

### Task 1: Version consistency and retargeted release documents

**Files:**
- Create: `tests/release/test_version_consistency.py`
- Rename + rewrite: `docs/releases/0.4.0.md` to `docs/releases/1.0.0.md` (`git mv`)
- Modify: `docs/release/CHECKLIST.md`, `docs/INSTALLATION.md`, `README.md`, `CONTRIBUTING.md`, `tests/release/test_release_docs.py`

**Interfaces:**
- Produces: the checklist line ``Release version: `1.0.0` `` as the single place that names the target version; `docs/releases/<target>.md` must exist.

- [ ] **Step 1: Write the failing test** `tests/release/test_version_consistency.py`:
  - `test_package_version_sources_agree`: `pyproject.toml` `version` (via `tomllib`) equals `amsforge.__version__`.
  - `test_release_notes_exist_for_the_target_version`: target parsed from `docs/release/CHECKLIST.md` (regex ``Release version: `([0-9.]+)` ``) is `1.0.0` and `docs/releases/1.0.0.md` exists.
  - `test_candidate_wording_while_the_package_is_behind`: if package version != target, `docs/releases/1.0.0.md` and `docs/INSTALLATION.md` contain `1.0.0 candidate` and no document of the set {release notes, installation, checklist, README} matches `(?i)\bhas been (publicly )?released\b|\bwas published\b`; if equal, the notes must not contain `candidate`.
  - `test_installation_names_the_target_version_artifacts`: `docs/INSTALLATION.md` contains `amsforge-1.0.0-py3-none-any.whl` and no `amsforge-0.4.0-py3-none-any.whl`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/release/test_version_consistency.py -q`. Expected: FAIL (target still 0.4.0).
- [ ] **Step 3: Rewrite the documents.**
  - `docs/releases/1.0.0.md`: status "1.0.0 candidate; not released". First screen states the scope: the pure-analog verification loop (analyze, compile, simulate, check, the harness skill) and the registry's stable rows are stable and follow `docs/COMPATIBILITY.md`; mixed-signal, cosim, native/Rust and performance features ship but are provisional. Keep the 0.4.0 known limitations (not all Verilog-AMS, unsupported constructs fail explicitly, noise-free CDR at 4096 UI, optional CP-PLL benchmark) and the artifact and environment statements (wheel and sdist attached to a GitHub release, no PyPI, no registry images, Linux, Python 3.11+, ngspice 44.2, OpenVAF 23.5.0). Link `COMPATIBILITY.md`, `LOOP_CONTRACT.md`, `AGENT_SKILL.md`.
  - `CHECKLIST.md`: release version `1.0.0`; two sections. **Agent-verifiable gates** (each line names the command or test: wheel and sdist build and inspection; clean-environment install and supported example; full regression with exact node inventory; `tests/compat`; the loop gate in the `profiles` stage; Docker/Podman profile gates on the exact candidate; version consistency; release-docs consistency; no generated artifacts in archives). **Owner actions** (every existing open M4.1 item that needs a human, with the evidence to record: history rights for historical CP-PLL copies, tool-image license evidence, private vulnerability reporting enabled and verified, repository visibility, final candidate review and authorization, public CI on the published revision, the version bump instruction). Keep every already-checked item and its evidence.
  - Update `INSTALLATION.md`, `README.md`, `CONTRIBUTING.md` references to the wheel name and version; do not touch references that describe the separate Rust runtime distribution `0.4.0`.
  - Update `tests/release/test_release_docs.py` to read `docs/releases/1.0.0.md`, assert `1.0.0` instead of `0.4.0`, keep every other assertion.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/release/test_version_consistency.py tests/release/test_release_docs.py tests/docs -q`. Expected: PASS.
- [ ] **Step 5: Simulate the bump in a temp copy** (copy `pyproject.toml`, `src/amsforge/__init__.py` and the docs into a tmp tree with the version set to 1.0.0 and the word `candidate` removed from the notes) and assert with a unit test in the same file (`test_after_the_bump_the_same_checks_pass`, using a helper that takes a root path) that the checks pass; and that a mismatched `pyproject` makes `test_package_version_sources_agree` logic fail. Expected: PASS.
- [ ] **Step 6: Commit** `git add docs README.md CONTRIBUTING.md tests/release && git commit -m "docs: retarget the release documents to the 1.0.0 candidate"`.

### Task 2: Compatibility tests as a required gate

**Files:**
- Modify: `scripts/release/gates.json`, `.github/workflows/ci.yml`, `tests/release/test_ci_contract.py`, `tests/release/test_qualification.py`

**Interfaces:**
- Produces: `gates.json` stage `broad` with `"tests/compat/"` in `required_node_prefixes`; PR fast set includes `tests/compat`.

- [ ] **Step 1: Write the failing tests.**
  - In `test_ci_contract.py`: `test_pr_fast_set_runs_the_compatibility_tests` (the `ci.yml` pytest command lists `tests/compat`) and `test_broad_stage_requires_the_compatibility_tests` (`gates.json` stage `broad` has the prefix `tests/compat/`).
  - In `test_qualification.py`: `test_validation_fails_when_compatibility_tests_are_not_executed`: build reports as the existing tests do, drop every `tests/compat/` node from the `broad` executed and collected lists, expect `ValueError` matching `required test prefix was not collected in broad` (reuse the existing fixtures and wording of the neighbouring test).
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/release/test_ci_contract.py tests/release/test_qualification.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement**: add `tests/compat` to the `ci.yml` fast set; add the prefix to `broad` in `gates.json`. If the validator treats `required_node_prefixes` as "any of" rather than "each of", read `qualification.py` and make the validator ledger-ruled consistent with the neighbouring behavior; do not rewrite it unless the new test cannot pass otherwise.
- [ ] **Step 4: Run** the Step 2 command plus `tests/release/test_runner_measure.py`. Expected: PASS.
- [ ] **Step 5: Commit** `git add scripts .github tests/release && git commit -m "ci: require the compatibility tests in pull requests and the broad gate"`.

### Task 3: The real-tool loop gate

**Files:**
- Create: `tests/container/loop_gate_driver.py` (stdlib, runs inside the container), `tests/container/test_loop_gate.py` (host side)
- Modify: `scripts/release/gates.json` (stage `profiles`), `.github/workflows/release-qualification.yml` (profiles run command), `tests/release/test_ci_contract.py`

**Interfaces:**
- Driver CLI: `python loop_gate_driver.py --workspace /workspace --out /artifacts/loop-gate.json`; writes a JSON object `{"scenarios": [{"name", "expected_next", "actual_next", "ok", "detail"}], "ok": bool}`; exit 0 only if every scenario is `ok`. Scenarios: `correct-model` (all four stages `proceed`/`done`, `check` passes), `wrong-gain-model` (model `V(b) <+ 3*V(a)`: `check` stage returns `fix_model`), `spec-tamper` (spec edited after `init`: next stage returns `stop_human` and a `HAR-LOCK` diagnostic), `envelopes-valid` (each stage's envelope has the loop contract 1.0 keys).
- CI load rule: the loop gate adds no job and runs only in the manual `profiles` stage. It uses ONLY the `amsforge-ci` profile image (never `amsforge-dev`) and the revision-tagged image name that `tests/integration/test_container_simulate.py` already builds (`localhost/amsforge-m1.4:<profile>-<revision12>`); if that image already exists it is reused without a rebuild, otherwise it is built once with the same `build_command`. A second image build per launcher is a defect; a test asserts the loop gate module requests no profile other than `amsforge-ci`.
- Host test: `test_loop_gate[<launcher>]` runs the driver in the `amsforge-ci` profile image (reuse the `launchers` logic and the image naming and `run_container` pattern of `tests/integration/test_container_simulate.py`: image entrypoint overridden with the venv Python, workspace mounted read-only, `/artifacts` writable), reads `loop-gate.json` and asserts each scenario `ok`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/container/test_loop_gate.py`: `test_loop_gate_scenarios_pass_in_each_profile_container` (as above; skips like the neighbouring container tests when no launcher, fails when `AMSFORGE_REQUIRE_CONTAINER=1` and one is missing), and `test_driver_lists_its_scenarios` (imports the driver, asserts the four scenario names, runs on the host without containers).
  - In `test_ci_contract.py`: `test_profiles_stage_includes_the_loop_gate`: the `profiles` command in `gates.json`, its `required_node_prefixes` (`tests/container/test_loop_gate.py::`) and the workflow's profiles run command all name `tests/container/test_loop_gate.py`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/container/test_loop_gate.py tests/release/test_ci_contract.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement the driver.** Inside a temp directory: `amsforge skill install --dest DIR`; create the spec (the gain `MEETS` requirement shape from `tests/spec_check/test_end_to_end.py`, written to the human area), copy `tests/integration/fixtures/gain_tran.cir` as the deck, write the models; call the installed `harness.py` `init` and `stage analyze|compile|simulate|check` with `--model` and parse its JSON. Scenario results as in Interfaces; exceptions become failed scenarios with `detail`, never an unhandled traceback.
- [ ] **Step 4: Implement the host test and wiring**: add the test file to the `profiles` command, `required_node_prefixes` and the workflow's profiles run command.
- [ ] **Step 5: Run** the Step 2 command. Expected: PASS with the container test skipped or run depending on local launchers. If Docker is available locally, run `PYTHONPATH=src:. python3 -m pytest tests/container/test_loop_gate.py -q` and report exactly whether it ran and passed; if the image build is not practical here, say it was not run.
- [ ] **Step 6: Commit** `git add tests scripts .github && git commit -m "test: add the real-tool loop gate to the profiles stage"`.

### Task 4: ADR-047, roadmap and consistency checks

**Files:**
- Modify: `docs/DECISIONS.md`, `docs/ROADMAP.md`, `docs/DEVELOPMENT_HANDOFF.md`, `tests/docs/test_compatibility_contract.py` (or a new `tests/docs/test_release_gate_contract.py`)

- [ ] **Step 1: Write the failing test** `tests/docs/test_release_gate_contract.py`: `## ADR-047 ---` exists and mentions `1.0.0`, `loop` and `COMPATIBILITY.md`; the ROADMAP v1.0 section says the release gate is prepared and the 1.0.0 owner actions remain, and still has no claim of publication; `docs/release/CHECKLIST.md` has both headings `## Agent-verifiable gates` and `## Owner actions`; `DEVELOPMENT_HANDOFF.md` names `docs/releases/1.0.0.md`.
- [ ] **Step 2: Run** the new test. Expected: FAIL.
- [ ] **Step 3: Write** ADR-047 (decision: 1.0.0 is the first public release; gates; loop gate inside `profiles`; version bump deferred; rejected: separate 0.4.0 release first, readiness script, documents only; consequences: owner actions remain human, physical gates unrun locally), the ROADMAP status line, and the handoff note.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/docs tests/release/test_version_consistency.py tests/release/test_release_docs.py tests/compat -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git add docs tests && git commit -m "docs: record ADR-047 and the 1.0.0 release gate state"`.

## Closing checks (after Task 4, before the final review)

- Full regression in the background with output redirected: `PYTHONPATH=src:. python3 -m pytest tests -q --ignore=tests/integration --ignore=tests/performance --ignore=tests/container > <workspace>/full.log 2>&1`. Expected: only the two known failures.
- `PYTHONPATH=src:. python3 -m pytest tests/release -q`. Expected: PASS.
- `git diff main...HEAD -- src pyproject.toml` is empty (the version is not bumped).
