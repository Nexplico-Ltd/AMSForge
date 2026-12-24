# Recording Replay Decode Fast Path Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut the parent's observation-replay time by about 0.1 s with identical accept/reject behavior.

**Architecture:** Three semantics-preserving edits (inline scalar handling in `strict_document`'s walk, hoisted constants in `decode_observation`, a precompiled signal-id pattern in `validate_observation`), pinned by a differential test against a frozen copy of the old code.

**Tech Stack:** Python 3.12, pytest, `scripts/nix-run`.

**Spec:** `docs/superpowers/specs/2026-12-19-recording-replay-decode-fast-path-design.md`

## Global Constraints

- No schema, format or error-message change: same exception class, `code` and message for every input.
- No weakening, sampling or skipping of any validator (AGENTS.md hard rules).
- Documents, comments and commit messages in English. Commit trailers: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01G6mCSXG7PxPF3x4t4Qx57p`.
- Run tests through `scripts/nix-run`. Branch: `recording-decode-fast-path`. Do not push or merge without being asked.
- Revert rule: if the measured end-to-end gain is under 0.05 s, revert the source change and record it as not worthwhile.

## Review Focus

- Depth boundary: a scalar at nesting depth exactly 128 passes and at 129 is rejected (inlined scalar handling must keep the child-depth check).
- Node-count boundary: 100,000 nodes pass, 100,001 fail, with scalars counted.
- Duplicate keys, `NaN`/`Infinity`, invalid UTF-8 and non-object lines keep their current error class and message.
- Other `strict_document` callers (policy, plan, manifest, identity) behave identically, since the change is shared.

---

### Task 1: Differential equivalence test (oracle)

**Files:**
- Create: `tests/probes/test_decode_equivalence.py`

**Interfaces:**
- Consumes: `amsforge.probes.recording.codec.{decode_observation, encode_observation, validate_observation}`, `amsforge.probes.recording.policy.strict_document`, `amsforge.probes.recording.model.{Observation, RecordingError}`.
- Produces: `reference_strict_document(content, *, format, source_path)` and `reference_decode_observation(content)`, verbatim copies of the pre-change code, labelled as the oracle; `outcome(fn, *args)` returning `('ok', value)` or `('error', type, code, message)`.

- [ ] **Step 1: Write the oracle copies and the corpus builder.** Copy the current `strict_document` (JSON branch only is enough, keep its error mapping) and `decode_observation` bodies into the test file, calling the production `validate_observation`, `rational` and `fail`. Build the corpus from `encode_observation` rows covering `event_value` (initial and event_commit), `bridge_value`, `voltage` (accepted and requested), integer and real values, and rows with references; then derive mutations: delete each field; add an unknown field; duplicate a key (raw bytes); replace each field's value with each of `None, True, 0, -1, 1.5, "x", [], {}, [[]]`; `NaN` and `Infinity` literals; nesting depth 128, 129 and 130; node counts 99,999, 100,000 and 100,001; invalid UTF-8; empty line; top-level list; a record over 1 MiB.
- [ ] **Step 2: Write the equivalence tests.** `test_decode_matches_the_reference_on_every_input` asserts `outcome(decode_observation, line) == outcome(reference_decode_observation, line)` for every corpus line; `test_strict_document_matches_the_reference_at_the_limits` does the same for `strict_document` on the depth and count boundary inputs. Also `test_the_corpus_exercises_both_verdicts` asserting at least 20 accepted rows and 100 rejected rows, so the test cannot pass vacuously.
- [ ] **Step 3: Write the harness self-check.** `test_the_harness_detects_a_divergence`: monkeypatch `codec.validate_observation` to a no-op and assert the equivalence comparison reports a difference on at least one corpus line.
- [ ] **Step 4: Run.** `scripts/nix-run python -m pytest tests/probes/test_decode_equivalence.py -q`. Expected: all pass against the unmodified code (the oracle equals production today); the self-check proves the harness can fail.
- [ ] **Step 5: Commit** (`git add` the test file; message `test: pin recording decode behavior against a frozen reference`).

### Task 2: The three edits

**Files:**
- Modify: `src/amsforge/probes/recording/policy.py` (`strict_document.visit`), `src/amsforge/probes/recording/codec.py` (`decode_observation`, `validate_observation`)

**Interfaces:**
- Consumes: Task 1's equivalence tests as the guard.
- Produces: unchanged public signatures; new module constants `_OBSERVATION_NAMES: frozenset[str]`, `_REQUIRED_FIELDS: frozenset[str]`, `_SIGNAL_ID: re.Pattern` in `codec.py`.

- [ ] **Step 1: Time the baseline.** Run the replay timing script on a recording produced by the gate workload and note the best-of-5 `iter_observations` time (about 0.248 s expected).
- [ ] **Step 2: Inline scalars in `visit`.** For each child that is not a `dict` or `list`, do `count += 1` and raise the same `ValueError('configuration nesting or expansion limit')` when `depth + 1 > 128 or count > 100000`, otherwise continue; containers still recurse through `visit(child, depth + 1)`.
- [ ] **Step 3: Hoist constants.** In `codec.py` define `_OBSERVATION_NAMES`, `_REQUIRED_FIELDS` and `_SIGNAL_ID = re.compile(r'sig_[0-9a-f]{64}')` once at module level and use them in `decode_observation` and `validate_observation` (use `_SIGNAL_ID.fullmatch(...)`).
- [ ] **Step 4: Run the guards.** `scripts/nix-run python -m pytest tests/probes -q` plus the recording-related test directories found by `grep -rl "recording" tests`. Expected: all pass, including the equivalence tests.
- [ ] **Step 5: Time again** and confirm the replay dropped. If the replay gain is under 0.05 s, stop and revert per the revert rule.
- [ ] **Step 6: Commit** (`perf: cheaper observation decode with identical verdicts`).

### Task 3: Measure, record, verify

**Files:**
- Modify: `docs/acceptance/m82-boundary-measurement.md` (add an addendum)

- [ ] **Step 1: End-to-end A/B.** 10 alternating pairs on the gate workload, baseline tree `main` against the branch, same method as the earlier addenda. Report medians, paired difference and pairs-positive.
- [ ] **Step 2: Full suite before merge.** `scripts/nix-run python -m pytest -q -p no:cacheprovider -k "not cdr" --ignore=tests/container --ignore-glob="tests/integration/test_container*"`. Expected: 0 failed. Name any failure.
- [ ] **Step 3: Record the addendum** (replay breakdown, A/B result, suite result, the revert rule's outcome) and commit.
