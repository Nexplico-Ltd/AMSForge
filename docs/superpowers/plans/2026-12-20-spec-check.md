# Spec Check (`amsforge check`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `amsforge check`, which judges a pure-analog transient `amsforge simulate` run against a human-written JSON spec check file and returns a deterministic per-requirement verdict.

**Architecture:** A new package `src/amsforge/spec_check/` reads saved artifacts only (`manifest.json`, `testbench.cir`, `trace.dat`, the spec file, reference CSVs). Pure measurement functions sit under an evaluator that builds a canonical JSON result; `commands.py` maps it to exit codes and is wired into `cli.py` like `verify`.

**Tech Stack:** Python 3.11 standard library only; pytest. Reuses `amsforge.verification.jsonio` (`strict_json`, `canonical_json`) and `amsforge.verification.publish.publish_report`.

**Spec:** `docs/superpowers/specs/2026-12-20-spec-check-design.md`

## Global Constraints

- Python >= 3.11, no new dependencies (`pyproject.toml`).
- Every new `.py` file starts with the license header copied from its sibling files (`src/...`: the two-line `# Copyright 2026 Nexplico Ltd. ...` header; `tests/...`: the one-line header); `tests/docs/test_license_headers.py` enforces it.
- Docs, comments, commit messages in English. Commits end with the attribution lines from the session reminder.
- Exit codes: pass 0, any requirement failed and none errored 1, everything else (invalid input, unsupported run, any requirement `error`, operational failure) 2. Operational vs input is told apart by diagnostic code only.
- No CLI flag may override a limit, tolerance or window. `--expect-spec-sha256` only pins the spec bytes.
- Never report `pass` on insufficient data; never choose among ambiguous signals.
- Arithmetic is plain float64 using `+ - * /`, comparisons and `math.log10` (dB only), evaluated in a fixed order.
- Test command prefix: `PYTHONPATH=src:. python3 -m pytest` (no `.venv` in this checkout).
- Diagnostic codes are exactly: `CHK-SPEC-INVALID`, `CHK-SPEC-HASH`, `CHK-RUN-INVALID`, `CHK-RUN-UNSUPPORTED`, `CHK-TRACE-INVALID`, `CHK-SIGNAL-UNKNOWN`, `CHK-SIGNAL-AMBIGUOUS`, `CHK-WINDOW-EMPTY`, `CHK-NO-CROSSING`, `CHK-EDGE-POINTS`, `CHK-LEVELS`, `CHK-GAIN-DOMAIN`, `CHK-REF-INVALID`, `CHK-REF-HASH`, `CHK-REF-SPAN`, `CHK-OUTPUT`, `CHK-IO`.

## Review Focus

- A deck without `set wr_singlescale`/`set wr_vecnames`, or an `op` deck, produces a `trace.dat` that is not a transient trace: must give `CHK-TRACE-INVALID` with a hint naming the two `set` lines (Task 1).
- Spec writes `V(out)` where the header has `v(out)`: `CHK-SIGNAL-UNKNOWN` listing the available names, never a case-folded guess (Task 1, Task 4).
- Flat signal with `"levels": "auto"` (high == low) or duplicate trace times at a discontinuity: `CHK-LEVELS` / exact crossing time, never a division by zero (Task 3).
- Reference CSV with a UTF-8 BOM, CRLF line endings, a header row, scientific notation or trailing blank lines: parsed; unsorted or duplicate times, one column, NaN: rejected (Task 1).
- Truncated `trace.dat` (last row short) or a trace over the size limit: `CHK-TRACE-INVALID`, not a partial verdict (Task 1).

---

## File Structure

| File | Responsibility |
| --- | --- |
| `src/amsforge/spec_check/__init__.py` | package marker, docstring |
| `src/amsforge/spec_check/errors.py` | `CheckError` carrying a diagnostic code |
| `src/amsforge/spec_check/files.py` | safe regular-file reads |
| `src/amsforge/spec_check/trace.py` | `parse_trace`, `parse_reference_csv`, `Trace` |
| `src/amsforge/spec_check/spec.py` | strict spec parsing into dataclasses |
| `src/amsforge/spec_check/measure.py` | pure measurement functions |
| `src/amsforge/spec_check/run.py` | `load_run` validation of a simulate directory |
| `src/amsforge/spec_check/evaluate.py` | requirement evaluation, result building |
| `src/amsforge/spec_check/commands.py` | `run_check` and exit codes |
| `src/amsforge/cli.py` | add the `check` subcommand |
| `tests/spec_check/` | `__init__.py`, `conftest.py`, one test module per source module, e2e |
| `tests/integration/fixtures/gain_tran.cir` | transient deck for the end-to-end test |
| `docs/SPEC_CHECK.md`, `docs/DECISIONS.md`, `README.md`, `docs/ROADMAP.md` | documentation |

---

### Task 1: Errors, safe reads, trace and reference parsing

**Files:**
- Create: `src/amsforge/spec_check/{__init__,errors,files,trace}.py`, `tests/spec_check/{__init__,test_trace}.py`

**Interfaces:**
- Produces:
  - `class CheckError(ValueError)`: `__init__(self, code: str, message: str)`, attributes `code`, `message`; `str(exc) == f"{code}: {message}"`.
  - `files.read_regular_file(root: Path, relative: str, *, limit: int = 268435456) -> bytes`: refuses absolute paths, `..`, symlink components and non-regular files (`CHK-IO`), and size over `limit` (`CHK-TRACE-INVALID` is raised by callers; here `CHK-IO`).
  - `@dataclass(frozen=True) class Trace: names: tuple[str, ...]; times: tuple[float, ...]; columns: tuple[tuple[float, ...], ...]` with method `signal(self, name: str) -> tuple[float, ...]` (exact, case-sensitive match; `CHK-SIGNAL-UNKNOWN` message lists available names; two header entries with one name give `CHK-SIGNAL-AMBIGUOUS`).
  - `parse_trace(content: bytes) -> Trace`; `parse_reference_csv(content: bytes) -> tuple[tuple[float, ...], tuple[float, ...]]`.

- [ ] **Step 1: Write failing tests in `tests/spec_check/test_trace.py`.** Assert: `parse_trace(b"time v(in) v(out)\n0 0 0\n1e-9 1 2\n")` gives `names == ("v(in)", "v(out)")`, `times == (0.0, 1e-9)`, `signal("v(out)") == (0.0, 2.0)`. Each of these raises `CheckError` with the stated code: header not starting with `time` (an `op` trace `v(in) v(out)`) and a header containing `time` twice (message contains `wr_singlescale` and `wr_vecnames`) → `CHK-TRACE-INVALID`; short final row, `nan`/`inf` value, decreasing time, fewer than 2 rows, non-UTF-8 → `CHK-TRACE-INVALID`; equal consecutive times are accepted; `signal("V(out)")` → `CHK-SIGNAL-UNKNOWN` with `v(out)` in the message; duplicate header name `v(a) v(a)` → `CHK-SIGNAL-AMBIGUOUS`. Reference CSV: BOM + CRLF + `time,value` header + sci-notation + trailing blank line parses to the expected tuples; a headerless file parses; unsorted, duplicate times, one column, three columns, NaN, fewer than 2 rows → `CHK-REF-INVALID`. `read_regular_file`: symlink component, `..`, absolute path, directory and over-limit file (pass `limit=4`) each raise `CheckError`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/spec_check/test_trace.py -q`; expect import errors/FAIL.
- [ ] **Step 3: Implement** the four modules per the Interfaces block. `parse_trace` splits on whitespace, uses `float()` and `math.isfinite`; reference CSV strips a leading BOM, treats exactly one leading non-numeric line as a header, requires strictly increasing times.
- [ ] **Step 4: Run** the same command; expect all pass. Run `PYTHONPATH=src:. python3 -m pytest tests/docs/test_license_headers.py -q`; expect pass.
- [ ] **Step 5: Commit** `feat: add spec check trace and reference readers` (add the new files by path).

### Task 2: Spec file parsing

**Files:**
- Create: `src/amsforge/spec_check/spec.py`, `tests/spec_check/test_spec.py`

**Interfaces:**
- Consumes: `CheckError`, `strict_json` from `amsforge.verification.jsonio` (its `VerificationError` is converted to `CheckError("CHK-SPEC-INVALID", ...)`).
- Produces:
  - `@dataclass(frozen=True) class Window: start: float; stop: float`
  - `@dataclass(frozen=True) class Requirement` with fields `id: str; kind: str; window: Window; signal: str | None = None; output: str | None = None; input: str | None = None; levels: tuple[float, float] | str = "auto"; thresholds: tuple[float, float] = (0.1, 0.9); min: float | None = None; max: float | None = None; unit: str = "V/V"; basis: str = "peak_to_peak"; min_edge_points: int = 5; reference_path: str | None = None; reference_sha256: str | None = None; band_abs: float | None = None; band_rel: float | None = None`
  - `@dataclass(frozen=True) class Spec: requirements: tuple[Requirement, ...]`
  - `parse_spec(content: bytes) -> Spec`.

- [ ] **Step 1: Write failing tests** covering the design's example file (all three kinds parse to the expected `Requirement` values, windows as floats), and each rejection as `CheckError` with code `CHK-SPEC-INVALID`: wrong or missing `schema_version`, unknown top-level field, unknown field for the kind (e.g. `basis` on `rise_time`), duplicate JSON key, duplicate requirement `id`, id not matching `^[A-Za-z][A-Za-z0-9_.-]{0,63}$`, unknown `kind`, empty `requirements`, scalar kind with neither `min` nor `max`, `min > max`, window missing, window `from > to`, window value not a decimal string (`"1e-6"` and `"0.5"` accepted; `"-1"`, `"abc"`, number type rejected), `thresholds` not `0 < low < high < 1`, `levels` neither `"auto"` nor `{"low","high"}` numbers with `low < high`, `min_edge_points < 2`, `unit` not `V/V`/`dB`, `basis` not `peak_to_peak`/`mean`, `waveform_band` missing `reference.path`/`reference.sha256` (64 hex) or `band.abs`/`band.rel` (finite, `>= 0`, both required), `reference.path` absolute or containing `..`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/spec_check/test_spec.py -q`; expect FAIL.
- [ ] **Step 3: Implement `parse_spec`.** Allowed fields per kind: `rise_time`/`fall_time`: `id, kind, signal, window, levels, thresholds, min, max, min_edge_points`; `gain`: `id, kind, output, input, window, unit, basis, min, max`; `final_value`/`min_value`/`max_value`: `id, kind, signal, window, min, max`; `waveform_band`: `id, kind, signal, window, reference, band`. Window text must match `^[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?$` and is converted with `float(Decimal(text))`.
- [ ] **Step 4: Run** the test file and the license-header test; expect pass.
- [ ] **Step 5: Commit** `feat: parse spec check files strictly`.

### Task 3: Measurement functions

**Files:**
- Create: `src/amsforge/spec_check/measure.py`, `tests/spec_check/test_measure.py`

**Interfaces:**
- Consumes: `CheckError`.
- Produces (all take plain tuples of floats; windows are applied by the caller via `window_slice`):
  - `window_slice(times: tuple[float, ...], start: float, stop: float) -> slice` (inclusive bounds; empty selection raises `CHK-WINDOW-EMPTY`).
  - `@dataclass(frozen=True) class Edge: duration: float; start_time: float; end_time: float; points: int`
  - `edge_time(times, values, *, rising: bool, levels: tuple[float, float] | str, thresholds: tuple[float, float], min_edge_points: int) -> Edge`
  - `peak_to_peak(values) -> float`; `time_weighted_mean(times, values) -> float` (trapezoid; needs >= 2 points and positive span else `CHK-WINDOW-EMPTY`).
  - `gain(out_times, out_values, in_values, *, basis: str, unit: str) -> float`
  - `@dataclass(frozen=True) class Band: evaluated: int; violations: int; min_margin: float; worst_time: float; worst_value: float; worst_reference: float`
  - `band_check(times, values, ref_times, ref_values, abs_tol: float, rel_tol: float) -> Band`

- [ ] **Step 1: Write failing tests with analytic expectations** (`pytest.approx(..., abs=1e-12)`): ramp 0→1 between t=1 and t=2 sampled every 0.1 with flat ends: `rise_time` with `levels=(0,1)` default thresholds gives `0.8`, `start_time == 1.1`, `end_time == 1.9`, `points == 9`; `levels="auto"` gives the same; falling mirror gives `0.8` for `fall_time`; custom thresholds `(0.2, 0.8)` give `0.6`; a trace already above the low threshold at its first point → `CHK-NO-CROSSING`; never reaching the high threshold → `CHK-NO-CROSSING`; fewer than `min_edge_points` points between the crossings → `CHK-EDGE-POINTS` (and passes with `min_edge_points=2`); flat signal with `"auto"` → `CHK-LEVELS`; two equal consecutive times at a step edge yield the crossing at that time with no `ZeroDivisionError`. Gain: out `= 2*in` sine samples → `2.0` (V/V), `20*log10(2)` (dB); `basis="mean"` on constant 2 V over constant 1 V → `2.0`; zero input span → `CHK-GAIN-DOMAIN`; negative mean ratio in dB → `CHK-GAIN-DOMAIN`; zero output span in dB → `CHK-GAIN-DOMAIN`; mismatched lengths → `CHK-TRACE-INVALID`. `time_weighted_mean` of a 0→2 ramp over t=0..1 is `1.0`. Band: reference constant `1.0`, abs `0.25`, rel `0.0`: value `1.25` passes with `min_margin == 0.0`, `1.5` fails with `violations == 1` and the worst point recorded; `rel` term widens the tolerance (`ref=4.0, rel=0.25` allows `|d| <= 1.0`); interpolation of the reference at trace times is linear; a trace time outside the reference span → `CHK-REF-SPAN`; empty window → `CHK-WINDOW-EMPTY`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/spec_check/test_measure.py -q`; expect FAIL.
- [ ] **Step 3: Implement.** Rising crossing of `level` is the first segment `i` with `v[i] < level <= v[i+1]`; falling is `v[i] > level >= v[i+1]`; time is `t[i] + (level - v[i]) * (t[i+1] - t[i]) / (v[i+1] - v[i])` (the segment's start time when `t[i+1] == t[i]`). A rising edge is the first low-threshold crossing then the first high-threshold crossing at or after that segment; falling uses the high threshold first. Thresholds map to levels as `low + f*(high-low)`. `points` counts trace points with `start_time <= t <= end_time`. `levels="auto"` uses window min and max. Band margin per point is `(abs_tol + rel_tol*abs(ref)) - abs(value - ref)`; a point violates when the margin is negative.
- [ ] **Step 4: Run** the test file; expect pass. Run the license-header test.
- [ ] **Step 5: Commit** `feat: add deterministic spec check measurements`.

### Task 4: Run loading, evaluation and result

**Files:**
- Create: `src/amsforge/spec_check/run.py`, `src/amsforge/spec_check/evaluate.py`, `tests/spec_check/conftest.py`, `tests/spec_check/test_run.py`, `tests/spec_check/test_evaluate.py`

**Interfaces:**
- Consumes: Tasks 1–3 (`Trace`, `parse_trace`, `parse_reference_csv`, `read_regular_file`, `Spec`, `Requirement`, measure functions).
- Produces:
  - `conftest.make_run(tmp_path, trace_text: str, *, manifest_updates: dict | None = None) -> Path` writing `manifest.json` (keys `schema_version="1.0"`, `status="completed"`, `source_sha256`, `testbench_sha256` equal to the hash of the written `testbench.cir`), `testbench.cir`, `trace.dat`; a fixture `ramp_trace` returning a ramp `time v(in) v(out)` text with `v(out) == 2*v(in)`.
  - `@dataclass(frozen=True) class RunInput: manifest: dict; manifest_sha256: str; trace: Trace; trace_sha256: str`; `run.load_run(run_dir: Path) -> RunInput`.
  - `evaluate.evaluate_spec(spec: Spec, run: RunInput, references: dict[str, tuple[tuple[float, ...], tuple[float, ...]]]) -> list[dict]` (one entry per requirement, input order) and `evaluate.build_result(*, spec_path: str, spec_sha256: str, run_dir: str, run: RunInput, requirements: list[dict]) -> dict` with `status` in `pass|fail|error`.
  - Requirement entry keys: `id, kind, status, measured, unit, limit, margin, details, diagnostics`; `diagnostics` is a list of `{"code","message"}`; `measured`/`margin` are `None` for `error`.
  - Result top-level keys: `schema_version` (`"1.0"`), `status`, `spec` (`path`, `sha256`), `run` (`path`, `manifest_sha256`, `trace_sha256`, `trace_binding`, `source_sha256`, `testbench_sha256`), `tool` (`amsforge_version` from `amsforge.__version__`, `python_version`), `requirements`.

- [ ] **Step 1: Write failing tests.** `load_run`: a good directory loads and reports the `testbench.cir` hash check; manifest missing, not JSON, `status != "completed"`, or `schema_version != "1.0"` → `CHK-RUN-INVALID`; a manifest containing `bridges_sha256` or lacking `testbench_sha256` → `CHK-RUN-UNSUPPORTED`; `testbench.cir` hash differing from the manifest → `CHK-RUN-INVALID`; missing `trace.dat` → `CHK-IO`; `trace_binding` equals `"unavailable: manifest does not hash trace.dat"` (and, if a future manifest has `trace_sha256`, mismatch → `CHK-RUN-INVALID`). `evaluate_spec` on the ramp fixture: `rise_time` max `1.0` passes with `margin == max - measured`; `max` below the measured value fails with negative margin; `gain` min/max around `20*log10(2)` passes; `final_value`, `min_value`, `max_value` pass/fail; `waveform_band` against an identical reference passes, against a reference offset by more than the band fails with `details` `{evaluated, violations, worst_time, worst_value, worst_reference}`; every measurement `CheckError` becomes an entry with `status == "error"` and the diagnostic code (never `pass`), evaluation continues with later requirements; unknown signal → entry error `CHK-SIGNAL-UNKNOWN`. `build_result`: overall `error` if any entry errored, else `fail` if any failed, else `pass`; two calls with identical inputs give identical `canonical_json` bytes; the result contains no timestamp, hostname or absolute path other than the supplied `run_dir`/`spec_path` strings.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/spec_check/test_run.py tests/spec_check/test_evaluate.py -q`; expect FAIL.
- [ ] **Step 3: Implement.** `load_run` reads files with `read_regular_file`, uses `strict_json` for the manifest. Scalar limit judging: pass iff `(min is None or v >= min) and (max is None or v <= max)`; `limit` is `{"min":..., "max":...}` with absent sides `None`; `margin = min(v - min, max - v)` over the present sides. `gain` requires `output` and `input` from one trace; `unit` is `"V/V"` or `"dB"`; crossing kinds put `start_time`, `end_time`, `points` in `details`; band `margin` is `min_margin`, `limit` is `{"abs":..,"rel":..}`. Reference arrays arrive pre-parsed in `references` keyed by `reference_path`.
- [ ] **Step 4: Run** the two test files plus the license-header test; expect pass.
- [ ] **Step 5: Commit** `feat: evaluate spec requirements against a simulate run`.

### Task 5: `amsforge check` command

**Files:**
- Create: `src/amsforge/spec_check/commands.py`, `tests/spec_check/test_commands.py`
- Modify: `src/amsforge/cli.py` (add subparser after `report_command`; dispatch before the `args.source is None` check)

**Interfaces:**
- Consumes: Tasks 1–4; `amsforge.verification.jsonio.canonical_json`; `amsforge.verification.publish.publish_report(destination: Path, rendered: str)`.
- Produces: `run_check(run_dir: Path, spec_path: Path, *, expect_spec_sha256: str | None, output: Path | None) -> int`; CLI `amsforge check --run RUN_DIR --spec FILE [--expect-spec-sha256 HEX] [--output FILE]`.

- [ ] **Step 1: Write failing tests through `main([...])` from `amsforge.cli`** using `make_run`: passing spec → exit 0 and stdout is canonical JSON with `status == "pass"`; a failing requirement → exit 1, result still printed; an errored requirement (unknown signal) → exit 2, result printed with the diagnostic; invalid spec, `--expect-spec-sha256` mismatch (`CHK-SPEC-HASH`), mixed run directory, unreadable run → exit 2, nothing on stdout, stderr starts `amsforge check: CHK-`; `--output` publishes atomically, refuses an existing destination (`CHK-OUTPUT`, exit 2) and a missing parent; `--output` result bytes equal the stdout bytes of the same run; a reference CSV with a wrong declared sha256 → `CHK-REF-HASH` exit 2; reference path symlink → exit 2; running twice yields byte-identical output; no CLI option can change a limit (assert the parser has exactly the four options). Assert the spec file and run directory are unchanged (hashes) after every run.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python3 -m pytest tests/spec_check/test_commands.py -q`; expect FAIL.
- [ ] **Step 3: Implement `run_check`** following the order: read spec bytes (regular file, no symlink) → pin check → parse → `load_run` → read and hash-check each distinct reference (relative to the spec's directory) → `evaluate_spec` → `build_result` → write via stdout or `publish_report` → return 0/1/2 from the overall status. Catch `CheckError` and `OSError` (mapped to `CHK-IO`) at the top, print `amsforge check: <str(exc)>` to stderr, return 2. Wire `check` in `cli.py` with the four options.
- [ ] **Step 4: Run** `PYTHONPATH=src:. python3 -m pytest tests/spec_check tests/verification/test_cli.py -q`; expect pass (existing CLI tests unchanged).
- [ ] **Step 5: Commit** `feat: add the amsforge check command`.

### Task 6: End-to-end test, documentation and decision record

**Files:**
- Create: `tests/integration/fixtures/gain_tran.cir`, `tests/spec_check/test_end_to_end.py`, `docs/SPEC_CHECK.md`, `tests/docs/test_spec_check_contract.py`
- Modify: `docs/DECISIONS.md` (append ADR-043), `README.md`, `docs/ROADMAP.md` (v1.0 status line)

**Interfaces:**
- Consumes: the whole feature; `tests/integration/fixtures/gain.vams` (`V(b) <+ 2*V(a)`).

- [ ] **Step 1: Write the end-to-end test.** Skip with `pytest.mark.skipif(shutil.which("openvaf") is None or shutil.which("ngspice") is None, reason=...)`. Copy `gain.cir`, replace `op` with `tran 10n 10u` and the source with `Vin in 0 PULSE(0 1 1u 1u 1u 4u 10u)`; keep `set wr_singlescale`, `set wr_vecnames`, `wrdata trace.dat v(in) v(out)`. The test runs `main(["simulate", gain.vams, "--testbench", deck, "--output-dir", run])`, writes a spec with: `rise_time` on `v(out)` window `0` to `1e-5`, `levels {"low":0,"high":2}`, expecting `0.8e-6` within `[0.79e-6, 0.81e-6]` via `min`/`max`; `gain` window `3e-6` to `4e-6` basis `mean` unit `dB` between `6.0` and `6.05`; and a `waveform_band` against a CSV the test writes from `2*v(in)` computed analytically (abs `1e-3`). Expect exit 0 and `status == "pass"`. A second spec with `max` of `0.5e-6` expects exit 1.
- [ ] **Step 2: Run** it: `PYTHONPATH=src:. python3 -m pytest tests/spec_check/test_end_to_end.py -q`; with the tools installed expect pass; if the tools are absent expect a skip and record that in the task report (the container qualification runs it).
- [ ] **Step 3: Write `docs/SPEC_CHECK.md`:** usage, spec file schema 1.0 with all kinds and fields, measurement definitions (crossing rule, interpolation, `min_edge_points`, gain bases, band formula), result schema, diagnostic codes with meanings, exit codes, limits (pure-analog only, `wrdata` precision and `tran` step density, trace not hash-bound by the manifest, no AC, no time-shift tolerance), and the deck requirements (`set wr_singlescale`, `set wr_vecnames`). Add ADR-043 "Deterministic spec check for pure-analog transient runs" to `docs/DECISIONS.md` (decision, evidence = the design doc, consequences: mixed-signal input path, loop-contract schema policy and agent skill remain separate parts). Add a README section after the M1.4 simulate section linking `docs/SPEC_CHECK.md`. In `docs/ROADMAP.md` v1.0 add a status sentence that the spec check for pure-analog runs is implemented and the loop contract, skill and compatibility policy are planned.
- [ ] **Step 4: Write `tests/docs/test_spec_check_contract.py`** asserting `amsforge check --run` and `docs/SPEC_CHECK.md` appear in `README.md`, the doc names every diagnostic code from Global Constraints, states exit codes 0/1/2, and ADR-043 exists.
- [ ] **Step 5: Run the broad regression:** `PYTHONPATH=src:. python3 -m pytest tests/docs tests/spec_check tests/verification/test_cli.py -q`; then `PYTHONPATH=src:. python3 -m pytest tests -q -x --ignore=tests/integration --ignore=tests/performance` and report the totals honestly (record any pre-existing failures separately by running them on `main` before the change).
- [ ] **Step 6: Commit** `docs: document amsforge check and record ADR-043`.
