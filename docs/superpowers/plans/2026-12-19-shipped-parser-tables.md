# Shipped Parser Tables Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Load committed, canonically verified Lark LALR tables instead of building them, saving about 0.2 s per CLI process.

**Architecture:** A generator script produces `Lark.save()` blobs plus a metadata JSON; `frontend/parser._parser` loads them when the Lark version, grammar hash and blob hash all match and otherwise builds as today; a canonical-form hash proves the committed blobs belong to the grammar.

**Tech Stack:** Python 3.12, Lark 1.3.1, pytest, `scripts/nix-run`.

**Spec:** `docs/superpowers/specs/2026-12-19-shipped-parser-tables-design.md`

## Global Constraints

- No change to parse results, positions or errors; no runtime cache writes; the parser must still work when tables are missing, stale or foreign.
- Never weaken a test to make it pass; the staleness test must fail when `grammar.lark` changes without regeneration.
- Documents, comments and commit messages in English. Commit trailers: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01G6mCSXG7PxPF3x4t4Qx57p`.
- Run tests through `scripts/nix-run`. Branch: `parser-tables`. Do not push or merge without being asked.
- Revert rule: if the measured end-to-end gain is under 0.1 s, do not merge.
- Spike reference (throwaway, in the job tmp directory `spike/`): `canon.py` (state/rule canonicalization), `rest.py` (lexer, rules and options hashing), `equiv.py` (built-versus-loaded corpus check).

## Review Focus

- Grammar edited without regenerating: the staleness test must fail with a message naming the regeneration command.
- Lark version differs from the recorded one: the parser still works by building, and no blob is loaded.
- A blob whose bytes are altered (hash mismatch) or truncated is never passed to `Lark.load`.
- Two threads calling `_parser` concurrently still build or load exactly once per start rule.
- Wheel and sdist contain the blobs and metadata; a wheel without them still imports and parses.

---

### Task 1: Canonical form and generator

**Files:**
- Create: `scripts/parser_tables.py`, `tests/frontend/test_parser_tables.py` (canonical and generator tests only in this task)

**Interfaces:**
- Produces: `canonical_sha256(blob: bytes) -> str` (hash of the canonical form of a `Lark.save()` blob: tokens by name, states breadth-first from each start state with edges sorted by token name, reduce actions keyed by resolved rule content, plus resolved lexer configuration, rules and options); `build_blob(start: str, grammar: str) -> bytes` (builds with `parser="lalr", propagate_positions=True` and returns `Lark.save()` bytes); `generate(directory: Path) -> dict` (writes `parser-tables-<start>.bin` for `compilation_unit` and `start` and `parser-tables.json` with `{"format": 1, "lark_version", "grammar_sha256", "tables": {start: {"file", "sha256", "canonical_sha256"}}}`, returns the metadata); `check(directory: Path) -> list[str]` (problems found; empty means fresh); `main(argv) -> int` with `--check` and an optional output directory, default `src/amsforge/frontend`.
- Consumes: Lark's pickle layout (`{'data', 'memo'}`; `data['parser']['parser']` holds `tokens`, `states`, `start_states`, `end_states`).

- [ ] **Step 1: Write the failing tests.** `test_canonical_hash_is_identical_across_builds_and_processes` (two in-process builds, plus one blob built in a subprocess with a different `PYTHONHASHSEED`, all give the same hash); `test_canonical_hash_changes_when_the_grammar_changes` (append an unused rule to the grammar text); `test_generate_then_check_is_clean` (generate into `tmp_path`, `check` returns `[]`, metadata has format 1 and the installed Lark version); `test_check_reports_a_modified_grammar_hash_and_a_corrupt_blob` (edit one byte of a blob, edit the recorded grammar hash; each yields a named problem).
- [ ] **Step 2: Run to verify they fail.** `scripts/nix-run python -m pytest tests/frontend/test_parser_tables.py -q`. Expected: FAIL with import errors for `scripts.parser_tables`.
- [ ] **Step 3: Implement `scripts/parser_tables.py`** as specified in Interfaces, porting the spike's canonicalization.
- [ ] **Step 4: Run to verify they pass.** Same command. Expected: PASS.
- [ ] **Step 5: Commit** (`feat: generate and canonically verify Lark parser tables`).

### Task 2: Loader and guards

**Files:**
- Modify: `src/amsforge/frontend/parser.py` (`_parser`)
- Generate and commit: `src/amsforge/frontend/parser-tables-compilation_unit.bin`, `parser-tables-start.bin`, `parser-tables.json` (via `python -m scripts.parser_tables`)
- Test: `tests/frontend/test_parser_tables.py`

**Interfaces:**
- Consumes: Task 1's `generate`, `canonical_sha256`, `check`.
- Produces: `parser._load_tables(start: str, grammar: str) -> Lark | None` (returns `None` on any mismatch or error, never raises); `_parser(start)` unchanged in signature and memoization.

- [ ] **Step 1: Write the failing tests.** `test_staleness_the_shipped_tables_match_the_grammar` (metadata grammar hash equals the SHA-256 of `grammar.lark`; for each start rule the canonical hash of a fresh build equals the recorded hash and the canonical hash of the committed blob; the failure message names `python -m scripts.parser_tables`); `test_loaded_parser_is_used_when_the_metadata_matches` (clear `_PARSERS`, patch `Lark.__init__` to raise, `_parser('compilation_unit')` still returns a parser); `test_loaded_and_built_parsers_agree_on_real_sources` (equal trees or equal error type and message on `tests/**/*.va`, `*.vams`, `*.v` and project fixtures, at least 100 files); fallback tests that each assert a working parser and that `Lark.load` is not called with the bad bytes: grammar hash mismatch, different `lark.__version__`, one altered blob byte, missing blob, malformed JSON; `test_concurrent_first_calls_load_once` (8 threads, `Lark.load` counted).
- [ ] **Step 2: Run to verify they fail.** Expected: FAIL (no blobs, no loader).
- [ ] **Step 3: Generate the artifacts** with `scripts/nix-run python -m scripts.parser_tables`, and mark `*.bin` as binary in `.gitattributes`.
- [ ] **Step 4: Implement `_load_tables` and call it from `_parser`** before building; keep the lock and memoization.
- [ ] **Step 5: Run the new tests and `tests/frontend`.** Expected: PASS.
- [ ] **Step 6: Commit** (`perf: load shipped LALR tables instead of building them`).

### Task 3: Packaging and release checks

**Files:**
- Modify: `pyproject.toml`, `scripts/release/package_check.py` (wheel `required`, sdist `required`), `scripts/release/package_smoke.py`, `tests/release/test_package_smoke.py`

- [ ] **Step 1: Extend the failing release tests** to require the two blobs and `parser-tables.json` in the wheel and sdist members and in the installed-package probe; run `scripts/nix-run python -m pytest tests/release -q`. Expected: FAIL.
- [ ] **Step 2: Add the files to `[tool.setuptools.package-data]` and the required-member lists.** Run the release tests again. Expected: PASS.
- [ ] **Step 3: Add a test that a package without the artifacts still parses** (simulate by pointing the loader at an empty directory). Expected: PASS via fallback.
- [ ] **Step 4: Commit** (`build: ship the parser tables in the wheel and sdist`).

### Task 4: Measure, document, verify

**Files:**
- Modify: `docs/DECISIONS.md` (ADR-042), `docs/acceptance/m82-boundary-measurement.md`, contributor note in `docs/` where grammar changes are described (find with `grep -rn grammar.lark docs`)

- [ ] **Step 1: End-to-end A/B**, 10 alternating pairs on the gate workload, baseline `main` against the branch, same method as the earlier addenda. Report medians, paired difference and pairs positive. Apply the revert rule.
- [ ] **Step 2: Write ADR-042 and the acceptance addendum**, and the grammar-change instruction; run `scripts/nix-run python -m pytest tests/docs -q`.
- [ ] **Step 3: Full suite before merging.** `scripts/nix-run python -m pytest -q -p no:cacheprovider -k "not cdr" --ignore=tests/container --ignore-glob="tests/integration/test_container*"`. Expected: 0 failed; name any failure.
- [ ] **Step 4: Commit the documentation.**
