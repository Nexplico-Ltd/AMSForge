# M7.2 Recording Re-read Fast Path Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut the post-run recording re-read so `event-probes-16` reaches the frozen ratio of 0.90 or below, with identical accept/reject behavior.

**Architecture:** In `strict_document`'s JSON branch, skip the recursive structure walk when two cheap text bounds prove it cannot raise. Cache the observation field-name set at import. A frozen-reference differential test guards equivalence.

**Tech Stack:** Python 3.12, pytest, `scripts/nix-run`.

**Spec:** `docs/superpowers/specs/2026-12-20-m72-recording-decode-fast-path-design.md`

## Global Constraints

- Work on branch `m72-decode-skip-walk`, never on `main`. English only in code, comments and commits.
- Never skip, sample or weaken a validator; the re-read, digest check and every per-row check stay.
- Same accepted/rejected set, same error class, code and message for every input. YAML always walks.
- Never change frozen targets, tolerances or reference data. Recorded bytes must not change.
- Keep the change only if the paired event ratio is at most 0.90 and the mixed scenario does not regress; otherwise revert the source change and record the result (as the 2026-12-19 attempt did).
- Run Python through `scripts/nix-run`; set `PYTHONPATH=src` inside the `bash -c` string.
- Every commit ends with the trailers `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01G6mCSXG7PxPF3x4t4Qx57p`.

## Review Focus

- A row of exactly 100,000 characters, or exactly 128 `[`/`{` characters, takes the shortcut; 100,001 or 129 takes the walk and raises as before.
- Brackets and braces inside JSON strings only push a row toward the walk, never past a limit silently.
- Duplicate keys, `NaN`/`Infinity` and invalid UTF-8 still fail in the parse stage, before the shortcut is considered.
- YAML documents and the 13 other `strict_document` call sites keep identical behavior.
- A multi-byte character count: bounds use `len(text)` in characters, which is at most the byte length, so they stay conservative.

---

### Task 1: Skip the structure walk when it cannot fire

**Files:**
- Modify: `src/amsforge/probes/recording/policy.py` (`strict_document`)
- Modify: `src/amsforge/probes/recording/codec.py` (`decode_observation`)
- Test: `tests/probes/test_decode_equivalence.py`

**Interfaces:**
- Produces: `policy._walk_needed(text: str) -> bool`, true when `len(text) > 100000` or `text.count('[') + text.count('{') > 128`.
- Produces: `codec._OBSERVATION_NAMES: frozenset[str]`, the field names of `Observation`, computed once at import.

- [ ] **Step 1: Create the branch check.** Run `git branch --show-current`. Expected: `m72-decode-skip-walk`.
- [ ] **Step 2: Write the failing tests** in `tests/probes/test_decode_equivalence.py`:
  - `test_walk_needed_at_the_bounds`: `_walk_needed('[' * 128)` is False; `_walk_needed('[' * 129)` is True; `_walk_needed('{' * 64 + '[' * 64)` is False and one more bracket is True; `_walk_needed('0' * 100000)` is False; `_walk_needed('0' * 100001)` is True; a typical observation line from `lines()` is False; brackets inside a string literal are counted (`_walk_needed('"' + '[' * 129 + '"')` is True).
  - `test_the_shortcut_never_changes_a_verdict`: for every row in `corpus_lines()` plus the parametrized limit documents already in this file, `outcome(strict_document, ...)` equals `outcome(reference_strict_document, ...)` (extend the existing parametrize list with `b'{"a":[' * 64 + b'1' + b']}' * 64` at depth 128/129 and a 100,000-character string value document).
- [ ] **Step 3: Run RED.** `scripts/nix-run bash -c "PYTHONPATH=src python -m pytest -q tests/probes/test_decode_equivalence.py"`. Expected: the new `_walk_needed` test fails with `ImportError`/`AttributeError`; existing tests pass.
- [ ] **Step 4: Implement** `_walk_needed` in `policy.py` and, in the JSON branch of `strict_document`, run the existing `visit(data)` only when `format != 'json' or _walk_needed(text)`. Leave `visit` and every limit unchanged. In `codec.py`, add `_OBSERVATION_NAMES = frozenset(field.name for field in _OBSERVATION_FIELDS)` and use it in `decode_observation` in place of `{field.name for field in fields(Observation)}`.
- [ ] **Step 5: Run GREEN.** The command from Step 3 plus `scripts/nix-run bash -c "PYTHONPATH=src python -m pytest -q tests/probes tests/performance/test_compare.py"`. Expected: 0 failed.
- [ ] **Step 6: Commit** `perf: skip the recording structure walk when its limits cannot fire`.

### Task 2: Measure, decide and record

**Files:**
- Modify: `docs/acceptance/m72-trace-recording.md` (append an addendum)

- [ ] **Step 1: Byte identity.** Run the two-scenario matrix config at `$CLAUDE_JOB_DIR/tmp/m72/two.json` (create it from `scripts/performance/baseline.json` keeping only `event-probes-16` and `mixed-probes-16` if absent) on the branch head: `scripts/nix-run bash -c "export PYTHONPATH=.:src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1; python -m scripts.performance.runner --config $CLAUDE_JOB_DIR/tmp/m72/two.json --output-dir $CLAUDE_JOB_DIR/tmp/m72/out/after1"`. Expected: every trial `success`. Compare `probe-observations.ndjson.gz` and `probe-recording.json` of `event-probes-16-ordinary-1` against the same trial in `out/main-smoke1`; Expected: identical SHA-256.
- [ ] **Step 2: Bracketing run.** Re-run the same matrix on a worktree of `origin/main` into `out/before2`, so drift between runs is visible. Compute ordinary wall medians for both scenarios in `after1`, `before2`, `control1`, `main-smoke1`.
- [ ] **Step 3: Decide.** Keep only if the `after1`/`control1` event ratio is at most 0.90 and the `after1` mixed median is not above `before2` by more than its observed spread; also report the gain against `before2`. Expected: event ratio about 0.84. If the rule fails, `git revert` the Task 1 commit, keeping the tests.
- [ ] **Step 4: Record.** Append an addendum to `docs/acceptance/m72-trace-recording.md` with the table of medians and ratios, the environment (Nix, i3-9100F, Python event arm, not the formal matrix), the decision, and the statement that M7.2 formal acceptance still needs the Docker/Podman matrix. Do not change the document's status line or the targets.
- [ ] **Step 5: Full suite.** `scripts/nix-run python -m pytest -q -p no:cacheprovider -k "not cdr" --ignore=tests/container --ignore-glob="tests/integration/test_container*"`. Expected: 0 failed; name any failure.
- [ ] **Step 6: Commit** `docs: record the M7.2 recording re-read measurement`.
