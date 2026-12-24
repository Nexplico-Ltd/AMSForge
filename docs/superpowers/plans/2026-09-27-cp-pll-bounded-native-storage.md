# CP-PLL Bounded Native Storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The user previously selected Native; preserve that execution method after plan approval.

**Goal:** Complete the approved adapted CP-PLL checkpoint under its unchanged physical and resource acceptance policy.

**Architecture:** Retain the current event runtime, shared-library adapter, and streamed publication. Attribute memory growth and verify native storage/lifecycle feasibility before changing streamed deck storage. Stop for design revision if the current library lifecycle cannot isolate `save none` from later default-history runs.

**Tech Stack:** Python, ctypes, pytest, OpenVAF, pinned ngspice 44.2, Docker and Podman.

**Spec:** `docs/superpowers/specs/2026-09-27-cp-pll-bounded-native-storage-design.md`

## Global Constraints

- Read README, PRD, ARCHITECTURE, DECISIONS, the approved spec, existing loop plan, and affected tests before coding.
- Use the existing `feature/cp-pll-closed-loop` isolated worktree. No merge or push is included.
- Keep model equations, reference/golden data, numerical policies, and comparison budgets unchanged.
- Required loop horizon: 40 us, no UIC, nominal maximum step 10 ps, convergence maximum step 2 ps.
- Tick: 1 fs; event grouping tolerance: zero; dispatch ceiling: 10000 per boundary.
- Wall timeout: 1800 s per run; nominal parent-process RSS ceiling: 512 MiB. Report container memory separately.
- Two nominal runs and one convergence run per pinned Docker and Podman launcher are required.
- Do not destroy active plots, enable INTERP, restart transient state, add process boundaries, or silently fall back to growing native history.
- Preserve default API histories, streamed observation filtering, missing-vector errors, causality checks, and atomic failure cleanup.
- Product code, documentation, comments, and commit messages remain English. Generated diagnostics and artifacts remain outside Git.
- No unrelated refactoring or frontend, IR, bridge-schema, or CLI-option changes.

## Review Focus

- A streamed adapter followed by a default-history adapter in the same process must not inherit native storage settings: Task 1 lifecycle gate.
- `save none` collects additional native vectors; unrequested nonfinite/internal vectors must not change configured-observation semantics: Task 2 filtering tests.
- Paused endpoint normalization can differ from the next native callback by binary64 roundoff: Tasks 1 and 2 origin diagnosis and endpoint tests.
- A2D stops and multiple same-time D2A reactions must preserve the accepted sampled snapshot: Task 3 physical feedback tests.
- A failed resource or physical run must not publish a success directory or overwrite an existing output: Task 4 existing failure-contract regressions.

---

### Task 1: Attribute retention and establish the lifecycle feasibility gate

**Files:**
- Create: `tests/backend/run_ngspice_storage_probe.py` (diagnostic/native test driver only).
- Create: `tests/integration/test_container_ngspice_storage.py`.
- Read: `src/amsforge/backends/ngspice/shared.py`, `cosim_adapter.py`, pinned `outitf.c`, `sharedspice.c`, and native breakpoint code.

**Interfaces:**
- Consumes: existing `prepare(launcher, tmp_path)` container helper and existing shared-library callback/command APIs.
- Produces: driver invocation `python -B /workspace/tests/backend/run_ngspice_storage_probe.py /artifacts/storage.json`; report fields `library_sha256`, `library_version`, `observations`, `lifecycle_isolated`, and `callback_time_origin`.
- Each observation contains `mode`, `simulation_time_seconds`, `callback_count`, `native_vector_length`, `rss_bytes`, and `python_traced_bytes`. Record whether tracemalloc was active.
- Native vector inspection stays in the test driver using the version's documented `ngGet_Vec_Info` ABI; no new production diagnostic API is needed.

- [ ] Write native probe cases for an RC deck with ordinary selected storage and `.save none`, observing three increasing durations with identical equations and steps. Use an observation callback and bounded counters; take RSS/tracemalloc readings only at pauses. Verify callback count increases and saved-none vector length stays one.
- [ ] Add a fresh-process baseline case and a same-process sequence: ordinary-history run, saved-none run, then ordinary-history run. Assert the final ordinary run retains multiple points just as the baseline does. Record a failed isolation assertion as a feasibility blocker, not a skipped test or a accepted limitation.
- [ ] Trace native callback times around rational stops represented above and below exact endpoints. Compare to the native accepted-point/stop path and explain whether apparent regressions arise from repeated endpoints, rejected trials, or another source. Do not infer acceptance status solely from time ordering.
- [ ] Commit the diagnostic-only driver/tests as a probe checkpoint before invoking the clean-checkout container helper. Run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_ngspice_storage.py -q`. Require both pinned launchers; store bounded JSON evidence in their artifacts.
- [ ] Record attribution, native source/version evidence, and isolation outcome in the ignored progress ledger. If isolation fails, STOP product work and report the exact result for a revised architectural design. Current source inspection finds a static `savenone` flag and no reset assignment; current Python close does not unload the library. Passing isolation is therefore not assumed.
- [ ] If all feasibility contracts pass, commit the driver/tests with `test: verify native storage and library lifecycle isolation`. A probe-checkpoint commit is not completed acceptance; if the gate fails, document the blocker and do not leave its expected failure in the default regression suite. Retain reproducer evidence outside tracked source until the revised design defines the permanent regression.

### Task 2: Select bounded native storage for streamed adapters

**Files:**
- Modify: `src/amsforge/backends/ngspice/cosim_adapter.py`.
- Modify: `tests/backend/test_sampled_voltage_adapter.py`, `tests/backend/test_ngspice_cosim_adapter.py`.
- Modify: `docs/ARCHITECTURE.md`.

**Interfaces:**
- Consumes: a passing Task 1 lifecycle gate and its callback-origin evidence.
- Produces: unchanged `NgspiceAnalogAdapter` constructor, `_validate_deck(a2d, d2a)` output, `advance(limit)` and `sample_at(time)` contracts. Streamed generated decks use `.save none`; ordinary API decks preserve their existing `.save` cards.

- [ ] Replace the selected-native-vector expectation with a regression asserting streamed generated decks contain exactly one `.save none` and no original save cards. Add ordinary-API tests asserting original save behavior survives unchanged, including a deck without a save card.
- [ ] Add filtering regressions with an unrequested internal/nonfinite vector and configured finite state/threshold vectors. Assert streamed records contain only configured voltages; a configured nonfinite voltage still fails clearly. Test a streamed adapter with no selected voltage nodes so storage cannot accidentally fall back to history retention.
- [ ] Add repeated-pause tests using rational endpoints whose binary64 representations have opposite error signs. Assert exact rational arrivals, no loss of required crossing callbacks, and immutable sampled snapshots. Update any timestamp-regression handling only according to demonstrated Task 1 origin, preserving true-overrun rejection.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_sampled_voltage_adapter.py tests/backend/test_ngspice_cosim_adapter.py -q` and observe the intended storage tests fail before implementation.
- [ ] Implement only the streamed deck storage selection and any evidence-backed callback correction within existing adapter methods. Do not add an isolation workaround that Task 1 did not establish; such a change requires design revision.
- [ ] Run the focused command again, then `PYTHONPATH=src:. python3 -m pytest tests/backend/test_ngspice_shared.py tests/backend/test_ngspice_cosim_config.py tests/runtime/test_cosim_contracts.py tests/runtime/test_mixed_synchronization.py tests/integration/test_project_cli.py -q`. Require no new failures.
- [ ] Document bounded native latest-value storage, collection of all eligible native vectors, selected Python observation streaming, and preserved default API histories. Commit with `fix: bound native storage for streamed ngspice execution`.

### Task 3: Prove physical observation and synchronization preservation

**Files:**
- Modify: `tests/backend/run_ngspice_storage_probe.py`.
- Modify: `tests/integration/test_container_ngspice_storage.py`.
- Reuse: `tests/backend/run_sampled_voltage.py`, `tests/integration/test_container_sampled_voltage.py`, existing mixed RC feedback acceptance.

**Interfaces:**
- Consumes: Task 2 streamed adapter and unchanged TraceSink/sample/bridge APIs.
- Produces: storage report `feedback` with rising/falling crossing counts, snapshot stability, final rational arrival, peak native vector length, and streamed observation count.

- [ ] Add a streamed RC feedback case with a real rising A2D crossing, D2A drive change, same-time reevaluation, falling crossing, and repeated requested pauses. Reuse the existing physical RC independent formula and budget `1e-6 + 1e-4 * abs(expected)`; do not replace analog execution with a fake library.
- [ ] Assert sampled snapshots remain unchanged across same-time update/reevaluation, both crossing directions are observed, final arrival matches the requested rational endpoint, and native vector length remains one while streamed records increase.
- [ ] Commit the physical-test changes as a verification checkpoint, then run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_ngspice_storage.py tests/integration/test_container_sampled_voltage.py -q` from that clean checkout. Both launchers must pass; retain the clean revision and library hash with evidence.
- [ ] Run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_cp_pll_blocks.py tests/integration/test_container_mixed_cli.py -q`. Require unchanged CP/LPF/VCO and mixed RC acceptance on both launchers.
- [ ] Record passing pinned results in the progress ledger and retain the verification-checkpoint commit as the physical coverage deliverable.

### Task 4: Complete immutable closed-loop acceptance

**Files:**
- Reuse unchanged: `tests/integration/test_container_cp_pll_closed_loop.py`, `tests/backend/run_cp_pll_closed_loop.py`, `tests/integration/cp_pll_closed_loop_checks.py`.
- Read-only: `benchmarks/cp_pll/closed_loop_policy.json`, `reference/provenance.json`, `reference/golden/nominal.json`, `reference/golden/continuous.json`.

**Interfaces:**
- Consumes: passing Tasks 1-3 and the existing acceptance harness.
- Produces: six accepted physical runs and unchanged harness reports including revision, images, lock/correlation, repeatability, convergence, RSS, and wall-time evidence.

- [ ] Capture SHA-256 hashes of the policy, reference provenance, and both golden datasets before the run. Confirm a clean tracked checkout and no simulation in progress.
- [ ] Run `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_cp_pll_closed_loop.py -q`. Expect both physical cases and the mandatory-launcher tests to pass. Use short polling intervals for progress communication without overlapping source edits.
- [ ] Inspect each launcher's two nominal reports and convergence report: all must be accepted and locked with the fixed horizon, budgets, timestep policy, canonical artifacts, nominal trace hashes, and resource bounds. Record native/process/container memory distinctly.
- [ ] Verify the captured policy/reference hashes are unchanged. If correlation, synchronization, timeout, memory, or convergence fails, diagnose under the existing policy; no threshold/horizon edits or success claims are permitted.
- [ ] Run existing publication-failure tests in `tests/integration/test_project_cli.py` and `tests/runtime/test_trace_sink.py`; verify failures retain atomic cleanup and existing destinations remain protected.

### Task 5: Whole-regression evidence, review, and checkpoint documentation

**Files:**
- Create: `docs/acceptance/cp-pll-adapted-closed-loop.md`.
- Modify: `benchmarks/cp_pll/README.md`, `README.md`, `docs/PRD.md`, `docs/ROADMAP.md` only where demonstrated checkpoint status changes.
- Update: approved spec status and ignored progress ledger.

**Interfaces:**
- Consumes: passing immutable acceptance and the existing feature branch, including earlier compiler/runtime changes.
- Produces: reviewable evidence for the complete compatibility checkpoint; no M4 CDR or upstream noise/phase equivalence claim.

- [ ] Run `PYTHONPATH=src:. python3 -m pytest -q` from a clean committed checkout. Require all mandatory acceptance cases to pass; explain any unchanged optional host-library skip. Do not edit source while the suite runs.
- [ ] Update acceptance documentation with exact tested revision, command/results, pinned image/tool identities, all six run measurements/resources, immutable hashes, adaptations and limitations. Preserve historical M3 completion and separate M4 scope.
- [ ] Run `git diff --check`, inspect staged paths for generated artifacts, and commit documentation with `docs: record adapted CP-PLL closed-loop acceptance`.
- [ ] Use the required requesting-code-review workflow for a fresh whole-branch review under the preserved Native method. Review earlier sync-step and callback-filter changes as well as new storage code; address substantive findings and rerun only affected checks, broadening if changes warrant it.
- [ ] Report implemented behavior, executed tests, results, known limitations, changed documentation, and suggested next task in Japanese. Keep the branch for review; do not merge or push without authorization.
