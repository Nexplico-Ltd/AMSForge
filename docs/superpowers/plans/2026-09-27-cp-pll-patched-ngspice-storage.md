# CP-PLL Patched ngspice Storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Preserve the user's Native execution choice, with a fresh whole-branch review after final verification.

**Status:** Lifecycle amendment approved by the user on 2026-09-27; Native execution remains selected.

**Goal:** Complete adapted CP-PLL physical acceptance using bounded native storage that preserves subsequent ordinary API histories.

**Architecture:** Retain the dedicated, pinned ngspice 44.2 shared library with its circuit-load storage reset patch. Diagnose intermittent lifecycle corruption before choosing the smallest evidenced repair. Verify its installed capability manifest before selecting `.save none` in streamed adapters. Preserve the current runtime interfaces and resume state, then satisfy the original physical, correlation, resource, and regression gates.

**Tech Stack:** Python, ctypes, pytest, POSIX shell, Autotools, GCC, OpenVAF, ngspice 44.2 with KLU/OSDI/XSPICE, Docker and Podman.

**Spec:** `docs/superpowers/specs/2026-09-27-cp-pll-patched-ngspice-storage-design.md`

## Global Constraints

- Read README, PRD, ARCHITECTURE, DECISIONS, both CP-PLL design specifications, numerical policy, and affected tests before implementation.
- Use the existing `feature/cp-pll-closed-loop` worktree; no merge or push.
- Preserve upstream model adaptations, frozen references, golden datasets, correlation budgets, circuit equations, and publication contracts.
- Horizon 40 us, no UIC, nominal maximum step 10 ps, convergence maximum step 2 ps, tick 1 fs, event grouping tolerance zero.
- Timeout 1800 s per run; dispatch ceiling 10000 per boundary; nominal parent RSS ceiling 512 MiB. Report container memory separately.
- Require two nominal runs plus one convergence run per pinned Docker and Podman launcher.
- Do not destroy active plots, enable INTERP, restart partial circuit state, add process boundaries, or silently select unbounded storage.
- Documents, comments, configurations, and commit messages are English. Keep downloaded archives, builds, profiling data, and traces outside Git.
- Reset native storage only when `ngSpice_Circ()` loads a new circuit; preserve it across every pause/resume and output-plot recreation. Single-instance native execution remains sequential.
- Switching modes between unrelated analyses in one loaded circuit is outside this change. Do not claim that the manifest alone proves native behavior.
- Existing circuit-reset build at `bc3b501` passed the first two-launcher storage run; its repeat failed on stock process exit. Task 1 is incomplete. Do not replay completed setup.
- Require 20 consecutive lifecycle-probe invocations per launcher from one clean committed revision; no candidate crash, hang, mismatch, or retry is permitted. Preserve failed stock diagnostics and obtain a successful stock leakage control.
- Synchronous `resume` does not establish use of the detached background worker. Select a lifecycle repair only after tracing the actual failing ownership path.

## Review Focus

- Canonical library symlinks must resolve to the binary whose digest was verified: Task 2 path/digest tests.
- A subprocess may print valid JSON and then crash or time out; preserve failed control evidence and reject every candidate failure: Task 1 report tests and consecutive lifecycle gate.
- A regular API call after a streamed call must recover native history without unloading: Tasks 1 and 4 sequence tests.
- Extra native vectors or invalid capability metadata must not contaminate or silently bypass streamed observations: Tasks 2 and 3 rejection tests.
- Repeated callbacks near rational endpoints must not lose crossings or mutate accepted sampled snapshots: Tasks 3 and 4 boundary/feedback tests.

---

### Task 1: Diagnose and prove the native storage lifecycle

**Files:** Retain `docker/ngspice/source.json`, `docker/ngspice/reset-save-none.patch`, `docker/ngspice/build.sh`, and `docker/Dockerfile.ci`; modify native build files only if the demonstrated repair changes the dedicated library. Modify `docker/ngspice/README.md`, `tests/backend/run_ngspice_storage_probe.py`, and `tests/integration/test_container_ngspice_storage.py`. Create `tests/backend/test_ngspice_storage_probe.py` for report/error semantics. Inspect `src/amsforge/backends/ngspice/cosim_adapter.py` and `src/amsforge/backends/ngspice/shared.py`; change the file owning the demonstrated adapter lifecycle defect only if diagnosis identifies it.

**Interfaces:**
- Retain `build.sh PREFIX` and CI prefix `/opt/amsforge/tools/ngspice-storage`.
- Source URL: `https://codeload.github.com/imr/ngspice/tar.gz/80d22fc802557f8068d83637be905e1536e1c2a4`; revision: `80d22fc802557f8068d83637be905e1536e1c2a4`; archive SHA-256: `bb906feedef965b08937d779c510d0db6a8a1cbcc28b3ea3e53db70ab520921d`.
- Configure arguments remain `--prefix=/opt/amsforge/tools/ngspice-storage`, `--with-ngshared`, `--without-x`, `--with-readline=no`, `--enable-xspice`, `--enable-osdi`, `--enable-klu`. Retain `CFLAGS=-O2 -g0`, `./autogen.sh`, out-of-source build, `make -j2`, and `make install`. Instrumented diagnostic builds are separate evidence, not release builds.
- Retain hidden `void OUTresetSaveNone(void)` and its `SHARED_MODULE`-guarded declaration and first-card call in `ngSpice_Circ()`. Never reset it in `beginPlot`.
- Manifest exact keys remain `schema_version` (integer 1), `capability`, `upstream_revision`, `source_archive_sha256`, `patch_sha256`, `configure_args` (ordered string array), `library_sha256`; filename is resolved binary filename plus `.storage.json`.
- If native repair is required, pin the combined patch digest and capability `circuit-scoped-save-none-v2`. For an adapter-only correction, retain the v1 library and identity. Tasks 2 and 3 consume the selected identity in `source.json`; do not accept both as interchangeable.
- Replace `_fresh_process_sequence` with `_run_sequence(script: Path, library_path: str, modes: tuple[str, ...]) -> dict[str, object]`. Return exact keys `status`, `returncode`, `stdout`, `stderr`, `observations`; status is `passed`, `nonzero_exit`, `timeout`, or `invalid_output`. Observations are rows only on a zero-exit JSON list with the expected mode/stop order, required finite numeric measurements, nonnegative counts, and finite final native arrays; missing or malformed rows are `invalid_output`, otherwise failures have an empty list. Preserve stdout/stderr even when JSON precedes a crash; a timeout has returncode `None`. Preserve the 90-second per-scenario limit.
- The parent probe always collects stock, candidate forward/reverse, and fresh candidate baseline outcomes without retry. Report `stock_result`, `candidate_results`, and `candidate_lifecycle_passed` alongside existing identities and semantic flags. `stock_leaks_save_none` requires a passed stock result and final ordinary vector length one. Candidate lifecycle success requires all candidate scenario results passed plus every existing candidate semantic flag. Write the report before returning nonzero for candidate failure. Stock failures remain failed diagnostics in the report.
- Integration executes 20 parent-probe invocations per launcher, writes `storage-01.json` through `storage-20.json`, and aggregates `acceptance.json`. Each invocation retains the required within-process sequences. Stop the consecutive gate on the first failed candidate invocation and retain its report. Require 20 successful candidate invocations and at least one successful stock leakage reproduction; list every failed stock diagnostic explicitly in acceptance evidence.

- [x] Correct the stock final-circuit leakage assertion; capture final ordinary native time/voltage arrays and compare them exactly with a fresh baseline. Completed in `7b96218`.
- [x] Replace the failed plot reset with the hidden circuit-load reset, freeze v1 patch identity, and verify both launchers once from clean `bc3b501`. Completed build/storage behavior; repeated lifecycle acceptance remains incomplete.
- [ ] **Capture the failing path before selecting a repair.** Read the required project documents and affected tests. Preserve the existing task-completion failure and native messages outside Git. Trace `ngSpice_Init`, `ngSpice_Circ`, synchronous `resume`, callback ownership, `quit`, and process exit against pinned source. Reproduce the actual sequential-adapter contract, retaining callback owners; do not use the earlier mismatched-owner no-quit diagnostic as evidence of unsupported upstream behavior.
- [ ] **Locate the invalid lifetime or allocation.** Capture a native backtrace or allocator report from a failing actual-path reproduction; instrument the pinned build if allocator detection is too late to identify ownership. Record active native threads and the allocation/free path. A detached-worker join is permissible only if that worker is demonstrably involved. If no causal evidence is obtained, Task 1 stays incomplete and implementation of a speculative fix does not begin.
- [ ] **Write reporting regressions.** Add `test_probe_rejects_json_followed_by_nonzero_exit`, `test_probe_records_timeout`, `test_probe_rejects_invalid_json`, `test_probe_rejects_malformed_rows`, `test_candidate_runs_after_stock_failure`, and `test_candidate_failure_is_not_success`. Mock subprocess results and assert the exact statuses above, empty observations on failure, retained output, all candidate scenarios attempted, and a nonzero parent exit for candidate failure after report publication. Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_ngspice_storage_probe.py -q` and confirm the intended RED behavior.
- [ ] **Implement independent evidence collection.** Implement the result interface above and reporting/exit rules in the probe. Preserve vector ABI, row validation, callback-count growth, exact arrival comparisons, native length one at every latest-value pause, and exact ordinary-baseline array equality. Run the new focused tests GREEN.
- [ ] **Implement the smallest causal repair.** First add the regression reproducing the evidenced defect in the owning adapter tests or native probe. Confirm RED against the affected build, then correct the proven ownership/synchronization path. Preserve equations, native API and callback values. If the repair exceeds the approved lifecycle scope, stop for a revised design. Document evidence and any unproven assumptions in the build README; remove the unsupported categorical claim about no-quit replacement.
- [ ] **Pin repaired identity and coverage.** For a native repair, verify exact no-fuzz combined patch application, update source-lock patch digest and v2 identity before build, and verify no new exported API. For adapter-only repair, assert unchanged v1 library identity. Update probe manifest expectations to the selected source lock. Add integration assertions for 20 results, zero failed candidate invocations, baseline/storage/callback flags on every invocation, and explicit stock outcomes. Do not count a failed invocation as successful or replace it with a retry.
- [ ] **Run focused verification and commit.** Run the new probe unit tests and affected adapter/backend tests; require GREEN. Commit implementation and documentation so mandatory container checks run from a clean checkout with no concurrent edits.
- [ ] **Run the repeated physical gate.** Run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_ngspice_storage.py -q`. Require both launchers, 20 consecutive candidate successes per launcher, a successful stock leakage reproduction, exact histories and callback endpoints, bounded native pause storage, and recorded source/patch/library hashes. Preserve all failed control records. Any candidate failure leaves Task 1 incomplete; diagnose before another acceptance run.
- [ ] **Complete the Native task gate.** Run `bash <codex-home>/plugins/cache/openai-curated-remote/superpowers/6.4.2/skills/executing-plans/scripts/task-done docs/superpowers/plans/2026-09-27-cp-pll-patched-ngspice-storage.md 1 d4dea0d6b34c2a4759bad09938e4a35e9862892a -- env AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_ngspice_storage.py -q`. Retain the existing Task 1 ledger base `d4dea0d6b34c2a4759bad09938e4a35e9862892a` when refreshing its brief. This rerun must also pass; the earlier two-test success alone cannot close Task 1.

### Task 2: Verify bounded-storage capability and record provenance

**Files:** Create `src/amsforge/backends/ngspice/storage.py`, `tests/backend/test_ngspice_storage.py`; modify `src/amsforge/project_commands.py`, `docker/amsforge-env.sh`, `tests/container/test_container_contract.py`, and relevant container tests asserting the old library directory.

**Interfaces:**
- `verify_storage_capability(library_path: Path) -> dict[str, object]` resolves the binary, reads its exact adjacent manifest, rejects duplicate JSON keys and invalid schema/types/identities, hashes the actual binary with bounded reads, and returns validated fields plus `manifest_sha256`.
- Errors use `NgspiceLibraryError`. Supported source revision/archive and patch digest come from the tracked `docker/ngspice/source.json`; package the necessary identity constants in `storage.py` so installed wheels do not search the repository.
- Project manifests receive `ngspice_storage_capability` after verification. Environment reporting receives the dedicated library path/digest and capability manifest identity; the `ngspice` executable field still describes the base executable.

- [ ] Write helper tests for valid metadata, absent manifest, malformed/duplicate JSON, unknown schema/capability (including superseded `analysis-scoped-save-none-v1` and v1 when Task 1 selects v2), invalid hash/type, altered source/patch identity, wrong library bytes, and symlink resolution. Assert invalid evidence cannot be returned as verified.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_ngspice_storage.py -q` to observe the missing verifier, then implement its exact signature and bounded hashing.
- [ ] Run the helper tests GREEN. Add/update provenance and environment assertions distinguishing the actual shared library from the stock executable. Replace hardcoded old-directory expectations with the exact dedicated identity for CI, retaining the base identity and valid digest requirements.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_ngspice_storage.py tests/container/test_container_contract.py tests/backend/test_provenance.py -q`. Commit with `feat: verify patched ngspice storage capability`.

### Task 3: Integrate verified latest-value storage into streamed execution

**Files:** Modify `src/amsforge/backends/ngspice/cosim_adapter.py`, `src/amsforge/project_commands.py`, `tests/backend/test_sampled_voltage_adapter.py`, `tests/backend/test_ngspice_cosim_adapter.py`, `tests/integration/test_project_cli.py`, and `docs/ARCHITECTURE.md`.

**Interfaces:**
- Retain existing adapter constructor, `initialize`, `advance`, and `sample_at` signatures. `storage_capability` is a backend-only read-only property returning a copied validated mapping or `None` for ordinary execution.
- For streamed initialization verify the actual configured library before loading the runtime deck; generate exactly one `.save none`, remove original save cards, and record verified capability in project provenance. Ordinary API initialization does not require the storage manifest and keeps existing save declarations.

- [ ] Write tests for streamed `.save none`, ordinary save preservation, empty selected-node sets, missing/invalid storage capability failing before native startup, and correctly propagated capability identity. Provide real test metadata for fake-library fixtures; do not bypass production verification because a sink exists.
- [ ] Test extra unrequested nonfinite native vectors, configured nonfinite/missing voltages, drained callback queues, and stable arrival snapshots. Preserve selected Python observation filtering.
- [ ] Audit callback time regression using Task 1's observed pairs and pinned native output/accepted-point paths. Add endpoint regressions for both rounding signs and real overrun. Change callback filtering only when the native origin is established; record the finding and do not assert rejected-trial origin from timestamp ordering.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_sampled_voltage_adapter.py tests/backend/test_ngspice_cosim_adapter.py tests/integration/test_project_cli.py -q` RED before implementation, implement the smallest coherent changes, and rerun GREEN.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend tests/runtime/test_cosim_contracts.py tests/runtime/test_mixed_synchronization.py tests/runtime/test_trace_sink.py -q`. Document circuit-scoped bounded native latest-value storage, unsupported same-circuit mode switching, native collection of all eligible vectors, selected Python observations, verified library requirements, and ordinary histories. Commit with `fix: bound streamed observations with verified ngspice storage`.

### Task 4: Preserve physical backend and synchronization acceptance

**Files:** Extend `tests/backend/run_ngspice_storage_probe.py` and `tests/integration/test_container_ngspice_storage.py`; reuse existing sampled-voltage, pure-analog, mixed CLI, and block runners.

**Interfaces:** Consume Task 3 streamed adapter. Produce reports proving analytic RC feedback, snapshot stability, native storage lengths through pauses, ordinary-after-streamed histories, and actual library provenance under both launchers.

- [ ] Add streamed RC rising/falling A2D stops and D2A reactions using existing independent RC formulas and their original numeric budgets. Verify snapshot stability at same-time reevaluation and exact requested rational boundaries. Then run an ordinary adapter in the same process and require multiple retained native points.
- [ ] Commit the physical coverage checkpoint; run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_ngspice_storage.py tests/integration/test_container_sampled_voltage.py tests/integration/test_container_ngspice_cosim.py tests/integration/test_container_mixed_cli.py tests/integration/test_container_derivatives.py tests/integration/test_container_cp_pll_blocks.py tests/integration/test_container_simulate.py -q` from a clean checkout.
- [ ] Require both launchers' mandatory physical results, including CP four states, LPF response, VCO 0/0.9/1.8 V, pure analog, OSDI, and mixed RC feedback. Record native/process memory at bounded intervals without profiling-history growth; separate diagnostic overhead from normal execution.
- [ ] If any model/synchronization result changes, diagnose under the original policy before continuing. Do not replace golden datasets or change tolerances to accommodate the custom build.

### Task 5: Complete frozen closed-loop correlation and resource acceptance

**Files:** Reuse unchanged `tests/integration/test_container_cp_pll_closed_loop.py`, `tests/backend/run_cp_pll_closed_loop.py`, `tests/integration/cp_pll_closed_loop_checks.py`, loop policy and reference datasets.

**Interfaces:** Consume verified physical storage/synchronization. Produce six accepted 40 us run reports with deterministic nominal traces, canonical artifacts, convergence, lock/correlation, library identity, RSS, and wall time.

- [ ] Capture SHA-256 for `closed_loop_policy.json`, `reference/provenance.json`, and both `reference/golden/nominal.json` and `continuous.json`. Confirm clean checkout and no physical run already active.
- [ ] Run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_cp_pll_closed_loop.py -q`. Wait without editing source, provide concise progress at least every 60 s, and inspect both nominal reports plus convergence for each launcher.
- [ ] Require all reports accepted and locked under the frozen budgets; verify nominal repeats and cross-launcher canonical artifacts, convergence, 512 MiB nominal RSS, 1800 s per-run wall time, and exact horizon. Verify policy/reference hashes are unchanged.
- [ ] Treat storage/resource success with a correlation failure as incomplete. Diagnose new failures under the fixed policy, and rerun only when new evidence or changes justify it.

### Task 6: Final regression, architecture decision, and reviewable evidence

**Files:** Update `docs/DECISIONS.md`, `docs/ARCHITECTURE.md`, `docs/CONTAINER_RUNTIME.md`, `benchmarks/cp_pll/README.md`; create `docs/acceptance/cp-pll-adapted-closed-loop.md`; update README/PRD/ROADMAP checkpoint status and approved design status.

**Interfaces:** Consume all physical acceptance and final feature branch; produce accurate compatibility-checkpoint documentation without an M4 CDR or upstream noise-equivalence claim.

- [ ] Add the accepted architecture decision for the dedicated patched shared-library build, superseding only ADR-011/013's build choice while preserving their API/synchronization decisions. Record modified upstream licensing and source/patch/build identities. Keep historical acceptance evidence intact.
- [ ] Commit documentation needed for a clean checkout and run `PYTHONPATH=src:. python3 -m pytest -q`. Require mandatory container acceptance; document any unchanged optional host-library skip by name.
- [ ] Record the tested revision, exact commands/results, images/tool identities, all six loop measurements/resources, capability metadata, immutable hashes, and known limitations. Check staged paths for generated artifacts and run `git diff --check` before documentation commit.
- [ ] Use requesting-code-review for a fresh whole-branch review under the preserved Native method. Include earlier compiler/runtime and synchronization/filter changes, the upstream patch, capability verification, licensing, and resource evidence, including teardown and ordinary-history baseline checks. Address substantive findings with focused regressions; broaden verification when affected behavior warrants it.
- [ ] Report implementation, tests, results, limitations, changed documentation, and the next task in Japanese. Keep the branch for review; no merge or push is authorized.
