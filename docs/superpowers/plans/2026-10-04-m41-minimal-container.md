# M4.1 Minimal Container Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking. The owner already selected inline execution for M4.1.

**Goal:** Replace the required IIC-OSIC-derived profiles with physically qualified AMSForge-specific images that satisfy the 2 GiB final-image budget and fresh standard-runner capacity gate.

**Architecture:** Build locked OpenVAF and baseline/production ngspice in separate stages on immutable Ubuntu 24.04. Assemble one common headless runtime and two related installed profiles. Update environment contracts while retaining historical verification and reference reproducibility.

**Tech Stack:** Linux amd64, Ubuntu 24.04, Python 3.12.3, existing requirements.lock, Rust/LLVM for OpenVAF construction, ngspice native builds, Docker, Podman, pytest, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-10-04-m41-minimal-container-design.md` (approved by the owner).

## Global Constraints

- No IIC-OSIC image is a build input of the new required profiles.
- OpenVAF source: `2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f`; reported version: 23.5.0.
- ngspice source: `80d22fc802557f8068d83637be905e1536e1c2a4`; preserve existing archive and patch checksums and production configure arguments.
- Separate baseline executable/shared library and patched production shared library; production path remains `/opt/amsforge/tools/ngspice-storage/lib/libngspice.so`.
- Python 3.12.3; retain requirements.lock pins, OMP_NUM_THREADS=1 and native build parallelism of two jobs.
- Linux amd64 only; unsupported build architecture fails explicitly.
- Final uncompressed size at most 2 GiB per profile; cold-build capacity also requires actual successful standard-runner evidence.
- Preserve `/workspace`, `/artifacts`, installed CLI, read-only/no-network execution, bounded scratch, and artifact ownership conventions.
- Preserve golden bytes, existing numerical tolerances, supported constructs, and historical acceptance identities.
- Remote workflow execution and publication remain subject to the established M4.1 authorization boundary.
- English documents, comments, configuration, and commit messages.

## Review Focus

- Missing dynamic libraries or OpenVAF runtime data: compile/load a real model under an arbitrary runtime UID (Task M2).
- Spoofed base identity through environment variables: require agreement with tracked lock and built toolchain record (Task M3).
- Historical evidence invalidated by replacing the base: verify historical manifests without rewriting their identities (Task M3).
- Legacy negative tests accidentally using patched ngspice: assert the selected baseline path and native capability distinction (Tasks M2 and M3).
- Small final image hiding a large builder footprint: sample filesystem usage during fresh pulls/builds/tests and retain failure measurements (Task M4).

## File Structure and Dependencies

| Files | Responsibility |
| --- | --- |
| `docker/toolchain.lock.json`, `docker/toolchain.py` | Locked inputs and fail-closed validation |
| `docker/toolchain/Dockerfile`, `docker/toolchain/build-openvaf.sh`, `docker/toolchain/build-ngspice-baseline.sh` | Common native construction and runtime assembly |
| `Dockerfile`, `docker/Dockerfile.ci`, `docker/prepare-context.sh`, `docker/compose.yml` | Installed profiles and consistent build sequence |
| `docker/amsforge-env.sh`, `docker/tool-manifest.yml` | Runtime identity and capability probes |
| `tests/container/test_toolchain_lock.py`, `tests/container/test_container_contract.py`, `tests/container/test_container_smoke.py` | Lock rejection and actual profile behavior |
| `tests/integration/`, `src/amsforge/backends/ngspice/mixed_simulate.py` | Native path assumptions and physical compatibility |
| `scripts/release/runner_measure.py`, `tests/release/test_runner_measure.py`, release workflow | Capacity sampling and retained measurement evidence |
| `docker/reference/`, docs and ADR successor | Reproduction of historical reference, current contracts and measured acceptance |

Execution order: M1 -> M2 -> M3 -> M4 -> M5. Complete this migration before
finishing public-release plan Task 5 or qualifying its candidate in Task 6.
Existing packaging and qualification work remains in the same isolated branch;
review and commit only the files belonging to each task. Do not discard pending
workflow changes or mix their historical status with measured runner results.

### Task M1: Lock and Validate the Minimal Toolchain

**Files:** Create `docker/toolchain.lock.json`, `docker/toolchain.py`, `tests/container/test_toolchain_lock.py`; update dependency inventory and container/native build documentation.

**Interfaces:** `load_lock(path: Path, *, architecture: str) -> dict` rejects malformed/unresolved locks, unexpected architecture, missing notices, unsupported tool identities and non-immutable downloads. CLI `python docker/toolchain.py validate --lock PATH --architecture amd64` returns zero only for a valid lock. Native builders consume the validated lock.

- [x] Read relevant contracts, existing tests, reference tool metadata and native scripts; summarize the project-required goal, requirements, affected files, tests and risks before coding.
- [x] Verify official source identities and compatible build requirements for the fixed OpenVAF commit; resolve Ubuntu base digest, archive hashes, Rust/LLVM versions and reproducible apt snapshot/version list. Record official sources and notices. No build starts with unresolved fields; unavailable fixed inputs are blockers requiring a concrete amendment.
- [x] Write tests `test_accepts_complete_amd64_lock`, `test_rejects_unpinned_or_wrong_tool_identity`, `test_rejects_missing_notice_and_duplicate_key`, and `test_rejects_unsupported_architecture`. Assert fixed source commits, `architecture == "amd64"`, sha256 syntax, exact snapshot/package versions, and ValueError for each invalid input.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/container/test_toolchain_lock.py -q`; confirm missing-validator failure.
- [x] Implement the validator and CLI, create the resolved lock, and verify downloaded archive hashes before accepting lock entries. Use duplicate-key-rejecting JSON parsing. Resolve Python 3.12.3 construction explicitly if the apt snapshot does not supply it.
- [x] Run the lock tests and CLI validation; record input identity evidence in the third-party inventory, and commit with `build: lock minimal container toolchain inputs`.

### Task M2: Build Common Native Tools and Installed Profiles

**Files:** Create native toolchain Dockerfile/helpers and `docker/reference/` reproduction instructions/files; modify both profile Dockerfiles, context export, Compose/build instructions and affected contract/smoke tests.

**Interfaces:** Native build outputs install OpenVAF under `/opt/amsforge/tools/openvaf`, baseline ngspice under `/opt/amsforge/tools/ngspice-baseline`, and production library at its existing path. Build sequence tags the common native runtime locally and passes its explicit identity to profile assembly; scripts must validate its lock digest and target platform. The runtime contains a built toolchain record, source locks, capability sidecars and component notices.

- [x] Preserve the current reference Dockerfiles and required helpers under `docker/reference/`; document an explicit historical build command and the recorded source revision. Keep the new default build sequence independent from them.
- [x] Write behavioral build-contract checks for rejection of an unqualified common runtime, architecture mismatches, and incomplete native capabilities. Extend real smoke assertions for required notices, absent Rust/LLVM/build caches, and final image size `<= 2 * 1024**3` bytes. Avoid replacing tests with assertions that only mirror Dockerfile formatting.
- [x] Run focused contract tests and record expected failures against the existing profiles.
- [x] Implement multi-stage construction with validated locked inputs, baseline ngspice executable/library, and existing patched shared build. Bound native compilation to two jobs; retain logs. Assemble runtime dynamic dependencies and compiler data without copying builder toolchains. Record executable and library hashes. Install the locked Python environment and package in both profiles.
- [x] Extend prepare-context and Compose to use the same validated common native runtime and profile build sequence. Preserve clean source revision/context digests, installed-code execution, arbitrary UID writes and headless startup. Export all new tracked build files; local agent state remains excluded.
- [x] Build the common runtime and both profiles locally with Docker. Run env and installed compile/load/simulate smoke as a non-default UID; check missing dynamic dependencies, OpenVAF data, baseline/production distinction, notices and image size. A real native build failure remains a blocker; retain logs rather than substituting tools.
- [x] Commit coherent build changes with `build: assemble minimal AMSForge native runtime profiles` after focused checks pass.

### Task M3: Migrate Provenance and Native Path Contracts

**Files:** Modify `docker/amsforge-env.sh`, `docker/tool-manifest.yml`, container/integration helpers and tests, `src/amsforge/backends/ngspice/mixed_simulate.py`, manifest verification only where necessary, ADR successor, PRD Section 6, architecture/runtime docs and third-party inventory.

**Interfaces:** Current manifests identify the new base, common toolchain lock digest, actual native hashes and required capabilities. Historical manifest schemas and recorded identities remain verifiable. Integration tests obtain current identities from the tracked lock instead of duplicating base constants.

- [x] Inspect manifest consumers and historical fixtures before editing. Write `test_current_manifest_rejects_spoofed_toolchain_identity` and `test_historical_manifest_retains_reference_identity`; assert incomplete/nonzero current validation for mismatches and successful existing historical verification without mutating stored records.
- [x] Add explicit baseline-library selection tests in affected ngspice integration checks; assert historical negative characterization selects `/opt/amsforge/tools/ngspice-baseline/lib/libngspice.so` in the new image and never production patched storage. Keep the old reference path supported when replaying the old image.
- [x] Run the focused new tests and capture expected failures.
- [x] Update probes, shared test helpers and path handling to read the validated lock and built record. Preserve existing manifest fields and schema compatibility; add toolchain configuration hashes only through an explicit documented schema extension when required. Do not trust an environment variable as proof of native identity.
- [x] Add a superseding ADR for ADR-009 and update current PRD/container contracts. Identify historical references as historical rather than rewriting acceptance facts. Update the third-party inventory for the actual shipped tools and notices; retain unresolved rights/patch-attribution blockers.
- [x] Run `PYTHONPATH=src:. python -m pytest tests/container/test_toolchain_lock.py tests/container/test_container_contract.py tests/release tests/docs -q` and focused manifest/backend tests identified above. Commit with `build: migrate provenance to the minimal toolchain contract`.

### Task M4: Measure Capacity and Integrate Release Gates

**Files:** Create `scripts/release/runner_measure.py`, `tests/release/test_runner_measure.py`; update pending release workflow/contract tests and profile build evidence.

**Interfaces:** CLI `python -m scripts.release.runner_measure --output PATH --interval-seconds 1 -- COMMAND...` records start/end disk and memory, sampled minimum free bytes, elapsed seconds, exact argv and exit status as JSON, returning the command exit code. Sampling failures fail the measurement; an interrupted/failed build must retain partial evidence. Measurement is per fresh job, not combined across unrelated filesystems.

- [x] Write tests `test_records_capacity_for_success_and_failure`, `test_timeout_retains_partial_measurements`, and `test_measurement_failure_cannot_report_success`, using short child commands and injectable sampling functions. Assert nonempty samples, elapsed time, argv, actual exit code and preserved partial evidence.
- [x] Run the focused measurement tests and confirm expected failures.
- [x] Implement process-group timeout/termination and periodic filesystem/memory sampling; make measurement overhead bounded. Add explicit pull/build/test wrappers to the standard ubuntu-24.04 release jobs, retaining common runtime lock identity, image sizes, tool versions, build logs and final free storage. Account for both Docker and Podman storage roots.
- [x] Update required gates to build the new profiles, retain the four launcher/profile workflows and compare nominal repeat/refined physical outputs. Native tools and launcher absence must fail required stages. Preserve exact candidate checkout, sequential jobs, read-only permissions and retained failure artifacts.
- [x] Run measurement, qualification and CI contract tests plus available workflow syntax checks. Commit with `ci: measure minimal toolchain qualification capacity`.
- [x] Execute a fresh hosted-runner capacity/qualification run only when its previously established remote authorization condition is satisfied. Until then record `not measured on hosted runner`; local success cannot satisfy the public gate.

### Task M5: Physically Qualify the Migration and Resume M4.1

**Files:** Create `docs/acceptance/m41-minimal-container.md`; update release checklist and measured candidate summaries. Generated artifacts remain ignored.

**Interfaces:** Consumes one clean candidate SHA, resolved lock, image/native identities, complete stage reports and capacity measurements. Produces migration status with explicit passed, failed and pending gates; resume main M4.1 Task 5/6 using these profiles.

- [x] Build both profiles with Docker and Podman from the same clean candidate revision. Retain build, import-location, env, ownership and size evidence for all four workflows.
- [ ] Run complete applicable release stages sequentially, including CP-PLL, Docker/Podman CDR nominal repeats and refined runs. Compare existing acceptance metrics using unchanged tolerances and compare deterministic observations across launchers/profiles. Review every optional skip disposition.
- [ ] Preserve failures and exact native identities. If fixes change the source, qualify the new SHA; never relabel old measurements. Run an incremental publication/third-party review of newly added inputs and scripts.
- [x] Write the measured acceptance summary including final sizes, peak build/test storage, elapsed times, compatibility results and hosted-runner status. Mark migration qualified only when every required compatibility and capacity condition passes.
- [ ] Commit the summary with `docs: record minimal container migration qualification`; continue original M4.1 Tasks 5 through 7 with their publication/security/rights requirements intact. Apply fresh branch review and verification before completion.

## Plan Self-Review

All locked input, runtime, provenance, historical verification, compatibility,
capacity and M4.1 integration requirements have owning tasks. The five review
conditions have explicit checks. The fixed OpenVAF build and Python snapshot
requirements are investigated before any replacement runtime is accepted;
failed feasibility cannot silently change their identities. Written plan
review remains the next gate. Execution method remains the owner's previously
selected inline method.

## Measured progress

M1-M4 implementation and local checks are complete. M5 records local evidence
for e3252c0a63e4978d55e38b339e73a94ab825661e. Broad accounting required three
additional precise host applicability rules after that run; four regression
cases and actual Docker/Podman native/reference probes cover the disposition.
Subsequent policy/documentation changes require a new final candidate and the
complete fresh standard-runner workflow. No old measurement is relabeled.
M5 and M4.1 remain incomplete while that gate, owner rights evidence and
confirmed security reporting are pending.
