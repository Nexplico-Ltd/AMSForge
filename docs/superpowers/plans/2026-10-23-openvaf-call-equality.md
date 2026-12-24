# OpenVAF Call Equality Correction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Correct the pinned OpenVAF optimizer's call equality so distinct voltage inputs cannot be merged on a hash-table collision, then complete the native comparison development smoke.

**Architecture:** Apply a small, separately hashed patch to the existing pinned OpenVAF source. Keep compiler semantics, native event execution and ngspice policy unchanged. Rebuild the tool, retain provenance and create fresh development evidence rather than reusing failed attempts.

**Tech Stack:** Rust/Cargo 1.75.0, pinned OpenVAF 23.5.0 source and LLVM 16, Python/pytest, existing Docker/Podman tools and comparison harness.

**Spec:** [Authorized correction scope and physical blocker](../../handoffs/2026-10-23-cp-pll-repeatability.md), PRD US-3 determinism, and the approved comparison design.

## Global Constraints

- Keep upstream revision `2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f` and its locked dependency versions.
- Preserve all CP goldens, numeric tolerances, 40 us/10 ps nominal settings, 1800-second production limits and 512 MiB resource scopes.
- Never select or retry a compilation based on a successful waveform or a known binary hash.
- Keep old images, frozen inputs, failed trials and diagnostic models unchanged.
- No official performance run, default change, migration acceptance, merge or push.

## Review Focus

- Calls with the same function and different arguments must compare unequal.
- Calls with different functions and the same arguments must compare unequal.
- Identical calls must still compare equal; optimization is not disabled wholesale.
- A missing or changed semantic patch must fail build-input verification.
- Short or fixed-model diagnostic success cannot qualify the full physical matrix.

## Diagnosis already established

The pinned `GVNExpression::eq` Call arm obtains both payloads from `self` instead
of obtaining the second from `other`. Good and bad OSDI artifacts have identical
Verilog-A source SHA but different generated code. The bad `eval_0` computes both
capacitor reactive residuals from the same node voltage. Diagnostic replay of
the good OSDI produces the good waveform in P/H/N; replay of the bad OSDI produces
the same bad waveform in all three. Sixty additional unmodified compilations
were successful, so mere repeated success is not a sufficient regression.

### Task 1: Direct optimizer regression and minimal semantic patch

**Files:** Create `docker/toolchain/openvaf-gvn-call-equality.patch`, containing the source correction and upstream Rust tests; use task-local verified upstream source for RED/GREEN execution.

- [x] Add direct call-expression equality tests covering distinct arguments, distinct functions, identical calls, empty argument lists and argument-list length differences.
- [x] Run the tests against the unchanged pinned optimizer and observe the intended failures without relying on random hash seeds.
- [x] Change only the second payload lookup to `other.payload.call()` and rerun the optimizer crate suite.
- [x] Generate an exact-context patch containing the correction and tests; retain RED/GREEN logs and commit.

### Task 2: Locked build and installed provenance

**Files:** Modify `docker/toolchain.lock.json`, `docker/toolchain.py`, `docker/toolchain/build-openvaf.sh`, `docker/toolchain/Dockerfile`, and `tests/container/test_toolchain_lock.py`.

- [x] Write lock/build regression tests for missing or malformed `gvn_patch_sha256`, patch-input digest changes and installed patch provenance.
- [x] Run to RED; require the new semantic patch digest, verify it before application, apply with zero fuzz, execute its upstream regression, and install the patch alongside tool notices.
- [x] Run focused toolchain tests and docs/license checks; do not alter existing pins or unrelated tools.
- [x] Build corrected OpenVAF with the pinned compiler/dependencies/LLVM and retain source, patch, test, dependency and binary evidence.

### Task 3: Corrected-tool physical verification and fresh development freeze

**Files:** Task-local artifacts and existing comparison configuration only, plus regression tests justified by any actual defect.

- [x] Build/register a new immutable image in both launchers with the corrected tool and exact installed record; preserve the previous image.
- [x] Run short P/H/N repeats through worker and CLI sequentially in both launchers, checking all scientific output rather than exit codes alone.
- [x] Create new captures/freezes with explicit shipping revisions and current source identity; no relabeling of old evidence.
- [x] Run all 160 combinations on Docker, then all 160 on Podman, retaining failures and original limits. Manage storage between launchers with verified archives only if needed.

### Task 4: Review and continuation documentation

**Files:** `docs/PERFORMANCE.md`, native handoffs, appropriate toolchain documentation, and this plan's status.

- [x] Run practical regressions for toolchain validation, backend compiler integration and the comparison harness; preserve unrelated baseline failures explicitly.
- [x] Request one fresh whole-change review of this correction, address actual findings with RED/GREEN evidence, and run relevant checks.
- [x] Record actual physical counts, identities, remaining gaps and the final test evidence. Keep Task 9 open unless the mandatory matrix passes.
- [x] Commit only authored source/tests/docs, with no external sources, binaries or generated evidence staged.

## Completion evidence

All tasks completed. Direct optimizer regression: five expected failures before
the correction, full crate 13 passed after; pinned release six new tests passed.
Relevant Python regressions 228 passed, one optional-environment skip. Whole-change
review found one two-job limit issue; its actual build-script regression passed
after RED/GREEN correction. Required Docker 160/160 and Podman 160/160 attempts
passed with zero scientific mismatches. The initial Podman ambient-key failure
was preserved and resolved with a separate actual-environment development freeze.
See the linked correction handoff for identities, archives and remaining Task 14
qualification scope. Final documentation checks are recorded in the execution ledger.
