# Compatibility Policy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish `docs/COMPATIBILITY.md` (tiers, version rules, deprecation rule, one registry of public surfaces) and enforce it with tests in `tests/compat/`.

**Architecture:** The registry is a markdown table inside `docs/COMPATIBILITY.md`. A test scans `src/amsforge/` for schema-version literals and requires every one to be covered by a registry row (and every row to be backed by code). Stable rows must own frozen fixtures under `tests/compat/fixtures/` (hash-protected); output formats are checked as "current output is a structural superset of the baseline", input formats as "the current reader accepts the fixture". A black-box snapshot freezes the option names and `--format` choices of the stable CLI commands.

**Tech Stack:** Python 3.11 stdlib, pytest. No new runtime dependency. No production code changes.

**Spec:** `docs/superpowers/specs/2026-12-20-compatibility-policy-design.md`

## Global Constraints

- Docs, comments, commit messages in English; every new `.py` file starts with the two-line header `# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version` / `# 2.0. See LICENSE and NOTICE in the project root.` (`tests/docs/test_license_headers.py`).
- Existing CLI text output, exit codes, envelope 1.0, check result 1.0 and all existing schemas do not change. No file under `src/` is edited by this plan.
- Never edit a fixture or loosen a check to make a test pass; a stable row that cannot get an honest fixture becomes `provisional` with a ledgered ruling.
- Tiers are exactly `stable`, `provisional`, `internal`. Reserved deprecation warning range is `AF9xxx`.
- Run tests with `PYTHONPATH=src:. python3 -m pytest`. `docs/superpowers/` is gitignored: use `git add -f` for the plan and spec. Work on a branch, not `main`.
- Known failures that also fail on `main` and are not caused by this work: `tests/frontend/test_parser_tables.py::test_staleness_the_shipped_tables_match_the_grammar`, `tests/verification/test_evidence.py::test_non_cdr_artifacts_unchanged`.

## Review Focus

- A schema-version literal that appears in a new file, or a new version added to an existing set (for example IR `1.13`), with no registry row must fail the scan test (tested against a synthetic source tree, not only the real one).
- A fixture file edited, deleted, or added without updating `SHA256SUMS` must fail the hash test.
- The additive check must reject a dropped key and a changed JSON type, and accept a new key.
- A registry row with an unknown tier, a duplicate (format, version), a missing source path, or a version its sources no longer contain must fail.
- Removing or renaming a CLI option or `--format` choice of a stable command must fail the snapshot test with a message naming the difference.

---

### Task 1: Registry document and scan test

**Files:**
- Create: `docs/COMPATIBILITY.md` (title, `## Tiers`, `## Registry` only; the rest comes in Task 5)
- Create: `tests/compat/__init__.py`, `tests/compat/registry.py`, `tests/compat/test_registry.py`

**Interfaces:**
- Produces in `tests/compat/registry.py`:
  - `SRC = ROOT / "src" / "amsforge"`, `DOC = ROOT / "docs" / "COMPATIBILITY.md"`, `TIERS = ("stable", "provisional", "internal")`.
  - `@dataclass(frozen=True) class Row: format: str; version: str; tier: str; sources: tuple[str, ...]` (sources are paths relative to `src/amsforge/`; a trailing `/` means a directory prefix).
  - `scan_versions(src: Path = SRC) -> dict[str, frozenset[str]]`: relative path to the `"X.Y"` literals found on lines that match `(?i)schema|\bversion\b\s*=` (single or double quotes, regex `['"](\d+\.\d+)['"]`), only files with at least one literal.
  - `load_registry(doc: Path = DOC) -> list[Row]`: parses table rows under `## Registry` of the form ``| `format` | `version` | tier | `src1`, `src2` |``.
  - `covered(path: str, version: str, rows) -> bool` and `check_registry(scan, rows) -> list[str]` returning problem strings (uncovered literal, unbacked row/source, unknown tier, duplicate (format, version), missing source path).
- Consumed by Tasks 3 to 5.

- [ ] **Step 1: Write the failing tests** in `tests/compat/test_registry.py`:
  - `test_scan_sees_known_literals`: `scan_versions()["loop_contract/envelope.py"] == {"1.0"}` and `"1.12" in scan_versions()["ir/codec.py"]`.
  - `test_every_version_literal_in_src_is_registered`: `check_registry(scan_versions(), load_registry()) == []`.
  - `test_a_new_version_literal_must_be_registered`: build a tmp tree with `x.py` containing `schema_version = "7.3"`; `scan_versions(tmp)` finds it and `check_registry` against a registry without it reports it by file and version.
  - `test_registry_rejects_malformed_rows`: synthetic rows with tier `"beta"`, a duplicate (format, version), a nonexistent source, and a version no source contains each produce a problem naming the cause.
  - `test_stable_rows_match_the_design`: the set of stable formats equals the design list below, so promotion or demotion is a visible diff.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/compat/test_registry.py -q`. Expected: FAIL (no module, no document).
- [ ] **Step 3: Implement** `registry.py` as specified. Reverse check: every (row, source) pair must match at least one scanned file under that source that contains the row's version.
- [ ] **Step 4: Write `docs/COMPATIBILITY.md`** with `## Tiers` (the three tiers and their promise, copied from the design table) and `## Registry` whose rows cover all scanned files (about 72). Classification (the design's calls; `src` names are the builder's to fill from the scan):
  - stable: `analysis-report 1.0`; `loop-envelope 1.0`; `spec-check-file 1.0`; `check-result 1.0`; `simulate-manifest 1.0` (reader in `spec_check/run.py`, writer found by the builder); `ir 1.0`, `ir 1.1`, `ir 1.9`; `harness-output 1.0` (also covers `lock.json` and `state.json`); `probe-config 1.0`; `probe-recording 1.0`.
  - provisional: IR `1.2` to `1.8` and `1.10` to `1.12`, bridges, project configuration, verification and evidence formats, FST export, probe inspection, solver profile, cosim and prepared-mixed protocols, performance records, native/Rust artifacts (`2.0`).
  - internal: only for literals that are not file formats (the builder justifies each in the row's format name).
  Row format per the Interfaces block. Ledger a ruling for every file whose classification is not obvious.
- [ ] **Step 5: Run** the Step 2 command. Expected: PASS.
- [ ] **Step 6: Commit** `git add tests/compat docs/COMPATIBILITY.md && git commit -m "test: register every schema version and enforce the compatibility registry"`.

### Task 2: Stable CLI surface snapshot

**Files:**
- Create: `tests/compat/cli_surface.py`, `tests/compat/cli_surface.json`, `tests/compat/test_cli_surface.py`

**Interfaces:**
- Consumes: `amsforge.cli.main(argv) -> int`.
- Produces: `capture_surface() -> dict` mapping each stable command (`analyze`, `compile`, `simulate`, `check`, `skill list`, `skill install`) to `{"options": sorted list of option strings, "format_choices": sorted list or []}`, obtained black-box by running `main([...,"--help"])` under `contextlib.redirect_stdout` and parsing the help text (`--[a-z0-9-]+` tokens and the `{a,b}` choice group after `--format`). `main` calls `parser.parse_args`, so `--help` raises `SystemExit(0)`: catch it.

- [ ] **Step 1: Write the failing tests** in `test_cli_surface.py`:
  - `test_surface_matches_the_snapshot`: `capture_surface() == json.loads(cli_surface.json)`; on difference the assertion message lists removed and added entries per command (removals are the incompatible case).
  - `test_surface_diff_names_a_removed_option`: call the diff helper with a snapshot that has an extra option; message contains the option string.
  - `test_every_stable_command_rejects_unknown_options_with_exit_2`: for each stable command, `main([cmd, "--no-such-option"]) == 2`.
  - `test_documented_check_exit_codes`: with `tests.spec_check.conftest.make_run` and a tmp spec file, `main(["check", ...])` returns 0 for a met requirement, 1 for a missed one and 2 for an invalid spec (reuse the argument shapes from `tests/spec_check/test_commands.py`).
  - `test_skill_list_exits_0`.
- [ ] **Step 2: Run** them. Expected: FAIL (module and JSON missing).
- [ ] **Step 3: Implement** `cli_surface.py`; generate `cli_surface.json` once from the current code (`python3 -c` calling `capture_surface`, sorted keys, 2-space indent). Read the JSON to confirm it lists the documented options (`--emit-ir`, `--backend`, `--testbench`, `--output-dir`, `--format` with `text,json,envelope` as the code gives, `--spec`, `--run`, `--expect-spec-sha256`, `--dest`, `--name`) before committing; a missing documented option means the parse is wrong.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/compat/test_cli_surface.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git add tests/compat && git commit -m "test: freeze the stable CLI surface in a snapshot"`.

### Task 3: Fixture machinery and output-format fixtures

**Files:**
- Create: `tests/compat/fixtures.py`, `tests/compat/generate.py`, `tests/compat/test_fixtures_integrity.py`, `tests/compat/test_output_formats.py`, `tests/compat/fixtures/<format>/<version>/...` (generated), `tests/compat/fixtures/README.md`

**Interfaces:**
- Produces in `fixtures.py`:
  - `FIXTURES = Path(__file__).parent / "fixtures"`.
  - `is_additive(baseline, current, path="") -> list[str]`: structural superset check; returns problems. Rules: every dict key of the baseline must exist in current with the same JSON kind (`bool`, `number`, `string`, `null`, `array`, `object`; int and float are both `number`); extra keys in current are allowed; arrays compare element by element up to the shorter length; baseline-only values are not compared.
  - `verify_sums(directory) -> list[str]`: reads `SHA256SUMS` (`<hex>  <relative path>` lines), reports missing, unlisted and changed files.
  - `fixture_dirs() -> list[Path]`: every `fixtures/<format>/<version>` directory.
- Produces in `generate.py`: `python3 -m tests.compat.generate <format> <version>` writes the fixture and `SHA256SUMS`; it refuses to overwrite an existing fixture directory.

- [ ] **Step 1: Write the failing tests.**
  - `test_fixtures_integrity.py`: `test_is_additive_accepts_a_new_key`, `test_is_additive_rejects_a_dropped_key`, `test_is_additive_rejects_a_changed_type`, `test_verify_sums_flags_edit_delete_and_unlisted_file` (tmp directory), `test_every_fixture_dir_matches_its_sums` over `fixture_dirs()`, `test_every_fixture_dir_belongs_to_a_registry_row` (format and version exist in the registry and the row is `stable`).
  - `test_output_formats.py`, one test per output format that regenerates the output with the current code from the fixture's input file and asserts `is_additive(baseline, current) == []`: `analysis-report/1.0` (`amsforge analyze --format json` on the saved `.va`), `loop-envelope/1.0` (`analyze --format envelope`), `check-result/1.0` (envelope `result` of `check` on a run from `make_run`, comparing the native check result), `harness-output/1.0` (`stage analyze` output, plus `lock.json` and `state.json`, produced through the helper in `tests/agent/harness_support.py` and `fake_amsforge`; path values are not compared, only keys and kinds), `ir/1.1` and `ir/1.9` (`compile --emit-ir` of a plain and of a `ddt` source; also assert `parse_ir_json(text)` accepts the baseline).
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/compat -q`. Expected: FAIL (helpers and fixtures missing).
- [ ] **Step 3: Implement** `fixtures.py` and `generate.py`; generate each fixture from the real command or helper listed above, with its input file saved beside it. `README.md` states each fixture's origin (real command, or hand-built to the documented layout) and the rule "never edit; add a new version directory instead; changing or deleting needs an ADR".
- [ ] **Step 4: Run** the Step 2 command. Expected: PASS. A format whose output cannot be regenerated offline: set its registry row to `provisional`, ledger a ruling, and remove its fixture directory.
- [ ] **Step 5: Commit** `git add tests/compat docs/COMPATIBILITY.md && git commit -m "test: freeze output-format baselines and enforce additive evolution"`.

### Task 4: Input-format fixtures and the stable-needs-fixture rule

**Files:**
- Create: `tests/compat/test_input_formats.py`, `tests/compat/fixtures/{spec-check-file,simulate-manifest,ir,probe-config,probe-recording}/<version>/...`
- Modify: `tests/compat/test_fixtures_integrity.py` (add the rule test)

**Interfaces:**
- Consumes: `amsforge.spec_check.spec.parse_spec(bytes) -> Spec`, `amsforge.spec_check.run.load_run(Path) -> RunInput`, `amsforge.ir.codec.parse_ir_json(str)`, `amsforge.probes.config.parse_probe_config(bytes, *, format, source_path)`, `amsforge.probes.recording.codec.read_recording_metadata(bytes)` and `decode_observation(bytes)`.

- [ ] **Step 1: Write the failing tests** in `test_input_formats.py`: each stable input format's fixture is accepted by the current reader: `spec-check-file/1.0` (`parse_spec`), `simulate-manifest/1.0` (`load_run` on the saved run directory: manifest, `trace.dat`, `testbench.cir`), `ir/1.0` (`parse_ir_json`; a legacy 1.0 module built with the real `render_ir_json` from a module whose version is 1.0, or the nearest existing test fixture), `probe-config/1.0`, `probe-recording/1.0` (metadata via `render_recording_metadata` round-tripped through `read_recording_metadata`, one observation line through `encode_observation` and `decode_observation`). Add `test_unknown_future_versions_are_rejected_with_the_version_named` for `spec-check-file` (`"9.9"`), `probe-config` and `ir` (`"9.9"`): the reader raises or reports an error whose text contains `9.9` or the word `version`; read each reader first and assert the real wording, never loosen it.
  In `test_fixtures_integrity.py` add `test_every_stable_row_has_a_fixture_dir`: each `stable` registry row maps to `fixtures/<format>/<version>/`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/compat -q`. Expected: FAIL.
- [ ] **Step 3: Generate the fixtures** with `generate.py`. Hand-built ones (spec file, run directory, probe config) are labelled so in `fixtures/README.md`; do not fake a real-run artifact. The CSV export layout of probe recording stays provisional unless a real export can be produced offline: if it cannot, record the `probe-recording` row as stable for the observation and metadata encoding only and add a separate provisional row `probe-export-csv` (ledger the ruling).
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/compat tests/docs -q`. Expected: PASS. A stable row without an honest fixture becomes `provisional` (ruling), and the design-list test from Task 1 is updated in the same commit to state the new list.
- [ ] **Step 5: Commit** `git add tests/compat docs/COMPATIBILITY.md && git commit -m "test: freeze input-format fixtures and require one per stable row"`.

### Task 5: Policy text, ADR-046 and consistency test

**Files:**
- Modify: `docs/COMPATIBILITY.md`, `docs/DECISIONS.md`, `README.md`, `docs/ROADMAP.md`, `docs/AGENT_SKILL.md`, `docs/LOOP_CONTRACT.md`, `docs/AMS_IR_SPEC.md`
- Create: `tests/docs/test_compatibility_contract.py`

**Interfaces:**
- Consumes: the registry table and fixture layout from Tasks 1 to 4.

- [ ] **Step 1: Write the failing test** `tests/docs/test_compatibility_contract.py`:
  - `test_policy_document_has_every_section`: `COMPATIBILITY.md` contains the headings `## Tiers`, `## Version rules`, `## Output and input formats`, `## Deprecation`, `## Migration notes`, `## Supported environment`, `## Registry`, `## Frozen fixtures`, and the strings `AF9xxx`, `44.2`, `3.11`, `ADR-046`.
  - `test_deprecation_table_is_present_and_empty`: a `## Deprecation` table whose body has no data rows at 1.0.
  - `test_other_documents_link_the_policy`: `COMPATIBILITY.md` appears in `README.md`, `docs/LOOP_CONTRACT.md`, `docs/AMS_IR_SPEC.md` and `docs/AGENT_SKILL.md`.
  - `test_decision_and_roadmap_record_the_policy`: `## ADR-046 ---` exists and mentions `COMPATIBILITY.md`; the ROADMAP v1.0 section (between `## v1.0 — Stable Engineering Workflow` and `## M3.3`) no longer says the compatibility policy "is planned" and mentions `COMPATIBILITY.md`.
  - `test_registry_environment_matches_container_runtime`: the ngspice version in `COMPATIBILITY.md` equals the one in `docs/CONTAINER_RUNTIME.md`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/docs/test_compatibility_contract.py -q`. Expected: FAIL.
- [ ] **Step 3: Write the documents.**
  - `COMPATIBILITY.md`: the design's Version rules verbatim in meaning (package SemVer; `"MAJOR.MINOR"`; output formats additive-only with consumers ignoring unknown fields; input formats keep every documented minor readable of a stable major and reject unknown keys and future versions naming the version; saved artifacts; deprecation procedure with an empty table; migration notes; supported environment with the ngspice and OpenVAF versions copied from `docs/CONTAINER_RUNTIME.md`; frozen fixture rules including "changing or deleting a fixture needs an ADR"; how to promote a provisional row (qualification evidence, ADR, fixtures); the frozen 1-versus-2 exit-code inconsistencies; the stable CLI list pointing at `tests/compat/cli_surface.json`).
  - ADR-046 appended after ADR-045 in the existing ADR style (context, decision, consequences, rejected alternatives B and C).
  - README link; ROADMAP v1.0 status says all four parts are implemented and the 1.0.0 release gates remain; one line in `AGENT_SKILL.md` naming the surfaces the helper relies on (the loop commands, envelope 1.0, spec check file 1.0, check result 1.0); `LOOP_CONTRACT.md` stability policy defers the wider policy to `COMPATIBILITY.md`; `AMS_IR_SPEC.md` links it near its schema-evolution rule.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/docs tests/compat tests/loop_contract tests/agent tests/spec_check -q`. Expected: PASS (the two known unrelated failures are outside these directories).
- [ ] **Step 5: Commit** `git add docs README.md tests/docs && git commit -m "docs: publish the compatibility policy and record ADR-046"`.

## Closing checks (after Task 5, before the final review)

- Run the full regression in the background with output redirected: `PYTHONPATH=src:. python3 -m pytest tests -q --ignore=tests/integration --ignore=tests/performance --ignore=tests/container > <workspace>/full.log 2>&1`. Expected: only the two known failures.
- Run `PYTHONPATH=src:. python3 -m pytest tests/release -q`. Expected: PASS (nothing under `src/` or packaging changed).
- `git diff --stat main...HEAD -- src` is empty.
