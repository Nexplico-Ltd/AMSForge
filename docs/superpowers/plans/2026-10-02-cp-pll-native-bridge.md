# CP-PLL Native Callback Bridge Probe Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Determine whether an isolated C callback bridge preserves CP-PLL output and meets the predeclared short-run throughput threshold.

**Architecture:** A disposable C shared object replaces the existing observation, voltage-source, and sync callback slots, without changing ngspice. An isolated Python subclass installs these pointers once, replays every buffered observation through the existing adapter, and snapshots validated held sources while stopped. Fresh supervised children compare the unchanged scalar baseline with the candidate; production integration is outside this plan.

**Tech Stack:** C11, the pinned ngspice sharedspice header, Python 3.12 ctypes/pytest, existing CP-PLL CLI, and the retained Docker image.

**Spec:** `docs/superpowers/specs/2026-10-02-cp-pll-native-bridge-design.md`, approved after commit `9b9ed9f` on 2026-10-02.

## Global Constraints

- Execute natively in the existing `feature/cdr-external-discontinuity` worktree, as previously selected. Obtain review of this actual plan before implementation.
- All experimental code, tests, binaries, and raw evidence stay under the ignored `.superpowers/sdd/2026-10-02-cp-pll-native-bridge/` directory. Commit only this plan and the eventual measured documentation.
- Read README, PRD, architecture, ADR-016/022, COSIM_PROTOCOL section 9.1, the approved spec, and relevant tests. Provide the AGENTS task summary before coding.
- Runtime source remains `61cac28b4e96af86469323955af8f314d7c49e71`; verify the current runtime/test/benchmark/native-build diff against it is empty. Do not change production code, ngspice exports or patches, solver settings, language/IR, references, or tolerances.
- Preserve all five trace streams, every native observation row, binary64 values/order, Fraction endpoint normalization, A2D/sample holds, D2A validation, and discontinuity notification semantics.
- Candidate and baseline retain one newly created thread per resume. No reusable worker, profiling timers, or owned overlapping heavy jobs.
- Buffer capacity is `min(1024, floor(1048576 / row_bytes))`; its row storage must never exceed 1 MiB. Reject a layout that cannot fit one row.
- Drain on capacity, vector-layout replacement, and every native return, before history release, sync-limit reset, observation consumption, D2A mutation, or successful close.
- Compile with `-std=c11 -O2 -fPIC -shared -fno-fast-math -ffp-contract=off`. Preserve applicable header license notices; do not copy or rebuild solver implementation.
- Child timeout is 120 s. Kill a hung child externally; never raise a timeout into baseline cleanup while native work remains active. This is not production cancellation safety.
- Preserve the 40 us native deck horizon and configured 1800 s budget. Diagnostic CLI horizons alone are 100 ns and 500 ns, with matching 10 ps/2 ps deck and bridge steps.
- Readiness requires semantic/count agreement, bounded storage, and candidate median strictly below baseline and at or below 22.5 s at both steps. Retain every trial, including failures and slow trials.
- A failed probe stops this plan with CP-PLL unresolved. A pass supports a separate production design; it does not qualify CP-PLL or authorize shipping the bridge.

## Review Focus

1. Native vector memory reuse and layout changes must not corrupt queued observations: Task 1 copy/refresh tests and Task 3 ordering test.
2. Signed zero and adjacent double timestamps must retain their bits and existing numeric equality/endpoint behavior: Task 2 source/sync tests and Task 3 endpoint/update tests.
3. Invalid layouts, missing names, and callback exceptions must reject success explicitly: Task 1 validation tests and Task 3 error/publication tests.
4. Active-call mutation, premature close, and a hung native call must not release live pointers or publish success: Task 2 ownership tests and Task 4 supervisor test.
5. A misleading speed result caused by changed inputs/counts, omitted trials, or order must fail verification: Task 4 negative evidence tests.

## File Map and Checkpoints

All paths below are relative to the worktree. In Tasks 1-4, `P` denotes the exact directory `.superpowers/sdd/2026-10-02-cp-pll-native-bridge`; commands expand it explicitly.

| File | Responsibility |
| --- | --- |
| `P/probe_bridge.h`, `P/probe_bridge.c` | Opaque owned context, bounded row copying, native callbacks, held source/sync state, latched errors, counters |
| `P/bridge.py` | Build/provenance, ctypes declarations, copied metadata, synchronous batch replay, context lifetime |
| `P/test_bridge.py` | Deterministic ABI, buffer, held-source, sync, and error fixture tests |
| `P/overlay.py` | Diagnostic shared-library subclass and adapter attachment; native-call and drain barriers |
| `P/test_overlay.py` | Fake native integration, adapter semantic and ordering tests |
| `P/run_child.py` | One baseline/candidate CLI run, identical counters and resource/identity capture |
| `P/measure.py` | Sequential fresh children, external timeout, predeclared run order and retained logs |
| `P/verify.py`, `P/test_evidence.py` | Input/provenance/trace/count checks and median readiness; negative verifier/supervisor tests |
| `P/progress.md`, `P/results/` | Task checkpoints with source hashes and all raw evidence; never staged |
| `docs/acceptance/cp-pll-throughput.md` | Reviewed measured narrative and decision only |

Read existing `tests/backend/test_ngspice_shared.py`, `test_ngspice_cosim_adapter.py`, `tests/backend/run_cp_pll_closed_loop.py`, `tests/integration/cp_pll_closed_loop_checks.py`, and `cp_pll_containers.py`. Reuse their contracts and frozen-input verifier without changing them. Read the prior attribution scripts as examples, but write into P and never overwrite prior evidence.

At each tested task boundary, record the exact command/result and SHA-256 of handwritten probe files in `P/progress.md`. This replaces product commits for the intentionally ignored experiment. Do not force-add prototype code or generated artifacts.

### Task 1: Owned Observation Buffer and ctypes ABI

**Files:** Create `P/probe_bridge.h`, `P/probe_bridge.c`, `P/bridge.py`, and `P/test_bridge.py`.

**Interfaces:**
- C `ProbeBridge` is opaque. `ProbeDrain` is `int (*)(const double *rows, size_t row_count, size_t column_count, void *opaque)`; zero means success. Rows are row-major, time first, followed by selected original-name columns. Pointers are valid only during this synchronous call.
- `ProbeBridge *probe_create(ProbeDrain drain, void *opaque)`; `int probe_destroy(ProbeBridge *ctx)` rejects active use; `int probe_flush(ProbeBridge *ctx)`; `const char *probe_error(ProbeBridge *ctx)` returns NULL or the first latched error.
- `int probe_layout(ProbeBridge *ctx, size_t count, const char *const *names, const unsigned char *selected, const unsigned char *named_time)` copies metadata and drains the previous layout first. Only the native init-data callback may change layout during a native call.
- `probe_send_data` has exactly the pinned `SendData` signature and receives ctx through user_data. It counts every native row and owns every copied double.
- Python `Bridge(*, header: Path, output: Path, on_rows: Callable[[tuple[str, ...], tuple[tuple[float, ...], ...]], None])`; `install_layout(names: tuple[str, ...], selected: frozenset[str]) -> None`; `flush() -> None`; `raise_if_error() -> None`; `close() -> None`; `stats() -> dict[str, int]`.

- [ ] **Step 1: Write buffer/ABI tests.** `test_capacity_boundary_and_partial_flush` asserts ordered replay of 1023/1024/1025 rows and exact capacity for wider rows, including a row over 1 MiB rejecting installation. `test_native_memory_reuse_is_copied` mutates native payload memory after dispatch and compares packed double bytes after drain. `test_layout_refresh_drains_old_names` replaces/reorders names and asserts old rows retain old columns. `test_selected_columns_and_time_match_scalar` covers case normalization, duplicate original names, last scale/time selection, unselected nonfinite values, and required nonfinite values. `test_invalid_layout_latches_error` covers missing time/required columns, inconsistent counts, complex payloads, null required pointers, and unsupported non-ASCII probe names. `test_drain_failure_latches_error` raises from replay and asserts no later successful flush. Compare sizeof/offsetof of callback payload structures with existing ctypes declarations using a tiny compiled fixture.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q .superpowers/sdd/2026-10-02-cp-pll-native-bridge/test_bridge.py`.** Confirm failures describe missing bridge behavior, not unavailable dependencies or broken fixtures.
- [ ] **Step 3: Implement the observation bridge and build binding.** Use the verified pinned `sharedspice.h` from the retained source archive, with explicit include directory; hash it and record compiler version, full flags, source/header/binary hashes. Copy selected columns in native order, retaining duplicate original names for Python's existing last-value dictionary behavior. Scan payload scale flags/named-time exactly as the scalar callback does; reject unfamiliar layouts instead of approximating them. Filter unselected values before finite validation. Allocate only the capacity calculated above, account peak row-buffer bytes, and latch allocation/validation/replay errors. In Python, copy a batch before returning from the drain callback, then synchronously replay it; catch all callback exceptions and return a failure code to C. No native payload/name pointer may survive its callback.
- [ ] **Step 4: Rerun the Task 1 command.** Require all new buffer/ABI tests to pass without bypassing pointer ownership or changing expected values.
- [ ] **Step 5: Record Task 1 checkpoint.** Include actual capacity/peak-byte assertions and compiler/header identity in `P/progress.md`.

### Task 2: Explicit Held Sources and Exact Sync Limiter

**Files:** Extend `P/probe_bridge.h`, `P/probe_bridge.c`, `P/bridge.py`, and `P/test_bridge.py`.

**Interfaces:**
- `int probe_set_sources(ProbeBridge *ctx, size_t count, const char *const *canonical_names, const double *values)` copies the complete validated voltage-source snapshot while stopped.
- `int probe_set_limit(ProbeBridge *ctx, int enabled, double limit)`; `int probe_begin(ProbeBridge *ctx)`; `int probe_end(ProbeBridge *ctx)`. Begin rejects nesting; end drains before releasing active ownership. Mutation/destroy reject active use without altering owned state.
- `probe_get_vsrc` and `probe_get_sync` use exactly the pinned callback signatures. `ProbeStats` contains `uint64_t data_calls, vsrc_calls, sync_calls, drain_calls, peak_buffer_bytes`; `int probe_stats(ProbeBridge *ctx, ProbeStats *out)` copies it. Do not confuse native evaluations with Python entries.
- Python adds `set_sources(values: dict[str, float]) -> None`, `set_limit(limit: float | None) -> None`, `begin() -> None`, and `end() -> None` to `Bridge`.

- [ ] **Step 1: Write numeric/ownership tests.** `test_held_sources_match_scalar` compares packed binary64 output against existing `_on_vsrc` for configured ASCII names/case variants, finite values, and positive/negative zero. Unknown names and duplicate canonical names reject success; no arbitrary provider introspection is allowed. `test_sync_matches_scalar_bits` invokes existing adapter `_limit_sync_step` plus shared `_on_sync` as oracle over active/inactive limits, locations 0/1, retry flags, exact/neighboring limits, delta equal/below/above remaining, negative remaining, and signed zero. `test_active_mutation_and_destroy_rejected` asserts source/limit/state/buffer remain owned during a blocked native call, then permits stopped cleanup. `test_native_counts_are_distinct_from_drains` asserts 1025 data evaluations produce two drains without changing native counts.
- [ ] **Step 2: Run the Task 1 command.** Verify only the new held-source/sync/ownership tests fail for missing behavior.
- [ ] **Step 3: Implement copied source tables, active guards, and callbacks.** Validate canonical names in Python, copy values without signed-zero normalization, and perform ASCII case-insensitive native lookup matching this fixture's names. Unknown source latches an error and writes zero, matching scalar failure output while rejecting overall success. At location 0 with active limit, compute `remaining = limit - actual`; write it only when `remaining > 0 && delta > remaining`; return zero. Preserve native retry/final-time logic outside the bridge. Keep C counter increments free of profiling timers.
- [ ] **Step 4: Rerun all bridge tests.** Require byte-level scalar parity and stopped-state ownership tests to pass.
- [ ] **Step 5: Record Task 2 checkpoint.** Record numeric oracle coverage and helper hashes; no product commit.

### Task 3: Diagnostic Adapter Integration and Drain Barriers

**Files:** Create `P/overlay.py` and `P/test_overlay.py`; use Tasks 1-2 interfaces unchanged.

**Interfaces:**
- `ProbeSharedLibrary(NgspiceSharedLibrary)` overrides `_install_abi`, `_on_init_data`, `load_deck`, `command`, `clear_command_history`, and `close` solely in the diagnostic overlay. Constructor receives the owning adapter and helper path before base initialization.
- `attach(adapter: NgspiceAnalogAdapter, *, helper_path: Path) -> None` sets an adapter-local library factory before initialization. It snapshots that adapter's explicit validated source channels and sync limit, never lambda/provider internals.
- `install_candidate(*, helper_path: Path) -> Callable[[], dict[str, int]]` installs this factory hook for the child only and returns its metric collector. `install_baseline() -> Callable[[], dict[str, int]]` supplies scalar counters and the same supervised per-resume-thread policy without changing scalar callbacks.

- [ ] **Step 1: Write fake-native integration tests.** `test_initial_install_uses_c_function_addresses_once` asserts one Init/Init_Sync invocation and retained function/context references; constructing CFUNCTYPE from an exported C symbol must use its address, never a Python trampoline. `test_resume_refresh_and_final_drain_order` records initial load, each init-data refresh, full/partial drains, history clear, sync reset, sample consumption, and arrival. `test_endpoint_neighbors_and_monotone_filter_preserved` replays exact-limit and neighboring double rows through real adapter `_on_data`, asserting Fraction identities/order. `test_signed_zero_updates_keep_discontinuity_equality` asserts copied bits change while native notification decisions retain existing numeric equality. `test_callback_error_prevents_success_and_close_waits_for_return` injects replay/native errors and a blocked call; successful publication is impossible and quit/destroy never overlap native work. `test_generic_provider_not_eligible` rejects attaching the held-source path outside explicit CP-PLL adapter configuration.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q .superpowers/sdd/2026-10-02-cp-pll-native-bridge/test_overlay.py`.** Confirm failures correspond to absent integration/barriers rather than fixture errors.
- [ ] **Step 3: Implement the diagnostic integration.** Preserve baseline ABI setup, breakpoint/discontinuity functions, and all message/status/exit/init/thread/current-source Python behavior; replace only data/vsrc/sync slots and pass the owned ctx to both Init calls. Do not initialize ngspice twice. Init-data drains old layout, runs the existing Python metadata behavior, and installs copied mapping. The Python binding rejects active layout mutation unless its private init-data callback scope is entered; never expose that exception to ordinary source/limit mutation. Wrap Circuit and every synchronous Command with stopped snapshot, begin, native invocation, returned-call end/drain, then error propagation. Reject background commands in this single-session probe. A latched callback error prevents successful publication, but must not prevent stopped native quit; cleanup retains the original error and releases pointers only after quit returns. Drain before history clearing and before close; destroy only after native quit returns. Retain every CDLL, callback, helper, context, adapter, and drain reference until that point.
- [ ] **Step 4: Retain the existing per-resume thread creation in both variants.** In the supervised child, use an unbounded join for that single synchronous call rather than the unsafe internal timeout cleanup. Forward its exception only after return; count actual thread starts and resume calls. The parent alone enforces 120 s. Preserve source validation, notification ordering, Fraction logic, sample consumption, and sink serialization in production methods.
- [ ] **Step 5: Run bridge/overlay tests and existing focused suites.** Run `env PYTHONPATH=src:. pytest -q .superpowers/sdd/2026-10-02-cp-pll-native-bridge/test_bridge.py .superpowers/sdd/2026-10-02-cp-pll-native-bridge/test_overlay.py tests/backend/test_ngspice_shared.py tests/backend/test_ngspice_cosim_adapter.py tests/backend/test_ngspice_storage.py tests/backend/test_ngspice_discontinuity.py`. All applicable host tests must pass; document native-only skips.
- [ ] **Step 6: Record Task 3 checkpoint.** State that timeout handling is only external probe containment, not a repaired production lifecycle.

### Task 4: Supervised Matrix, Independent Evidence Review, and Stop Decision

**Files:** Create `P/run_child.py`, `P/measure.py`, `P/verify.py`, and `P/test_evidence.py`; retain all results in P; update `docs/acceptance/cp-pll-throughput.md` after review.

**Interfaces:**
- `run_child.py --variant baseline|candidate --step-ps 10|2 --horizon-ns 100|500 --helper PATH --output PATH` runs exactly one CLI child and writes `resources.json` alongside its five raw traces/output manifest.
- `supervise(command: list[str], output: Path, *, timeout_seconds: float = 120) -> dict[str, object]` records launch order/status, kills and waits on timeout, and retains stdout/stderr/partial output without marking success.
- `verify_matrix(root: Path) -> dict[str, object]` rereads raw files and produces `readiness.json`, containing per-step all-trial provenance, trace/count agreement, medians, buffer compliance, and `ready`. Missing/failed runs are failures, never excluded samples. `measure.py --output PATH --helper PATH` exits zero only if readiness passes at both steps.

- [ ] **Step 1: Write negative evidence/supervisor tests.** `test_verifier_rejects_changed_inputs_or_native_identity` changes deck/bridge/policy/source/helper/native hashes or manifest horizons. `test_verifier_rejects_count_or_trace_mismatch` mutates each of the five streams and numerical counts. `test_verifier_rejects_missing_failed_or_reordered_trials` deletes a trial, inserts timeout, or changes variant order. `test_readiness_uses_all_trials_and_both_steps` covers equal/slower medians, the inclusive 22.5 s bound, and one-step-only improvement. `test_supervisor_kills_hung_child_without_success` uses a controllable blocking child and a short test timeout, asserting process exit, retained diagnostics, and no success publication. Assert scalar/candidate resume and thread counts are equal and bridge evaluation counts, not drain counts, equal scalar numerical counts.
- [ ] **Step 2: Run `env PYTHONPATH=src:. pytest -q .superpowers/sdd/2026-10-02-cp-pll-native-bridge/test_evidence.py`.** Confirm new verifier/supervisor tests fail for absent behavior.
- [ ] **Step 3: Implement child capture and verification.** Reuse `verify_frozen_inputs` from the existing frozen CP-PLL checks. Hash actual runtime input files, original frozen files, tracked runtime tree, header/compiler/helper/overlay scripts, image and native library; compare identities across trials, allowing only declared variant and step/horizon differences. Check manifests using exact Fraction values, not rounded text. Record wall/user/system time, parent peak RSS, Python/OMP identity, before/after load/cgroup quotas/throttling, all numeric native counts, remaining Python callback counts, init/resume/thread counts, drain counts, and buffer peak bytes. Ignore elapsed-time-dependent message counts for equality, but retain them. Instrument both variants with comparable counters and no callback-body timers.
- [ ] **Step 4: Rerun verifier/supervisor tests plus bridge/overlay tests.** Require all deterministic probe tests to pass before launching native measurements.
- [ ] **Step 5: Establish native 100 ns parity at both steps.** Use fresh baseline then candidate children at 10 ps, then at 2 ps. Mount the current runtime source read-only in retained Docker image `localhost/amsforge-cp-pll-ci:docker-61cac28b4e96` and require image ID `sha256:56cce87b4aee5f57f25c1f186921f6f19221213fe515ad973ec3ce70754b32cc`, native SHA-256 `a7aa9a9739110985b41d356f0494efb7bd56fab156f85b51c89f586309dee39e`, and `OMP_NUM_THREADS=1`. Build/test the helper with that image's compiler/Python; capture the exact Docker invocation in progress. Compare all five streams byte-for-byte, data/vsrc/isrc/sync/init counts, resumes, and actual thread starts. Compare fresh scalar traces to the retained stable 100 ns baseline as an additional check. Stop before speed trials on any failure.
- [ ] **Step 6: Execute three 500 ns pairs per step sequentially.** For each step use pair 0 baseline/candidate, pair 1 candidate/baseline, pair 2 baseline/candidate. No owned build/test/simulation overlap. Keep the same identities, fixture adaptation and external supervisor; record all 12 children. Do not rerun selectively to replace unfavorable measurements.
- [ ] **Step 7: Reread all evidence and calculate the decision.** Run the verifier independently from the launcher. Require every comparison and buffer bound, then evaluate both medians without dropping trials: `candidate < baseline` and `candidate <= 22.5`. Any timeout, missing provenance, mismatch, or failed step sets overall `ready=false` and stops production advancement.
- [ ] **Step 8: Obtain the already requested final independent review.** Use `superpowers:requesting-code-review` on the handwritten probe, tests, and complete retained evidence; explicitly request scrutiny of callback address installation, ownership/barriers, scalar parity and matrix integrity. Correct substantive findings with focused revalidation; do not quietly replace speed trials. Document revisions and why any complete new matrix is needed.
- [ ] **Step 9: Record the reviewed measurements and limitation.** Update only `docs/acceptance/cp-pll-throughput.md` with all trial walls/medians, semantic/count/buffer results, provenance and raw-evidence location, review outcome, and the predeclared decision. On failure state CP-PLL unresolved; on success propose the separate production design required by the spec. Neither outcome claims full qualification or fixes foreground timeout cleanup. Run `git diff --check`, verify only intended documentation is staged, and commit with `docs: record native callback bridge feasibility measurements`.

## Plan Self-Review and Handoff

Spec coverage: Task 1 owns complete row copying and bounded storage; Task 2 owns explicit held state and scalar sync parity; Task 3 owns ABI installation and drain/lifetime integration; Task 4 owns provenance, supervision, paired measurement, independent review, and the stop gate. All five Review Focus conditions have named tests. Existing thread creation, native identities, and qualification constraints remain explicit; no production deliverable is hidden after a passing experiment.

Review this plan before executing Task 1. Preserve the previously selected native execution method in this session. The plan's completion means a retained, reviewed feasibility decision, not a fixed or qualified CP-PLL.
