# Agent Skill (amsforge-harness) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a new `amsforge-harness` agent skill whose helper enforces human-owned-file locks, stage order and an attempt limit around `amsforge ... --format envelope`, and package both skills in the wheel and sdist with an explicit `amsforge skill install`.

**Architecture:** Skill sources move to `src/amsforge/agent_skills/` (package data). The helper is one stdlib-only script that never imports `amsforge`; it calls `[python, -m, amsforge, ...]` and wraps each envelope with a deterministic `harness` block. `amsforge skill list|install` copies packaged skills to a user-named directory.

**Tech Stack:** Python 3.11 stdlib, argparse, setuptools package-data, pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-agent-skill-design.md`

## Global Constraints

- Docs, comments, commit messages in English. Two-line license header on every new `.py` (`tests/docs/test_license_headers.py`); copy it from any existing file.
- Run tests with `PYTHONPATH=src:. python3 -m pytest`. `docs/superpowers/` is gitignored: use `git add -f` for plan/spec files. Work on a branch `agent-skill`, never on `main`.
- Helper: Python 3.11 stdlib only, no `import amsforge`, deterministic output (no timestamps, no random ids), canonical JSON (`json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` plus a trailing newline) on stdout, nothing on stderr except uncaught bugs.
- Default timeouts: 120 s for analyze, compile, check; 600 s for simulate. Default `--max-attempts` 8.
- Helper exit code: 0 when `harness.next` is `proceed`, `fix_model` or `done`; 2 when `stop_human`.
- `amsforge skill install` exit codes: 0 success, 2 everything else; no default destination.
- Existing `amsforge-diagnostics` behavior, the text CLI and envelope schema 1.0 do not change.
- Helper codes (all added to the `docs/LOOP_CONTRACT.md` registry): `HAR-LOCK`, `HAR-ORDER`, `HAR-ATTEMPTS`, `HAR-MODEL-CHANGED`, `HAR-CLOSED`, `HAR-TIMEOUT`, `HAR-ENVELOPE`, `HAR-SESSION`, `HAR-INPUT`.

## Review Focus

- A spec that lists a reference file missing, a symlink or outside the spec's directory: `init` fails with `HAR-INPUT`, no session directory is left behind.
- A locked file replaced by byte-identical content stays `ok`; deleted, truncated or a new reference added to the spec is `HAR-LOCK` naming the role and path.
- `--model` that is missing, a directory, a symlink, or equal to a locked file: `HAR-INPUT`, no attempt consumed.
- Child output that is empty, non-JSON, huge, not UTF-8, or an envelope with an unknown future `schema_version` major: `HAR-ENVELOPE`, `stop_human`, bounded excerpt in the diagnostic, state still consistent.
- A timeout or crash mid-stage leaves the attempt counted and the stage recorded as not `ok`; the next call is refused or restarts at `analyze`, never skipping ahead.

---

### Task 1: Move the skills into the package and ship them

**Files:**
- Move: `skills/amsforge-diagnostics/` → `src/amsforge/agent_skills/amsforge-diagnostics/` (use `git mv`)
- Create: `src/amsforge/agent_skills/__init__.py` (license header only)
- Modify: `pyproject.toml`, `MANIFEST.in`, `scripts/release/package_check.py`, `scripts/release/package_smoke.py`, `tests/agent/test_diagnostic_skill.py`, `tests/release/test_package_smoke.py`, `README.md`, `docs/AGENT_SKILL.md`, the moved `SKILL.md`
- Test: `tests/agent/test_skill_packaging.py`

**Interfaces:**
- Produces: package `amsforge.agent_skills` whose data dirs are `amsforge-diagnostics/` and (Task 3) `amsforge-harness/`; a skill is a directory containing `SKILL.md`. Task 2 reads them through `importlib.resources.files("amsforge.agent_skills")`.

- [ ] **Step 1: Write failing tests** in `tests/agent/test_skill_packaging.py`: `test_diagnostics_skill_lives_in_the_package` (the path `src/amsforge/agent_skills/amsforge-diagnostics/{SKILL.md,scripts/analyze.py,references/diagnostic-guidance.md}` exists and `skills/` does not), `test_package_data_and_manifest_declare_skill_files` (pyproject `[tool.setuptools.package-data]` has an `amsforge.agent_skills` entry covering `*/SKILL.md`, `*/scripts/*.py`, `*/references/*.md`; MANIFEST.in includes `*.md` under `src/amsforge/agent_skills`), `test_release_checks_require_the_skill_file` (wheel check lists `amsforge/agent_skills/amsforge-diagnostics/SKILL.md` as required, sdist check lists `src/amsforge/agent_skills/amsforge-diagnostics/SKILL.md`). In `tests/release/test_package_smoke.py`'s wheel inspection add the same member assertion. Also add to the installed smoke script an assertion that `importlib.resources.files("amsforge.agent_skills")/"amsforge-diagnostics"/"SKILL.md"` is a file.
- [ ] **Step 2: Run** `pytest tests/agent tests/release -q` — Expected: new tests FAIL.
- [ ] **Step 3: Do the move and wire packaging.** `git mv`; add the package-data entry and MANIFEST include (`recursive-include src/amsforge/agent_skills *.md *.py`); extend `required` in both `package_check.py` functions and the `package_smoke.py` script. Update `HELPER_PATH` in `tests/agent/test_diagnostic_skill.py`. Replace the relative link `../../docs/AGENT_SKILL.md` in `SKILL.md` with the plain text path `docs/AGENT_SKILL.md` if any test or the link target breaks. Update README (line ~40 and the layout tree) and `docs/AGENT_SKILL.md` command paths to the new location; remove the sentence that the skill is not in the wheel/sdist (final wording comes in Task 5). `grep -rn "skills/amsforge" . --include=*.py --include=*.md` must show only the new path (excluding `docs/superpowers` and `.git`).
- [ ] **Step 4: Run** `pytest tests/agent tests/release tests/docs -q` — Expected: PASS (release tests that need pip/venv may be slow; skipped ones stay skipped).
- [ ] **Step 5: Commit** `refactor: ship the agent skills inside the package`.

### Task 2: `amsforge skill list` and `amsforge skill install`

**Files:**
- Create: `src/amsforge/agent_skills/install.py`
- Modify: `src/amsforge/cli.py` (new `skill` subcommand with sub-subcommands `list` and `install`), `tests/spec_check/test_commands.py` only if its parser assertions are affected
- Test: `tests/agent/test_skill_install.py`

**Interfaces:**
- Consumes: Task 1 package layout.
- Produces: `list_skills() -> list[str]` (sorted names of directories with `SKILL.md`); `install_skills(dest: Path, names: Sequence[str] | None = None) -> list[Path]` raising `SkillInstallError(message)` (subclass of `Exception`) for: unknown name, destination parent missing, any target `dest/name` existing. Copies exclude `__pycache__`. Installation is all-or-nothing: copy each into a temp sibling directory in `dest` and `os.rename` after all copies succeed; leave nothing behind on failure.
- CLI: `amsforge skill list` prints one name per line; `amsforge skill install --dest DIR [--name NAME ...]` prints each installed path, one per line. `SkillInstallError` prints `amsforge skill: <message>` to stderr and returns 2.

- [ ] **Step 1: Write failing tests**: `test_list_names_the_packaged_skills` (contains `amsforge-diagnostics`), `test_install_copies_every_skill_file_byte_for_byte` (compare file trees against the package, no `__pycache__`), `test_install_selected_names_only`, `test_install_refuses_existing_target_and_leaves_nothing_changed` (a pre-existing `dest/amsforge-diagnostics`; assert the other skill was not installed and no temp dir remains), `test_install_refuses_missing_parent_and_unknown_name`, `test_cli_skill_commands` (via `main([...])`: stdout lines, exit 0/2, stderr text), `test_install_requires_dest` (argparse error, exit 2 with no default).
- [ ] **Step 2: Run** `pytest tests/agent/test_skill_install.py -q` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `install.py` and the CLI wiring (lazy import inside the command branch, like `check`).
- [ ] **Step 4: Run** `pytest tests/agent tests/verification/test_cli.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: add amsforge skill list and install`.

### Task 3: Harness helper — session, lock and status

**Files:**
- Create: `src/amsforge/agent_skills/amsforge-harness/scripts/harness.py`, `src/amsforge/agent_skills/amsforge-harness/SKILL.md` (placeholder with front matter `name: amsforge-harness`, `description:`; final text in Task 5)
- Modify: `pyproject.toml`/`MANIFEST.in`/release checks only if Task 1's globs do not already cover the new files (they should)
- Test: `tests/agent/test_harness_lock.py`

**Interfaces:**
- Produces in `harness.py`: `main(argv: Sequence[str] | None = None) -> int` (prints the output document, returns the exit code), `canonical(obj) -> str`, `sha256_file(path) -> str`, `read_lock(session: Path) -> dict`, `verify_lock(lock: dict) -> list[dict]` (list of `{"role","path","problem"}` with problem `changed|missing`; empty means ok), `read_state(session) -> dict`, `write_state(session, state)` (atomic temp+`os.replace`), `emit(harness: dict, envelope: dict | None, diagnostics: list[dict]) -> int` which builds `{"schema_version":"1.0","harness":..., "envelope":..., "diagnostics":...}`, prints it canonically and returns 0 or 2 by `harness["next"]`.
- Session files: `lock.json` and `state.json` in the session directory. `lock.json`: `{"schema_version":"1.0","spec":{"path","sha256"},"deck":{"path","sha256"},"references":[{"path","sha256"}],"max_attempts":N,"python":"<sys.executable>","readonly":true|false}` with absolute resolved paths. `state.json`: `{"attempt":0,"closed":false,"model_sha256":null,"stages":{}}` where `stages` maps stage name to its `status` for the current attempt.
- `harness` block keys: `session`, `attempt`, `max_attempts`, `stage` (name or null), `lock` (`ok` or `violated`), `next` (`proceed|fix_model|stop_human|done`), `next_stage` (name or null). Diagnostics entries are `{"code","message"}`.

- [ ] **Step 1: Write failing tests** (load the helper with `importlib.util.spec_from_file_location`, call `main([...])`, parse `capsys` stdout):
  `test_init_writes_a_complete_lock_and_state` (spec with a `waveform_band` requirement listing `ref.csv`; lock holds the three roles, hashes, default `max_attempts` 8, `python` equals `sys.executable`; state is `attempt 0`), `test_init_marks_human_files_read_only_and_records_it` (mode has no write bit, `readonly` true; on failure to chmod the field is false and init still succeeds), `test_init_refuses_existing_session_and_changes_nothing`, `test_init_rejects_spec_hash_mismatch` (`--expect-spec-sha256` wrong → `HAR-INPUT`, no session dir), `test_init_rejects_bad_hash_format_and_bad_max_attempts` (not 64 hex; `--max-attempts 0`), `test_init_rejects_missing_symlink_or_escaping_reference` (each → `HAR-INPUT`, no session dir left), `test_init_rejects_invalid_spec_json`, `test_verify_lock_detects_changed_and_missing_files_and_ignores_identical_rewrite`, `test_status_reports_state_without_running_anything` (output harness block, `next` is `proceed` with `next_stage` `analyze` for a fresh session; `stop_human` plus `HAR-LOCK` when a file changed; `done` with `HAR-CLOSED`-free output when closed), `test_output_is_canonical_and_deterministic` (two `status` calls produce identical bytes), `test_helper_does_not_import_amsforge` (source has no `import amsforge` / `from amsforge`; `sys.modules` unaffected).
- [ ] **Step 2: Run** `pytest tests/agent/test_harness_lock.py -q` — Expected: FAIL (helper missing).
- [ ] **Step 3: Implement** `init` and `status` and the shared functions above. `init`: validate inputs first (all failures `HAR-INPUT`, exit 2, nothing created), build into a temp directory next to the session path and `os.rename` it into place so a failure leaves nothing. Spec references: parse the JSON, collect `requirements[*].reference.path` when present, resolve relative to the spec's directory, require a regular non-symlink file inside that directory tree. `status` on a violated lock still prints state with `lock: "violated"` and `HAR-LOCK` diagnostics.
- [ ] **Step 4: Run** `pytest tests/agent -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: add the harness helper session and lock`.

### Task 4: Harness helper — the stage engine

**Files:**
- Modify: `src/amsforge/agent_skills/amsforge-harness/scripts/harness.py`
- Test: `tests/agent/test_harness_stage.py`, `tests/agent/test_harness_integration.py`; helper fixture `tests/agent/fake_amsforge/` (a package `amsforge` with `__init__.py` and `__main__.py`) added to `PYTHONPATH` by the fixture

**Interfaces:**
- Consumes: Task 3 functions and files.
- Produces: `stage` subcommand `harness.py stage {analyze|compile|simulate|check} --session DIR --model FILE [--timeout SECONDS]`. `--model` is required for every stage (it is hashed to detect changes; `check` does not pass it to amsforge). Order table `ORDER = ("analyze", "compile", "simulate", "check")`; `build_command(stage, lock, model, attempt_dir) -> list[str]` returns `[lock["python"], "-m", "amsforge", ...]` exactly as in the spec design (the `check` command carries `--expect-spec-sha256 <lock spec hash>`; every command ends with `--format envelope`; outputs under `attempt-NN/backend` and `attempt-NN/run`, where `NN` is the attempt number zero-padded to 2).
- Stage procedure (the order matters): resolve and validate `--model` (regular file, not a symlink, not a locked file → `HAR-INPUT`, attempt not consumed); `verify_lock` (`HAR-LOCK`); closed session (`HAR-CLOSED`); for `analyze`: attempt limit (`HAR-ATTEMPTS`, attempt not consumed), then increment attempt, create `attempt-NN/` (existing dir → `HAR-SESSION`), record model hash, clear `stages`; for later stages: predecessor `ok` in `stages` and stage not yet present (`HAR-ORDER`), model hash equals the recorded one (`HAR-MODEL-CHANGED`); persist state before running the child, with the stage recorded as `started`; run with `subprocess.run(..., capture_output=True, timeout=...)`; on timeout record `error` and report `HAR-TIMEOUT`; parse stdout as UTF-8 JSON and check the top-level shape (`schema_version` string starting `1.`, `status` in `ok|failed|error`, `stage` string, `exit_code` int) else `HAR-ENVELOPE` with an excerpt of at most 2000 characters of the child's stdout and stderr in the message; store the envelope as `attempt-NN/<stage>.envelope.json`; record the stage status; close the session after `check` is `ok`.
- Next decision `decide(stage, status) -> (next, next_stage)`: `ok` and not `check` → `proceed` with the following stage; `ok` and `check` → `done`; `failed` → `fix_model`; `error` or any `HAR-*` problem → `stop_human` with `next_stage` null.

- [ ] **Step 1: Write the fake `amsforge`** (`__main__.py` reads the JSON list in the file named by `FAKE_ENVELOPES`, pops the first entry, records its own `argv` to `FAKE_ARGV_LOG`, prints the entry as stdout or sleeps/prints garbage when the entry says `{"_behavior": "sleep"|"garbage"|"binary"|"empty"|"huge"}`).
- [ ] **Step 2: Write failing tests** in `test_harness_stage.py`: `test_decide_table` (every status × stage), `test_full_pass_runs_commands_exactly_and_closes` (argv log equals the four spec'd commands with absolute paths and `--expect-spec-sha256`; next sequence `proceed(compile) → proceed(simulate) → proceed(check) → done`; closed afterwards; further `analyze` → `HAR-CLOSED`), `test_failed_stage_means_fix_model_and_blocks_the_next_stage` (then `stage compile` → `HAR-ORDER`; a new `analyze` starts attempt 2), `test_attempt_limit` (`--max-attempts 2`: third `analyze` → `HAR-ATTEMPTS`, attempt count stays 2), `test_lock_violation_runs_nothing` (changed spec; argv log empty; `stop_human`), `test_model_changed_between_stages`, `test_stage_cannot_repeat_or_skip`, `test_model_input_errors_do_not_consume_an_attempt` (missing, directory, symlink, equal to the spec), `test_error_envelope_means_stop_human`, `test_unknown_fields_and_minor_versions_are_tolerated`, `test_foreign_major_schema_version_is_an_envelope_error`, `test_timeout_records_error_and_blocks_later_stages` (small `--timeout`), `test_garbage_binary_empty_and_huge_output_become_bounded_envelope_errors`, `test_existing_attempt_directory_is_a_session_error`, `test_envelope_files_and_state_are_persisted`, `test_output_is_deterministic_across_identical_sessions` (same inputs in two sessions produce identical stdout once the session path is substituted).
  In `test_harness_integration.py` (real `amsforge`, no simulator): `test_real_analyze_and_compile_then_check_on_a_handbuilt_run` using `tests/integration/fixtures/gain.vams`, a `make_run` run directory copied to `attempt-01/run`, a passing spec; assert the real envelopes validate with the loop-contract top-level shape and `next` values `proceed(compile)`, `proceed(simulate)`; `test_real_simulate_is_skipped_without_tools` (`pytest.skip` when `openvaf` or `ngspice` is missing, otherwise the full four-stage loop on `gain.vams` and `gain_tran.cir`).
- [ ] **Step 3: Run** `pytest tests/agent -q` — Expected: new tests FAIL.
- [ ] **Step 4: Implement** the `stage` subcommand and helpers as specified above.
- [ ] **Step 5: Run** `pytest tests/agent tests/loop_contract -q` — Expected: PASS.
- [ ] **Step 6: Commit** `feat: add the harness helper stage engine`.

### Task 5: Skill text, docs, registry and release

**Files:**
- Modify: `src/amsforge/agent_skills/amsforge-harness/SKILL.md`, `docs/AGENT_SKILL.md`, `docs/LOOP_CONTRACT.md`, `docs/DECISIONS.md` (ADR-045), `docs/ROADMAP.md`, `README.md`, `tests/docs/test_loop_contract_registry.py`
- Create: `src/amsforge/agent_skills/amsforge-harness/references/procedure.md`
- Test: `tests/docs/test_agent_skill_contract.py`

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Write failing tests.** In `test_loop_contract_registry.py` extend the code pattern to `\bHAR-[A-Z]+(?:-[A-Z]+)*\b` (the existing "every code in `src/` is registered" test must then fail until the table has the nine `HAR-*` rows). New `tests/docs/test_agent_skill_contract.py`: `test_harness_skill_front_matter_and_rules` (front matter `name: amsforge-harness`; body mentions `harness.py init`, `stage`, `harness.next`, `fix_model`, `stop_human`, `never edit` the spec, limits, reference data and deck, and that `init` is run only when the human asked), `test_agent_skill_doc_covers_install_and_trust_boundary` (`docs/AGENT_SKILL.md` mentions `amsforge skill install --dest`, `lock.json`, `--expect-spec-sha256`, the helper output keys and exit codes, and the sentence that the helper cannot stop an agent with the same file permissions), `test_decision_and_roadmap_record_the_skill` (`## ADR-045 ---` in DECISIONS, ROADMAP v1.0 status mentions the harness skill).
- [ ] **Step 2: Run** `pytest tests/docs -q` — Expected: FAIL.
- [ ] **Step 3: Write the content.** `SKILL.md` and `references/procedure.md` per the spec's "SKILL.md content"; `docs/AGENT_SKILL.md` rewritten for two shipped skills (install command, helper commands, output schema and `next` meanings, codes, trust boundary, limits); nine `HAR-*` rows in the `LOOP_CONTRACT.md` registry table; ADR-045 (decision: ship skills in the package, lock-enforcing helper, explicit install; consequences: honest trust boundary, policy outside the core CLI, approach C deferred); README skill section; ROADMAP v1.0 sentence (the agent skill is implemented; the compatibility policy remains planned).
- [ ] **Step 4: Run** `pytest tests/docs tests/agent tests/release -q` — Expected: PASS. Then the full regression to a file (`pytest tests -q --ignore=tests/integration --ignore=tests/performance --ignore=tests/container > full.log`, ~7 minutes) — Expected: only the known failures `test_parser_tables.py::test_staleness_the_shipped_tables_match_the_grammar` and `test_evidence.py::test_non_cdr_artifacts_unchanged`.
- [ ] **Step 5: Commit** `docs: document the harness skill and record ADR-045`.

---

## Self-Review Notes

- Spec coverage: layout and packaging (T1), list/install (T2), init/status/lock (T3), stage/order/limit/next (T4), SKILL.md/trust boundary/docs/registry (T5); non-goals add no tasks.
- Types: `lock.json`/`state.json`/`harness` block keys are defined once in Task 3 and used in Task 4.
- Open for the builder: the exact message texts, the internal split of `harness.py`, and whether `chmod` read-only uses `0o444` (any no-write-bit mode is fine).
