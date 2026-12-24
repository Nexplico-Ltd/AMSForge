# M4.1 Public Release Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare a reviewed GitHub source release with installable `0.4.0` wheel/sdist artifacts and revision-bound public CI qualification.

**Architecture:** Extend existing setuptools packaging, pytest suites, and pinned Docker/Podman profiles. Small release helpers inspect distributions and summarize qualification without changing product semantics. Publication remains a separately authorized action after a concrete candidate is ready.

**Tech Stack:** Python >=3.11, setuptools 80.9.0, existing requirements.lock, pytest 8.4.2, Git, GitHub Actions, Docker, Podman, existing ngspice/OpenVAF profiles.

**Spec:** `docs/superpowers/specs/2026-10-04-m41-public-release-readiness-design.md` (approved by the user).

## Global Constraints

- Initial distribution: GitHub source publication with wheel and sdist attached to the release; pinned container build instructions; no PyPI or container registry publication.
- Initial version: `0.4.0`; Python floor: `>=3.11`.
- Ordinary checks on PRs; complete qualification on release candidates and the published revision.
- Heavy gates execute sequentially; native builds retain the existing two-job limit.
- Preserve compiler/runtime semantics, IR schemas, reference bytes, and numerical budgets.
- Required physical gates cannot skip; optional legacy/host skips need an explicit disposition.
- Qualify clean committed source; packages and evidence must identify the exact candidate revision.
- Keep secrets and confidential excerpts out of tracked review records and public logs.
- Do not publish, push refs, change visibility, revoke credentials, or rewrite history without separate authorization.
- Project documents, comments, configurations, and commit messages are English.

## Review Focus

- Deleted credentials or restricted material in historical refs: Task 1 reviews reachable history, not just current files.
- A passing installation that imports the checkout: Task 2 exercises packages outside the checkout with isolated Python.
- A container gate reported as passing after required tests skip: Task 4 rejects required skips and missing collected tests.
- Evidence combined from different revisions or incomplete commands: Task 4 requires one revision and complete stage coverage.
- Fork PR code gaining release privileges or reaching a privileged runner: Task 5 checks trigger, permissions, and runner boundaries.

## File Structure and Dependencies

| Files | Responsibility |
| --- | --- |
| `docs/release/publication-review.md`, `docs/release/third-party-inventory.md` | Actual review scope, provenance, findings and dispositions |
| `pyproject.toml`, `src/amsforge/__init__.py`, `MANIFEST.in` | Version and explicit distribution contents |
| `scripts/release/package_check.py`, `scripts/release/package_smoke.py` | Archive checks and isolated installed CLI exercise |
| `tests/release/test_packages.py`, `tests/release/test_package_smoke.py` | Distribution and installed behavior contracts |
| `docs/INSTALLATION.md`, `SECURITY.md`, `docs/releases/0.4.0.md`, `docs/release/CHECKLIST.md` | User installation, private reporting, release scope and gates |
| `scripts/release/qualification.py`, `scripts/release/gates.json` | Revision-bound qualification stages and required/optional applicability |
| `tests/release/test_qualification.py`, `tests/release/test_ci_contract.py` | Gate enforcement and CI boundaries |
| `.github/workflows/ci.yml`, `.github/workflows/release-qualification.yml` | Ordinary public checks and complete qualification |
| `docs/acceptance/m41-release-readiness.md` | Measured candidate/publication status and linked evidence |

Task order: 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7. This is one release workflow,
not independent product subsystems. Tasks 1 and 3 contain owner inputs; carry
unaffected work forward while resolving them. An unresolved release blocker
does not prevent preparing a reviewable candidate.

## Approved Minimal Container Migration

The owner approved the written minimal-container design on 2026-10-04.
Execute `docs/superpowers/plans/2026-10-04-m41-minimal-container.md` before
completing Task 5 or qualifying the Task 6 release candidate. It replaces the
new required profiles with direct, locked native tool builds and adds final
image and cold-build capacity gates. Existing local packaging/qualification
work remains valid within its measured scope; pending CI configuration must
be adapted to the new build sequence. This amendment does not waive rights,
private reporting, physical acceptance or public qualification requirements.
The execution method remains inline, as previously selected by the owner.

## Execution Preparation

- [ ] Read the spec, AGENTS.md, README, PRD, ARCHITECTURE, DECISIONS, ROADMAP, and relevant container guides; inspect existing tests before behavior changes.
- [ ] Apply `superpowers:using-git-worktrees` at execution time to obtain an isolated branch. Preserve the approved spec and this plan in that checkout.
- [ ] Give the user the project-required Goal / Relevant requirement / Files likely affected / Tests to add/update / Risks summary before coding.
- [ ] Capture baseline revision, Python/tool availability, disk space and Docker/Podman availability. Run the existing focused docs/container-contract/supervisor baseline; record actual results, not historical claims.

### Task 1: Record Publication and Redistribution Review

**Files:** Create `docs/release/publication-review.md`, `docs/release/third-party-inventory.md`.

**Interfaces:** Consumes intended publication refs and Git objects. Produces
review records containing reviewed revision/ref inventory, methods, reviewer,
findings, remediation and unresolved blockers. Later tasks read those records;
an unresolved blocker forbids publication, not preparation.

- [ ] Inventory `git for-each-ref`, `git rev-list --objects --all`, current tracked files, commit messages/author metadata, and referenced archives/submodules. Record intended publication refs explicitly; do not scan only HEAD or assume every local ref should be pushed.
- [ ] Perform credential, confidential-content, personal-information and publication-rights review of the selected reachable history and current content. Use a verified, version-recorded secret scanner plus manual inspection. Before obtaining the scanner, verify its official installation documentation and immutable download identity; log version and redacted scan results. Inspect historical/deleted content and binary/archive payloads; do not print raw findings into user-visible logs.
- [ ] Inventory dependencies, benchmark imports/data, archived references, native patches, OpenVAF/ngspice, and base-image tools/PDKs. Obtain applicable upstream licenses and preserve attribution evidence. Record component origin/version/license, modifications, inclusion in each distributed artifact, and redistribution disposition. Treat unresolved rights for affected release content as blockers.
- [ ] Ask the owner only for facts that inspection cannot establish, including rights confirmation and disposition of real findings. Prepare remediation proposals; perform authorized reversible fixes and re-review them. Keep unapproved destructive/external actions pending.
- [ ] Read both records for scope completeness and redaction. Verify no finding is described as resolved without evidence and normal author attribution has a disposition. Record the reviewed commit/ref coverage precisely; later commits need an incremental review.
- [ ] Commit only the review records with `docs: record M4.1 publication and third-party review`. If blockers remain, say so explicitly in both records.

### Task 2: Produce and Exercise Versioned Distributions

**Files:** Modify `pyproject.toml`, `src/amsforge/__init__.py`; create `MANIFEST.in`, `scripts/release/package_check.py`, `scripts/release/package_smoke.py`, `tests/release/test_packages.py`, `tests/release/test_package_smoke.py`.

**Interfaces:**
- `inspect_distributions(wheel: Path, sdist: Path, *, version: str) -> dict` in `package_check.py`: validates members/metadata and returns filenames, version, SHA-256 and member inventories; invalid content raises `ValueError`.
- `smoke_installed(python: Path, workspace: Path, *, version: str) -> dict` in `package_smoke.py`: invokes the installed CLI outside the source tree, verifies import location/version and outputs, returning evidence; any failed command/assertion produces nonzero CLI exit.
- Both helpers have explicit CLI path arguments, JSON evidence output paths, and no publication side effects.

- [ ] Write `test_version_and_required_package_members`, `test_distribution_rejects_local_state_and_native_outputs`, and `test_sdist_rebuild_is_installable`. Assert `0.4.0`, Python >=3.11 metadata, grammar presence, LICENSE/NOTICE, wheel runtime-only scope, and an explicit sdist policy: `src/`, pyproject, README, LICENSE, NOTICE, MANIFEST, requirements.lock. Permit only packaging-generated metadata in addition; repository tests/benchmarks/containers use the source archive. Include synthetic `.env`, `.codex`, build output and compiled library members to prove rejection.
- [ ] Write `test_installed_smoke_is_independent_of_checkout`: isolated interpreter, no editable install/PYTHONPATH, module path within the target venv, version `0.4.0`; analyze/compile/event simulate a self-contained portless model. Use the existing independent-initials semantics (`x=3`, `y=4`), validate state and exact artifact names, and compare repeat IR/events/assignments. Add a wrong-version and missing-grammar failure case.
- [ ] Run `PYTHONPATH=src:. python -m pytest tests/release/test_packages.py tests/release/test_package_smoke.py -q`; confirm intended contract failures before implementation.
- [ ] Implement helpers and version/manifest changes. Build with locked setuptools via `setuptools.build_meta.build_sdist` and `build_wheel` in a fresh venv; avoid adding a new build frontend dependency. Add explicit license inclusion. Unpack sdist safely, rebuild wheel from it, install each wheel in its own fresh venv with lark 1.3.1, and exercise the installed CLI with `python -I`. Ensure helper location/cwd cannot influence application imports.
- [ ] Re-run focused tests and `tests/docs tests/container/test_container_contract.py`; build and inspect actual distributions from a clean committed candidate in later qualification. Store generated packages/evidence under ignored artifacts, never commit them.
- [ ] Commit with `build: prepare version 0.4.0 distributions and installation checks`.

### Task 3: Document Installation, Reporting and Release Scope

**Files:** Create `docs/INSTALLATION.md`, `SECURITY.md`, `docs/releases/0.4.0.md`, `docs/release/CHECKLIST.md`, `tests/release/test_release_docs.py`; modify README, CONTRIBUTING, `docs/DEVELOPMENT_HANDOFF.md`.

**Interfaces:** Documentation uses Task 2's package checks and self-contained example.
The security contact must be confirmed by the owner. No invented contact,
enabled service, release download URL, or response-time promise is allowed.

- [ ] Request the private security reporting channel early through the asynchronous input tool; continue independent documentation while waiting. If GitHub private vulnerability reporting is selected, distinguish proposed setup from confirmed enabled status.
- [ ] Write `test_release_docs_match_distribution_and_supported_scope`: version `0.4.0`, wheel/source archive distinction, Python >=3.11, isolated example commands, fixed noise-free 4096 UI limits, unsupported cases, confirmed reporting route, and resolvable local documentation links. Assert candidate readiness does not claim completed public CI.
- [ ] Run `PYTHONPATH=src:. python -m pytest tests/release/test_release_docs.py -q`; confirm the missing-document failure.
- [ ] Write installation steps for release wheel and source checkout, lock-based contributor setup, the Task 2 example, tests and pinned container builds. Update contributor guidance and release notes with actual supported behavior and known limitations. Separate package release version from IR schema versions and historical acceptance revisions.
- [ ] Write the release checklist with review dispositions, clean builds/checksums, complete qualification, final owner authorization, and post-visibility public CI. Add the confirmed reporting policy; if contact remains pending, leave that specific task unchecked and report the blocker rather than committing a fictitious final SECURITY policy.
- [ ] Execute the documented example in the clean installed environment, run `PYTHONPATH=src:. python -m pytest tests/release/test_release_docs.py tests/docs -q`, then commit with `docs: add installation security and 0.4.0 release guidance`.

### Task 4: Enforce Complete Revision-Bound Qualification

**Files:** Create `scripts/release/qualification.py`, `scripts/release/gates.json`, `tests/release/test_qualification.py`; adjust `tests/container/test_container_smoke.py` only if required to make launcher enforcement explicit.

**Interfaces:**
- `validate_qualification(reports: list[dict], *, revision: str, gates: dict) -> dict` validates complete stage coverage, same revision, failures and skip dispositions.
- `gates.json` schema `1.0` lists exact stage IDs, commands, required test node IDs/prefixes, environment flags, and optional skips with reason. Required stages: `packages`, `broad`, `cp-pll`, `cdr-docker`, `cdr-podman`, `profiles`.
- JSON stage reports contain schema_version, stage_id, revision, commands/exit codes, environment identities, collected/executed/skipped node IDs and reasons, and evidence hashes. Overall status is `passed` or `failed`; publication state is tracked separately.

- [ ] Write `test_required_skip_fails`, `test_missing_collected_gate_fails`, `test_mixed_revision_fails`, `test_incomplete_or_failed_stage_fails`, and `test_optional_skip_requires_declared_reason`. Build compact synthetic reports; each named invalid case must fail and a complete same-revision inventory must pass.
- [ ] Run `PYTHONPATH=src:. python -m pytest tests/release/test_qualification.py -q`; confirm intended failures.
- [ ] Implement reporting/validation using stdlib JSON, subprocess, hashlib and pytest JUnit XML. Never turn unavailable mandatory engines/tools into acceptance. Preserve failures, collect evidence even after errors, and reject empty or truncated test reports. Check clean committed source before starting; reject stage revision mismatches.
- [ ] Define `broad` as `pytest tests -q --ignore=tests/integration/test_container_cp_pll_closed_loop.py --ignore=tests/integration/test_cdr_physical.py` with the existing required container flags set to `1`: AMSFORGE_REQUIRE_CONTAINER, AMSFORGE_REQUIRE_CP_PLL_CONTAINERS, AMSFORGE_REQUIRE_COSIM_CONTAINERS, AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS. Review every actual skip and enumerate only optional legacy/host cases in the policy. Required smoke launcher skips fail even where existing tests do not consult these flags.
- [ ] Define `cp-pll` as the entire `tests/integration/test_container_cp_pll_closed_loop.py` with its required flag. Define each CDR stage as installed pinned-container execution of `tests/integration/test_cdr_physical.py`, setting AMSFORGE_REQUIRE_NGSPICE_COSIM=1 and retaining pytest base directories and measurements. Require both launcher runs, nominal repeats and refinement; compare nominal observation hashes across launchers.
- [ ] Define `profiles` as installed public env/analyze/IR compile/backend compile/full nominal simulate/verify/text report/Markdown report in both profiles under both launchers. Use read-only mounts/root, network none, bounded executable tmpfs, pinned build args and native source. Reuse docker export/user conventions; retain dependency/version/import checks and env manifests. Require the four profile workflows and match nominal observations.
- [ ] Make fresh-build smoke timeouts consistent with native build needs instead of assuming the existing 60-second cached build. Use explicit bounded build/run budgets based on existing helper limits; record timeout failures. Retain native `-j2` and run heavy stages sequentially.
- [ ] Run focused qualification and affected smoke contract tests; commit with `ci: enforce complete revision-bound release qualification`.

### Task 5: Configure Public CI and Measure Runner Capacity

**Files:** Create `.github/workflows/ci.yml`, `.github/workflows/release-qualification.yml`, `tests/release/test_ci_contract.py`; modify container/release guides with actual runner evidence.

**Interfaces:** Workflows consume Task 2 scripts and Task 4 gates/reports. Ordinary
CI uses PR/push triggers; full qualification is manually dispatched on a
reviewed candidate or published default-branch SHA. Read-only repository token;
no automatic publishing permissions or release secrets.

- [ ] Write `test_pr_workflow_is_unprivileged`, `test_full_workflow_uses_exact_revision_and_all_stages`, and `test_heavy_gates_are_sequential`. Parse YAML using existing PyYAML. Assert no pull_request_target, no privileged/self-hosted runner for fork code, read-only contents permission, immutable action revisions, Python floor/qualified-version coverage, explicit heavy-job ordering, and complete expected stage IDs.
- [ ] Run `PYTHONPATH=src:. python -m pytest tests/release/test_ci_contract.py -q`; confirm missing-workflow failure.
- [ ] Verify current official GitHub Actions runner/action documentation before choosing the Linux runner label or action SHAs. Pin checkout, Python setup and artifact upload actions to verified full commit SHAs with explanatory release comments. Configure ordinary checks for Python 3.11 and qualified 3.12, host-applicable tests, docs, actual distributions and isolated smoke. Explicitly list native/container exclusions and ensure Task 4 owns them.
- [ ] Measure free disk/RAM, elapsed build time, pinned base-image pull, and Docker/Podman operation on a fresh prospective qualification runner. Do not authorize a paid service or provision external infrastructure implicitly. Record capacity; if unsuitable, prepare a concrete isolated runner proposal and request the necessary owner decision while finishing unaffected work.
- [ ] Configure the full workflow to check out the exact selected SHA, export a clean tracked context, execute all Task 4 stages sequentially, and validate their union. Upload reviewed reports, JUnit, manifests, measurements and package hashes even on failure, with bounded retention. Run physical tests against installed code while retaining repository fixtures; avoid `PYTHONPATH=src` masking installed-package defects.
- [ ] Run CI contract tests and workflow syntax validation using a verified available validator; commit with `ci: add public checks and release qualification workflows`. A local configuration check is not a successful remote CI run.

### Task 6: Qualify and Present the Concrete Release Candidate

**Files:** Create/update `docs/acceptance/m41-release-readiness.md`; update review records and checklist; generated evidence stays under ignored `artifacts/m41/`.

**Interfaces:** Consumes exact built distributions, Task 1 review dispositions,
Task 4 validated reports, and Task 5 actual workflow evidence. Produces a
candidate packet with revision, intended refs, version, hashes, limits, review
status, command/results/skip inventory, and publication action proposal.

- [ ] Ensure the reporting contact and publication-rights blockers are resolved, then commit the candidate tree. Incrementally review changes since Task 1, including new scripts, workflow content and packaged source. Confirm clean Git status and preserve exact candidate SHA.
- [ ] Build wheel/sdist from that clean revision, inspect them, rebuild/install from sdist and run isolated smoke. Record hashes and exact build dependency identities. Check source archive contents independently, including tracked archives and local-state exclusions.
- [ ] Execute Task 4's complete qualification on fresh environments, sequentially. Keep every required gate, compare cross-launcher evidence, and review optional skips. New failures remain blockers; preserve failure evidence and qualify a new SHA after any correction.
- [ ] Run the configured candidate CI once authorized infrastructure is available; record actual run links/IDs. If network or remote access is unavailable, finish local candidate preparation and identify the exact outstanding remote gate without claiming it passed.
- [ ] Write the acceptance record with actual results and scope. It must state `candidate ready; public gate pending` only when candidate requirements pass; otherwise state the actual incomplete gates. Preserve failed runs and historical acceptance identities.
- [ ] Commit evidence summaries and final documentation. Since this changes HEAD, perform an incremental publication review and qualify the final documentation revision using fresh stage identities; do not copy prior passing results as if measured on the new SHA. Keep final logs external to Git and key the completed tracked record to the candidate SHA to avoid endless evidence-only commits.
- [ ] Present the final candidate packet for review, including exact planned visibility change, refs and release artifacts. Request publication authorization only now. Report Implemented / Tests executed / Results / Known limitations / Documentation changed / Suggested next task.

### Task 7: Complete the Separately Authorized Public Gate

**Files:** Update `docs/acceptance/m41-release-readiness.md`, `docs/release/CHECKLIST.md`, status documentation when justified.

**Interfaces:** Requires explicit owner authorization for external publication
or owner-provided evidence of publication. Consumes public workflow results
for the exact distributed revision; produces the final M4.1 completion record.

- [ ] Have the owner publish, or perform only the explicitly authorized visibility/ref/tag/release actions with the reviewed candidate and distribution hashes. Do not send messages or introduce registry distribution.
- [ ] Trigger complete public qualification on the published revision. Require every stage to pass; check public accessibility of CI evidence, release notes, private reporting instructions and downloads. Verify actual downloaded package hashes against the candidate packet.
- [ ] Record published revision, tag, artifact hashes and public run URLs. Mark M4.1 complete only after all publication reviews and public gates pass. If a gate fails, retain incomplete status and prepare/requalify the correction.
- [ ] Commit the final evidence/status update with `docs: record M4.1 public release qualification`; ordinary public CI checks this documentation revision. The accepted release retains its exact measured SHA; a completion-record commit is not a replacement qualified release artifact. Report completion boundaries accurately.

## Plan Self-Review

- Publication/history and third-party obligations: Task 1, incrementally checked in Task 6.
- Versioned real artifacts, clean installation and supported example: Tasks 2 and 3.
- Complete tests, mandatory skips and four container profiles: Task 4 and measured Task 6.
- Public CI and untrusted PR isolation: Task 5; final public run in Task 7.
- Security owner input, release documentation and publication authorization: Tasks 3, 6 and 7.
- Five review-focus failures have named checks or a recorded manual historical review.
- No implementation/publication is authorized by plan creation. Written plan review and execution-method selection are the next gate.
