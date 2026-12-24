# Loop Contract Envelope Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `--format envelope` to `analyze`, `compile`, `simulate` and `check`, so each stage of the pure-analog loop returns one JSON envelope with a shared status vocabulary, structured diagnostics and bounded tool-log excerpts, plus a registry and stability policy for diagnostic codes.

**Architecture:** A new package `src/amsforge/loop_contract/` holds the envelope builder/validator (`envelope.py`) and per-command adapters (`adapters.py`) that call the same library functions the text paths call and translate results and exceptions into envelopes. `cli.py` gets flags and small dispatch branches; default text behavior is untouched. `SimulationError` gains optional tool-stream and fault fields so a failed `simulate` can report logs without publishing a directory.

**Tech Stack:** Python 3.11 standard library; pytest. Reuses `amsforge.verification.jsonio.canonical_json`.

**Spec:** `docs/superpowers/specs/2026-12-20-loop-contract-design.md`

## Refinements to the spec (decided while planning; the spec is otherwise binding)

- `SimulationError` stage `"output"` is also raised for deck faults (`testbench is not valid UTF-8`, `testbench does not bind the generated model`), and `tests/backend/test_simulate.py` asserts that stage. Stages stay unchanged; a new field `model_fault: bool = False` tells model/input faults (`failed`) from environment faults (`error`). This replaces the spec's "stage `source`/`testbench` mean `failed`" assumption.
- For `analyze` the envelope `diagnostics` mirrors the report's frontend diagnostics (they are the stage's run-level diagnostics, not per-construct), so the agent can act without opening `result`. `check` keeps requirement diagnostics inside `result` only.
- New code `AF7006` (AMS-IR failed validation) covers `IRValidationError`; `AF7001`-`AF7005` as in the spec.
- `EventExecutionError` is not reachable in the pure-analog loop and is not mapped. Option-combination errors (for example `--format envelope` with `--project`, event-only sources, mixed sources) stay text with exit 2, like argparse usage errors.

## Global Constraints

- Envelope `schema_version` is `"1.0"`; `status` in `ok|failed|error`; `stage` in `analyze|ir|backend|source|testbench|openvaf|ngspice|output|simulate|check`; `origin` in `frontend|lowering|tool|check`.
- Log excerpt: last 4096 bytes of each stream, UTF-8 boundary safe, with `truncated` and `total_bytes`; tools `openvaf` and `ngspice` only; streams `stdout`, `stderr`.
- Envelope mode prints exactly one canonical JSON document on stdout and nothing on stderr (except text option errors, exit 2). `exit_code` equals the process exit code and the numbers of the text path are unchanged.
- Default text output, exit codes, `analyze --format json` and the native `check` result stay byte-identical; existing tests stay green unchanged except the one `check --help` option-set assertion named in Task 5.
- Code in `src/amsforge/loop_contract/`; every new `.py` file has the two-line license header copied from its siblings (`tests/docs/test_license_headers.py`).
- Python >= 3.11; no new dependencies; docs, comments and commit messages in English; commits end with the attribution lines from the session reminder.
- Test command prefix: `PYTHONPATH=src:. python3 -m pytest`.

## Review Focus

- A tool log of several MB or with invalid UTF-8 bytes yields a bounded, valid-UTF-8 excerpt with the true `total_bytes` (Task 1, Task 4).
- A source with a syntax error makes `compile` and `simulate` return `failed` with the first `AF####` code and its span, not `error` (Task 4).
- `--format envelope` combined with `--project`, `--bridges`, an event-only or mixed source gives a clear text error and exit 2, never a misleading envelope (Task 5).
- An existing output destination or missing parent in envelope mode is `error` at stage `output`, nothing is overwritten (Task 4).
- Nonexistent or unreadable source path is `error` with `AF7001`, and text-mode stderr and exit codes for the same failures are unchanged (Task 4, Task 5).

---

## File Structure

| File | Responsibility |
| --- | --- |
| `src/amsforge/loop_contract/__init__.py` | package marker |
| `src/amsforge/loop_contract/envelope.py` | builders, validator, canonical rendering |
| `src/amsforge/loop_contract/adapters.py` | per-command envelope producers and exception classification |
| `src/amsforge/backends/ngspice/simulate.py` | `SimulationError` gains `stdout`, `stderr`, `model_fault` |
| `src/amsforge/spec_check/commands.py` | extract `evaluate_check` and `write_result` for reuse |
| `src/amsforge/cli.py` | `--format` flags and envelope dispatch |
| `tests/loop_contract/` | `__init__.py`, `test_envelope.py`, `test_adapters.py`, `test_cli_envelope.py` |
| `docs/LOOP_CONTRACT.md`, `docs/DECISIONS.md`, `README.md`, `docs/SPEC_CHECK.md`, `docs/ROADMAP.md` | documentation |
| `tests/docs/test_loop_contract_registry.py` | every code in `src/` is registered |

---

### Task 1: Envelope builder and validator

**Files:**
- Create: `src/amsforge/loop_contract/{__init__,envelope}.py`, `tests/loop_contract/{__init__,test_envelope}.py`

**Interfaces:**
- Produces in `envelope.py`:
  - constants `SCHEMA_VERSION="1.0"`, `STATUSES`, `STAGES`, `ORIGINS`, `LOG_LIMIT=4096`
  - `diagnostic(code: str, message: str, *, origin: str, severity: str = "error", span: dict | None = None) -> dict` (keys `code, severity, origin, message, span`)
  - `log_entry(tool: str, stream: str, text: str) -> dict` (keys `tool, stream, excerpt, truncated, total_bytes`)
  - `artifact(role: str, path: Path | str) -> dict` (keys `role, path, sha256`; `path` kept as given; reads the file, so a missing file raises `OSError`)
  - `build_envelope(*, command: str, stage: str, status: str, exit_code: int, diagnostics=(), artifacts=(), logs=(), result: dict | None = None) -> dict` with keys `schema_version, tool {name:"amsforge", version: amsforge.__version__}, command, stage, status, exit_code, diagnostics, artifacts, logs, result`
  - `validate_envelope(envelope: dict) -> None` (raises `ValueError`); `render_envelope(envelope: dict) -> str` (validates, canonical JSON plus newline).

- [ ] **Step 1: Write failing tests in `test_envelope.py`.** `diagnostic` returns the five keys with defaults; unknown `origin`/`severity` raise `ValueError`. `log_entry("ngspice","stderr","abc")` → `excerpt=="abc"`, `truncated is False`, `total_bytes==3`. `log_entry("ngspice","stderr","é"*3000)` → `total_bytes==6000`, `truncated is True`, `len(excerpt.encode())<=4096`, `excerpt` is all `é` (no split character); `"x"*5_000_000` → excerpt length 4096, `total_bytes==5000000`; text containing lone surrogates or a NUL still renders through `render_envelope` as valid UTF-8 JSON. Unknown tool or stream raises. `artifact("ir", path)` hashes a tmp file and keeps `path` verbatim; missing file raises `OSError`. `build_envelope` happy path has exactly the ten top-level keys and `tool == {"name":"amsforge","version":amsforge.__version__}`. `validate_envelope` rejects each of: bad status, bad stage, non-int `exit_code`, `bool` exit code, missing key, extra key, `ok` with an `error`-severity diagnostic, `result` not dict/None, logs on a stage other than `openvaf`/`ngspice`. `render_envelope` output ends with `"\n"`, has sorted keys, and two calls are byte-identical.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/loop_contract/test_envelope.py -q`; expect FAIL (import error).
- [ ] **Step 3: Implement** per the Interfaces block. Excerpt: encode with `errors="replace"`, keep the last 4096 bytes, decode with `errors="ignore"` so a leading partial sequence is dropped. Use `amsforge.verification.jsonio.canonical_json` for rendering.
- [ ] **Step 4: Run** the test file and `tests/docs/test_license_headers.py`; expect pass.
- [ ] **Step 5: Commit** `feat: add the loop contract envelope`.

### Task 2: Tool streams and fault flag on `SimulationError`

**Files:**
- Modify: `src/amsforge/backends/ngspice/simulate.py`
- Test: `tests/backend/test_simulate.py` (append new tests; existing tests untouched)

**Interfaces:**
- Produces: `SimulationError(stage: str, detail: str, stdout: str = "", stderr: str = "", model_fault: bool = False)`; `str(exc)` is still `detail`; positional construction with two arguments keeps working.

- [ ] **Step 1: Write failing tests** reusing the `fail_run` fake pattern of `test_simulate_failures_cleanup_only_private_staging` (patch `simulate.subprocess.run`): openvaf nonzero exit → `exc.stderr == "compiler rejected model"`, `exc.stdout == ""`, `exc.model_fault is True`; ngspice nonzero → `exc.stderr == "analysis failed"`, `model_fault True`; `no_rows` → `exc.stdout` contains `"No. of Data Rows : 0"`, `model_fault True`; `missing_osdi` → `model_fault True` and the openvaf streams are carried; a missing tool (`FileNotFoundError`) → `model_fault is False` and empty streams; deck not UTF-8 and deck not binding the model (stage `output`) → `model_fault True`; source not UTF-8 → `model_fault True`; unreadable source or testbench file, missing output parent, existing destination → `model_fault False`; `str(exc) == exc.detail` everywhere.
- [ ] **Step 2: Run** the new tests; expect FAIL (`unexpected keyword`/attribute errors).
- [ ] **Step 3: Implement.** Add the three defaulted fields to the frozen dataclass (keep `stage`, `detail` order) and set them at the raise sites: `model_fault=True` for deck UTF-8, deck binding, source UTF-8, openvaf nonzero, missing/empty `model.osdi`, ngspice nonzero, no completed analysis rows; pass `stdout`/`stderr` from the `CompletedProcess` at the openvaf and ngspice sites; leave everything else default.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/backend/test_simulate.py -q`; expect all pass (old and new).
- [ ] **Step 5: Commit** `feat: carry tool streams and fault class on SimulationError`.

### Task 3: Analyze and check adapters

**Files:**
- Create: `src/amsforge/loop_contract/adapters.py`, `tests/loop_contract/test_adapters.py`
- Modify: `src/amsforge/spec_check/commands.py`

**Interfaces:**
- Consumes: Task 1 builders; `amsforge.frontend.analyzer.analyze_source`; `amsforge.frontend.report.build_report`, `render_json`; `Diagnostic.span.to_dict()`.
- Produces:
  - `spec_check.commands.evaluate_check(run_dir: Path, spec_path: Path, *, expect_spec_sha256: str | None) -> dict` (returns the native result; raises `CheckError`/`OSError`) and `write_result(result: dict, output: Path | None) -> None` (stdout or `publish_report`, with the `CHK-OUTPUT` mapping); `run_check` is rebuilt on them with identical behavior (its existing tests are the guard).
  - `adapters.analyze_envelope(source: str) -> tuple[dict, int]` and `adapters.check_envelope(run_dir: Path, spec_path: Path, *, expect_spec_sha256: str | None, output: Path | None) -> tuple[dict, int]`; each returns the envelope and the exit code the text path returns.

- [ ] **Step 1: Write failing tests.** `analyze_envelope` on `tests/integration/fixtures/gain.vams`: `status=="ok"`, `stage=="analyze"`, `exit_code==0`, `result` equals `json.loads(render_json(build_report(...)))`. A source with a deferred construct (find one in `tests/frontend`) → `failed`, `exit_code==0`, diagnostics mirror the report (code, message, span dict). A syntax-error source → `failed`, `exit_code==1`, first diagnostic code `AF1xxx` with a span. Nonexistent path → `error`, `exit_code==1`, one diagnostic `AF7001` origin `tool`, `result is None`. `check_envelope` using `tests/spec_check/conftest.make_run`: pass → `ok`/0 with `result["status"]=="pass"` and `diagnostics==[]`; failing requirement → `failed`/1; errored requirement → `error`/2 with `result` kept; invalid spec → `error`/2, diagnostic `CHK-SPEC-INVALID` origin `check`, `result is None`; `output` given → artifact role `result` with the written file's SHA-256; existing output file → `error`/2 `CHK-OUTPUT`. Every envelope passes `validate_envelope`. A refactor guard: `tests/spec_check/test_commands.py` passes unchanged.
- [ ] **Step 2: Run** the new tests; expect FAIL.
- [ ] **Step 3: Implement** the refactor of `run_check` first (extract `evaluate_check`, `write_result`), then the two adapters. Mapping: analyze report status `supported`→`ok`, everything else `failed`; `exit_code` 1 when the report status is `error`, else 0. Check status `pass/fail/error`→`ok/failed/error`; `CheckError` and `OSError` (as `CHK-IO`) → `error`, exit 2.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/loop_contract tests/spec_check -q`; expect pass.
- [ ] **Step 5: Commit** `feat: add analyze and check envelope adapters`.

### Task 4: Compile and simulate adapters

**Files:**
- Modify: `src/amsforge/loop_contract/adapters.py`, `tests/loop_contract/test_adapters.py`

**Interfaces:**
- Consumes: Tasks 1-3; `render_backend_source`, `publish_backend_artifacts`, `run_simulation`, `build_analog_ir`, `build_event_ir`, `render_ir_json`, `analyze_text`.
- Produces:
  - `class EnvelopeUnsupported(Exception)` (message is a usage text)
  - `classify_exception(exc: BaseException, *, stage: str) -> tuple[str, str, list[dict], list[dict]]` returning `(stage, status, diagnostics, logs)`.
  - `compile_ir_envelope(source: str, output: str) -> tuple[dict, int]`; `compile_backend_envelope(source: str, output_dir: str) -> tuple[dict, int]`; `simulate_envelope(source: str, testbench: str, output_dir: str) -> tuple[dict, int]`; all return the envelope and the text path's exit code (failures 1, mixed-domain simulate 2).
- Classification table: `IRBuildError`→`failed`, its diagnostic's code/message/span, origin `frontend`; `BackendLoweringError`→`failed`, `AF6001`, `exc.span`, origin `lowering`; `IRValidationError`→`failed`, `AF7006`; `SimulationError` stage `openvaf`→`AF7003`, `ngspice`→`AF7004`, `source`→`AF7001`, `testbench`→`AF7002`, `output`→`AF7005`; status `failed` when `model_fault` else `error`; logs from `stdout`/`stderr` for stages `openvaf`/`ngspice` only; `OSError`/`UnicodeError` → `error`, `AF7001`.

- [ ] **Step 1: Write failing tests.**
  - `compile_ir_envelope` on `gain.vams`: `ok`, stage `ir`, artifact role `ir` whose SHA-256 equals the written file's; a syntax-error source → `failed`, `exit_code 1`, code and span equal to what the text path prints (parse `file:line:col: error: CODE` from `capsys` of `main(["compile", src, "--emit-ir", out])`); a mixed-domain source → `failed`, `AF5001`; existing destination directory as `output` or unwritable parent → `error`, `AF7005`, no replacement; nonexistent source → `error`/`AF7001`.
  - `compile_backend_envelope`: `ok`, stage `backend`, artifacts roles `model.va` and `model.cir` with hashes; lowering failure → `failed`/`AF6001`; existing output dir → `error`/`AF7005`.
  - `simulate_envelope` with `simulate.subprocess.run` patched as in `test_simulate_failures_cleanup_only_private_staging`: success → `ok`, stage `simulate`, artifacts list every regular file in the run dir (roles are file names, sorted) including `manifest.json`; openvaf nonzero → `failed`, stage `openvaf`, `AF7003`, `logs` has the openvaf `stderr` excerpt `"compiler rejected model"` and nothing was published (`output_dir` absent); ngspice nonzero → `failed`/`AF7004`; a 5 MB ngspice stderr → excerpt 4096 bytes, `total_bytes` 5000000, `truncated True`; invalid UTF-8 bytes in a stream (use `errors="replace"` text) stay valid JSON; tool missing → `error` with `AF7003`/`AF7004` per tool; deck not binding → `failed`/`AF7005` stage `output`; existing destination → `error`/`AF7005`; unreadable source file → `error`/`AF7001`; mixed-domain source → `failed`, `AF5001`, `exit_code 2`; syntax-error source → `failed` with the first `AF####` code and span; event-only source and `testbench` missing handling raise `EnvelopeUnsupported`.
  - Every envelope passes `validate_envelope`; running each success twice yields byte-identical `render_envelope` output (no timestamps or other run-dependent fields).
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/loop_contract/test_adapters.py -q`; expect the new tests FAIL.
- [ ] **Step 3: Implement.** Mirror the library calls and ordering of `_run_compile`, `_run_backend_compile` and the pure-analog branch of the `simulate` command in `cli.py` (analysis, event/analog classification, build, publish) without calling the CLI's printing functions; produce diagnostics only through `classify_exception` and `diagnostic`.
- [ ] **Step 4: Run** the adapters tests plus `tests/backend/test_simulate.py`; expect pass.
- [ ] **Step 5: Commit** `feat: add compile and simulate envelope adapters`.

### Task 5: CLI wiring

**Files:**
- Modify: `src/amsforge/cli.py`, `tests/spec_check/test_commands.py` (one assertion)
- Create: `tests/loop_contract/test_cli_envelope.py`

**Interfaces:**
- Consumes: Task 3 and 4 adapters, `render_envelope`.
- Produces: options `compile --format {text,envelope}` and `simulate --format {text,envelope}` (default `text`); `analyze --format {text,json,envelope}`; `check --format {native,envelope}` (default `native`).

- [ ] **Step 1: Write failing tests through `main([...])`.** For each command the envelope on stdout equals `render_envelope` of the adapter's result, stderr is empty and the return code equals `envelope["exit_code"]`: `analyze gain.vams --format envelope`; `compile gain.vams --emit-ir out --format envelope`; `compile ... --backend ngspice --output-dir d --format envelope`; `simulate` (patched subprocess, as in Task 4) with `--testbench`; `check --run ... --spec ... --format envelope`. Regression: before touching `cli.py`, run the text-mode `analyze`, `compile --emit-ir` and `simulate` (patched subprocess) for a success and a failing source and paste their exact stdout, stderr and return codes into the test as literals; after wiring they must still match. Also `analyze --format json` bytes equal the native report. A synthetic loop test runs `analyze`, `compile --emit-ir` and `check` (on a hand-built run from `make_run`) in envelope mode and validates every envelope; the real `simulate` end to end is covered by the patched-subprocess test and, with openvaf and ngspice installed, by the existing spec check end-to-end test. Option errors stay text and exit 2 with empty stdout: `--format envelope` with `--project`, with `--bridges`, `simulate` of an event-only source, `simulate` without `--testbench`, `analyze --bridges` combos; the message starts `amsforge <command>:`. Update `tests/spec_check/test_commands.py::test_cli_has_no_option_that_can_change_a_limit` so the expected option set also contains `--format` (presentation only).
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/loop_contract/test_cli_envelope.py -q`; expect FAIL.
- [ ] **Step 3: Implement** the argparse options and dispatch branches placed after the existing usage validation of each command (so usage errors keep their text and codes); write the envelope with `sys.stdout.write(render_envelope(...))`; translate `EnvelopeUnsupported` into `print(f"amsforge {command}: {exc}", file=sys.stderr); return 2`. Add the `check --format` option to `check_command` and route to `check_envelope`.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/loop_contract tests/spec_check tests/verification/test_cli.py tests/backend tests/docs -q`; expect pass.
- [ ] **Step 5: Commit** `feat: add --format envelope to the loop commands`.

### Task 6: Registry, documentation and decision record

**Files:**
- Create: `docs/LOOP_CONTRACT.md`, `tests/docs/test_loop_contract_registry.py`
- Modify: `docs/DECISIONS.md` (append ADR-044), `README.md`, `docs/SPEC_CHECK.md`, `docs/ROADMAP.md`

- [ ] **Step 1: Write the failing tests.** `test_every_diagnostic_code_in_src_is_registered`: collect every match of `AF\d{4}` and `CHK-[A-Z]+(?:-[A-Z]+)*` in all `src/**/*.py`, and assert each appears in a table row of `docs/LOOP_CONTRACT.md` (row starts with the code in backticks). A contract test asserts `docs/LOOP_CONTRACT.md` names the five envelope sections (envelope schema, status mapping, registry, stability policy, agent loop), the flag `--format envelope`, `AF7001`..`AF7006`, the 4096-byte excerpt limit, and that `README.md` and `docs/SPEC_CHECK.md` link to it; ADR-044 exists and links the doc; the ROADMAP v1.0 status mentions the loop contract.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/docs -q`; expect the new tests FAIL.
- [ ] **Step 3: Write `docs/LOOP_CONTRACT.md`:** the envelope schema with an example, the mapping table (with the refinements above), the registry table (every code with meaning, origin and status `active`; retire policy), the stability policy from the spec, the agent loop procedure (including "never edit the spec file, limits, reference data or the deck's analysis settings", and "exit 2 with non-JSON stdout means harness error"), and the limits (pure-analog only; excerpts may contain host paths; exit-code inconsistencies are documented not fixed). Add ADR-044 (decision, evidence = spec, consequences, supersedes nothing), README section linking the doc, a cross reference in `docs/SPEC_CHECK.md`, and the ROADMAP v1.0 status sentence.
- [ ] **Step 4: Run the whole regression:** `PYTHONPATH=src:. python3 -m pytest tests -q --ignore=tests/integration --ignore=tests/performance -p no:cacheprovider > full.log 2>&1` (redirect; long), read the summary, and compare any failure with `main`. Known unrelated failures on `main`: `tests/container/test_container_smoke.py` (four, `docker/prepare-context.sh`), `test_parser_tables.py::test_staleness_the_shipped_tables_match_the_grammar`, `test_evidence.py::test_non_cdr_artifacts_unchanged`. Report totals honestly.
- [ ] **Step 5: Commit** `docs: document the loop contract and record ADR-044`.
