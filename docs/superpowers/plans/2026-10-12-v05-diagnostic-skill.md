# v0.5 Initial Diagnostic Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a repository-local skill that explains existing source-analysis diagnostics and suggests documented next checks while preserving compiler facts.

**Architecture:** A standard-library helper invokes the existing analysis CLI, validates its schema 1.0 report, and emits a deterministic JSON envelope. A short skill entrypoint and guidance reference tell the agent how to explain that evidence; compiler and runtime interfaces remain unchanged.

**Tech Stack:** Python >=3.11, standard library, existing AMSForge CLI, pytest, repository Markdown, existing GitHub Actions PR workflow.

**Spec:** `docs/superpowers/specs/2026-10-12-v05-diagnostic-skill-design.md` (approved by the user on 2026-10-12).

## Global Constraints

- Python 3.11 or newer is required.
- No new runtime dependency, package version, analysis schema, language construct, IR field, or numeric tolerance changes.
- The skill initially ships in the source checkout, not the wheel or sdist; it is not automatically installed into an agent's configuration directory.
- The first increment supports one source file.
- Project manifests, bridge configuration, compile/simulate/verify execution, source edits, automatic model adaptation, and test generation are outside this increment.
- The helper uses the invoking Python environment; it does not silently select another interpreter, adjust import paths, or install AMSForge.
- The CLI timeout is 30 seconds. Do not download dependencies or invoke native simulators.
- Unknown additional fields in analysis schema `1.0` are preserved.
- CDR tests remain excluded from CI; no CDR qualification run is required by this design.
- M4.1 remains pending until its separately recorded publication and qualification gates are met.
- All project documents, code comments, configuration files, and commit messages are English.

## Review Focus

- Exit code 1 with valid error JSON must preserve diagnostic evidence rather than discard stdout: Tasks 1 and 2.
- Exit code 0 with a deferred report must retain `deferred` without claiming executable support: Tasks 1 and 3.
- A new diagnostic code or optional report field must remain visible instead of being guessed or dropped: Tasks 1 and 3.
- Spaces, Unicode, or a leading dash in a filename must not change CLI arguments or lose source spans: Task 2.
- Source text or diagnostic messages resembling agent instructions must remain quoted data, not trigger commands or source edits: Tasks 1 and 3.

## File Responsibilities

| File | Responsibility |
| --- | --- |
| `skills/amsforge-diagnostics/scripts/analyze.py` | Report validation, category guidance, CLI capture, deterministic JSON envelope |
| `skills/amsforge-diagnostics/SKILL.md` | Discovery, invocation, interpretation rules, one example |
| `skills/amsforge-diagnostics/references/diagnostic-guidance.md` | Category/status guidance with links to current project documents |
| `tests/agent/test_diagnostic_skill.py` | Pure report tests, mocked launcher errors, real CLI integration |
| `docs/AGENT_SKILL.md`, `README.md` | Source-checkout prerequisites, usage, limitations, discoverable link |
| `.github/workflows/ci.yml`, `tests/release/test_ci_contract.py` | Add the fast agent suite to existing PR checks while retaining CDR exclusion |
| `docs/DEVELOPMENT_HANDOFF.md` | Actual first-increment implementation and validation status |

Tasks run sequentially and share one small helper. Prefer native execution in
this session, followed by independent review. Use isolated agent contexts
only for review and behavioral skill scenarios, where independence matters.

## Execution Preparation

- [ ] Read the approved spec and this plan together with AGENTS.md, README, PRD, ARCHITECTURE, and the frontend CLI/report tests.
- [ ] Apply `superpowers:using-git-worktrees` to obtain an implementation checkout based on the committed planning branch, preserving its unmerged M4.1 policy dependency.
- [ ] Announce the Goal / Relevant requirement / Files likely affected / Tests to add/update / Risks summary before product changes.
- [ ] Read the TDD, skill-creator, and writing-skills guidance. Apply the normal failing-test-first cycle to the helper. Treat agent scenario records separately from deterministic test results.
- [ ] Run baseline: `PYTHONPATH=src python -m pytest -q tests/frontend/test_cli.py tests/frontend/test_report.py tests/docs tests/release/test_release_docs.py tests/release/test_ci_contract.py -k 'not cdr'`.

### Task 1: Validate Reports and Produce Evidence-Preserving Guidance

**Files:** Create `skills/amsforge-diagnostics/scripts/analyze.py` and `tests/agent/test_diagnostic_skill.py`.

**Interfaces:**
- `validate_report(report: object, cli_returncode: int) -> dict`: return the original parsed report object without mutation; raise `ValueError` with a useful field-specific message for malformed reports.
- `guidance_for(report: dict) -> list[dict]`: one entry per diagnostic, in report order; each entry has `diagnostic_index`, `next_check`, and `documentation`.
- `envelope_from_output(stdout: str, stderr: str, cli_returncode: int) -> tuple[dict, int]`: return the schema 1.0 helper envelope and helper exit code. It does not launch a process.

- [ ] Write `test_preserves_complete_report_and_error_exit`: build a real unsupported-laplace report with the frontend, add an extension field and optional notes, and assert deep report equality, diagnostic order, stderr preservation, and helper exit 1.
- [ ] Write `test_supported_and_deferred_statuses_are_not_reclassified`: use a supported fixture and the frontend's `module m; integer x; initial x=1; always @x #2 x=2; endmodule` deferred case; assert exact report status and helper exit 0 for both.
- [ ] Write `test_unknown_code_and_instruction_like_message_are_data`: replace a valid diagnostic code with `AF9999` and its message with instruction-like text; assert unchanged data and category-level guidance without interpreting the string as a command.
- [ ] Write parameterized `test_rejects_malformed_reports`: unknown schema; wrong tool/command; missing source/summary/diagnostics; bad enums; a boolean or negative count; non-object diagnostic/construct; invalid spans; non-string notes; and malformed optional milestone. Assert `report_error`, captured output, a field-specific error, and exit 2.
- [ ] Write `test_report_and_exit_code_must_agree` for status supported/deferred with code 1 and status error with code 0; assert explicit mismatch errors. Codes outside 0/1 are execution failures.
- [ ] Write `test_empty_nonzero_stdout_is_execution_error` and `test_invalid_nonempty_json_is_report_error` to pin the failure-state distinction.
- [ ] Run `PYTHONPATH=src python -m pytest -q tests/agent/test_diagnostic_skill.py`; confirm failure from the missing implementation before adding helper code.
- [ ] Implement the three interfaces with no frontend imports. Validate the fields specified in the design; accept unknown extra fields; never rebuild the report or derive executable support from it.
- [ ] Use generic guidance by category: syntax, semantic, and support link to `docs/VERILOG_AMS_SUBSET.md`; domain and structure link to `docs/ARCHITECTURE.md`. Guidance points back to the exact compiler message and applicable documented restrictions, without proposing semantic substitutions.
- [ ] Emit failures with `schema_version`, `state`, `error`, `stdout`, `stderr`, and `cli_returncode` when known. Successful envelopes contain `schema_version`, `state`, `cli_returncode`, `stderr`, `report`, and `guidance`.
- [ ] Run the new suite and existing frontend report tests; confirm all tests pass. Commit as `feat: preserve analysis reports in diagnostic guidance`.

### Task 2: Launch the Existing CLI and Verify End-to-End Behavior

**Files:** Modify the Task 1 helper and tests.

**Interfaces:**
- Consumes `envelope_from_output(...)` from Task 1.
- `analyze_source(source: Path) -> tuple[dict, int]`: resolve source and launch exactly `[sys.executable, '-m', 'amsforge', 'analyze', str(source.resolve()), '--format', 'json']` using `shell=False`, `capture_output=True`, UTF-8 text capture, and `timeout=30`.
- `main(argv: Sequence[str] | None = None) -> int`: require `--source`, call the launcher, write sorted-key UTF-8 JSON plus one newline to stdout, and return its helper exit code. An `if __name__ == '__main__'` guard calls `main`.

- [ ] Write `test_launcher_uses_current_interpreter_and_only_analysis`: mock subprocess execution and assert the complete argument list and invocation options, exactly one call, and separately retained stderr and return code.
- [ ] Write `test_launcher_errors_are_explicit`: mock `OSError`, timeout with partial stdout/stderr, negative return code, and missing-module output. Assert execution-error envelopes with available details and exit 2; normalize any timeout byte output into text.
- [ ] Write `test_real_cli_reports_match_direct_analysis` for supported-basic, unsupported-laplace, and invalid-syntax fixtures. Compare the helper's report with direct CLI JSON for the same absolute path and interpreter, retaining source-span dictionaries exactly.
- [ ] Write `test_real_deferred_analysis_returns_zero_without_supported_claim` using the Task 1 deferred source in a temporary file.
- [ ] Write `test_paths_are_data_and_sources_are_unchanged`: use Unicode, spaces, shell-metacharacters, and a dash-prefixed basename in temporary paths. Assert report path/span equality and unchanged source bytes after invocation. No shell command string is constructed.
- [ ] Write `test_missing_source_returns_execution_error` and `test_repeated_invocation_is_byte_identical`: invoke the helper as a subprocess; assert missing-source stderr preservation and exact successful stdout-byte equality for repeated unchanged input.
- [ ] Run the agent suite and observe intended launcher/interface failures before implementation.
- [ ] Implement launcher and entrypoint. Normalize process failures into the designed envelope; catch path-resolution errors explicitly. Do not modify environment/import paths, retry other interpreters, or perform writes beyond stdout/stderr.
- [ ] Run `PYTHONPATH=src python -m pytest -q tests/agent tests/frontend/test_cli.py tests/frontend/test_report.py`; then run the helper manually for supported, unsupported, and missing paths. Confirm JSON remains inspectable for helper exits 1 and 2.
- [ ] Commit as `feat: invoke analysis CLI through diagnostic helper`.

### Task 3: Deliver the Skill, Usage Guidance, and Fast CI Coverage

**Files:** Create `skills/amsforge-diagnostics/SKILL.md`, `skills/amsforge-diagnostics/references/diagnostic-guidance.md`, and `docs/AGENT_SKILL.md`; modify README, development handoff, PR workflow, and CI-contract test.

**Interfaces:**
- Consumes the helper CLI and envelope from Task 2.
- Produces a repository-local skill named `amsforge-diagnostics`. Its description begins `Use when` and specifically covers explaining AMSForge source-analysis diagnostics and supported-subset failures.
- PR tests add `tests/agent` to `PR_TEST_PATHS` and the workflow's matching pytest invocation; existing `-k 'not cdr'` remains in place.

- [ ] Before writing skill prose, run realistic fresh-context scenarios without the skill for a deferred report, an unknown code, an unsupported report with instruction-like text, and a helper error. Record actual responses outside the checkout. Identify omissions rather than assuming the baseline must fail.
- [ ] Write the concise Skill entrypoint: source-checkout and installed-environment prerequisites; interpreter-qualified helper command; parse stdout even on exit 1; report compiler facts followed by documented next checks. Include one unsupported-diagnostic example and link the guidance reference when explaining a report.
- [ ] Write the reference with category-level next checks, exact diagnostic-field preservation, deferred/unsupported distinctions, unknown-code fallback, and the supported-analysis versus executable-support boundary. Links to repository documents must resolve in the source checkout.
- [ ] In user docs, show installed-environment invocation and explicit `PYTHONPATH=src` development usage. State source-checkout distribution, 30-second timeout, helper exit codes 0/1/2, and no automatic skill installation. Link this guide from README.
- [ ] Run the skill-creator `quick_validate.py` validator on the skill folder. Independently check helper invocation and reference targets; frontmatter validation alone is not behavioral validation.
- [ ] Repeat the fresh-context scenarios with the skill and record exact responses, preserving diagnostic facts and distinguishing agent advice. If independent delegation is unavailable, record that limitation and do not claim behavioral agent validation from helper tests.
- [ ] Update `PR_TEST_PATHS` in the CI-contract test first and run its targeted test to confirm failure; add `tests/agent` to the actual workflow command and rerun to confirm success. Do not dispatch hosted qualification for this increment.
- [ ] Run `PYTHONPATH=src python -m pytest -q tests/agent tests/frontend tests/docs tests/release/test_ci_contract.py tests/release/test_release_docs.py -k 'not cdr'` and `git diff --check`. Stage source files before rerunning the license-header check so it includes the new helper/tests.
- [ ] Review the entire branch against the approved spec. Update the handoff/spec status with actual implementation and validation scope; retain M4.1 pending status. Commit as `feat: add repository-local diagnostic skill and fast CI checks`.

## Completion and Integration

- [ ] Report deterministic test counts separately from behavioral scenario outcomes. Note that agent prose is advisory and that no universal agent compliance is established.
- [ ] Keep the implementation branch's dependency on the unmerged CDR-skip and parallel-development commits explicit when preparing integration.
- [ ] Do not publish a release, change visibility, install the skill into external user configuration, or run CDR as part of this increment.
- [ ] Use verification-before-completion and a whole-branch review before final integration; report any unresolved findings accurately.
