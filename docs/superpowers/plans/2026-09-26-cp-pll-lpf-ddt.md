# CP-PLL LPF Derivative Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Execute the explicitly port-adapted upstream LPF through deterministic AMSForge compilation and pinned OpenVAF/ngspice, with independent numerical checks.

**Architecture:** Add a limited built-in header preparation stage and parser-level suffix conversion. Share derivative-expression eligibility checks between frontend and IR validation, emit pure-analog schema 1.9, and preserve `ddt` through the existing backend. Numerical integration remains entirely in OpenVAF/ngspice.

**Tech Stack:** Python 3.11+, Lark, pytest, standard-library Decimal, OpenVAF 23.5.0, pinned ngspice/OSDI, Docker and Podman; no new product dependencies.

**Spec:** `docs/superpowers/specs/2026-09-26-cp-pll-lpf-ddt-design.md` (approved).

## Global Constraints

- Upstream revision: `a6a1ea1c7dc2c300beb2b3e82d984122123a9c65`.
- Original LPF remains rejected; the executable copy changes only `input in;` to `inout in;`.
- Preserve every equation, sign, parameter, original source location, and input hash.
- Supported suffixes are exactly `K` and `p`; both produce real literals.
- Standard header profile recognizes exactly `disciplines.vams` and `constants.vams`; no filesystem include search or macro expansion.
- `ddt` is admitted only for unconditional current contributions and voltage-probe operands with constant scaling as specified.
- Schema 1.9 is pure analog only. Existing emitters and schemas 1.0 through 1.8 retain their contracts.
- Solver: reltol=1e-6, abstol=1e-12 A, vntol=1e-9 V, trapezoidal integration, maximum step 1 ns; no UIC.
- Voltage comparison: abs(error) <= 1e-6 V + 1e-4*abs(expected).
- Current comparison: abs(error) <= 1e-10 A + 1e-3*abs(expected).
- Both physical launchers must run for acceptance; do not accept launcher skips or silently widen tolerances.
- All new documents/comments/commits are English. Generated models, traces, and logs remain outside git.

## Review Focus

1. Comments, strings, CRLF, and non-ASCII comments around directives must not change source offsets or trigger false preprocessing.
2. File/text/captured-source paths must behave identically and retain hashes of original source rather than prepared text.
3. Parameter cycles, overflow, underflow, and zero denominators must yield diagnostics instead of uncaught exceptions or silently changed values.
4. Deserialized derivative IR and mixed projections must enforce the same restrictions as source compilation.
5. Trace column orientation and ramp corners must not hide the LPF's reversed current sign or make numerical checks compare the wrong observable.

## Execution Preconditions

- Read README, PRD, ARCHITECTURE, DECISIONS, the approved spec, and relevant tests before implementation.
- Preserve the existing uncommitted unary fix in `parser.py` and its three test files. Review and commit that already verified fix separately on the execution branch before new edits; do not include it in the plan/document commits or discard it when creating isolation.
- At execution time use the worktree skill and carry the known patch into the chosen execution checkout. Record the base revision and run the nine unary regression cases there. Do not repeat the earlier full baseline solely for setup; run the full suite after the new implementation.
- Before each task report the repository's Goal/Requirement/Files/Tests/Risks template. Complete red/green tests and a small coherent commit before the next dependent task.

## File and Interface Map

- `src/amsforge/frontend/prepare.py`: lexical, position-preserving built-in header preparation; no Lark AST or backend dependencies.
- `src/amsforge/frontend/numeric.py`: finite numeric-token conversion and source-located conversion errors.
- `src/amsforge/analog_derivatives.py`: backend-neutral derivative grammar and constant evaluation over normalized expression trees.
- Existing frontend parser/analyzer/support: integrate preparation, numeric conversion, and derivative classification/context diagnostics.
- Existing IR build/validate/codec: schema 1.9 selection, validation, and serialization without changing old schemas.
- Existing ngspice lower/render: one derivative expression kind; reuse name mapping and atomic CLI execution.
- `benchmarks/cp_pll/`: original/adapted source, license/provenance evidence, test decks, independent SPICE reference, and measurement functions.
- Focused frontend/IR/backend tests plus a new pinned container acceptance test; no new general simulation coordinator.

### Task 1: Position-Preserving Standard Header Profile

**Files:** Create `src/amsforge/frontend/prepare.py`, `tests/frontend/test_prepare.py`; modify `src/amsforge/frontend/parser.py`, `tests/frontend/test_parser.py`, `tests/frontend/test_cli.py`, `tests/backend/test_simulate.py`, `docs/VERILOG_AMS_SUBSET.md`.

**Interfaces:** Produce `HEADER_PROFILE_VERSION = "1"`, frozen `PreparedSource(text: str, diagnostics: tuple[Diagnostic, ...])`, and `prepare_source(text: str, path: str) -> PreparedSource`. Existing `parse_text(text: str, path: str) -> ParseResult` runs preparation once and returns its diagnostics when invalid. File entrypoints continue to call this text entrypoint.

Core preparation assertions:

```python
prepared = prepare_source(source, "headers.vams")
assert prepared.diagnostics == ()
assert len(prepared.text) == len(source)
assert [i for i, c in enumerate(prepared.text) if c == "\n"] == [
    i for i, c in enumerate(source) if c == "\n"
]
```

- [x] Add failing `test_builtin_headers_preserve_source_positions`: prepare a source containing both supported headers; assert equal buffer length and newline positions, a parseable module, and unchanged original contribution path/offset/line/column.
- [x] Add parameterized rejection tests for unknown/path/angle includes, module-local directives, `define`, `ifdef`, and macro references. Add repeated-header, trailing-comment, multiline-comment, escaped-string, CRLF, non-ASCII-comment, and a local file with a reserved header name cases. Assert the local file is never read and cannot override the built-in profile.
- [x] Add file/text equivalence and captured-source simulation tests: diagnostics/IR match, and the recorded SHA-256 equals the original header-bearing source bytes. Use the existing simulation dependency test helpers rather than installing tools on the host.
- [x] Run `PYTHONPATH=src:. python3 -m pytest tests/frontend/test_prepare.py tests/frontend/test_parser.py tests/frontend/test_cli.py tests/backend/test_simulate.py -q`; confirm the new cases fail for missing preparation.
- [x] Implement a small lexical state machine tracking comments, strings, directive boundaries, and module depth. Blank only recognized top-level directive ranges, preserving every character position and line break. Return source-located diagnostics for other active directives; retain the original source for hashing and spans. Document that constants macros and arbitrary file headers are not implemented.
- [x] Run the same focused command; expect all cases to pass. Run `git diff --check`, then commit only Task 1 files with `feat: recognize limited standard header profile`.

### Task 2: LPF Numeric Suffixes

**Files:** Create `src/amsforge/frontend/numeric.py`, `tests/frontend/test_numeric.py`; modify grammar/parser, `tests/frontend/test_parser.py`, `tests/runtime/test_integer_delay_cli.py`, `tests/ir/test_build.py`, and supported-subset documentation.

**Interfaces:** Produce `parse_numeric_literal(text: str, span: SourceSpan) -> int | float` and `NumericLiteralError(ValueError)` with `span` and message. The parser's NUMBER transformer uses it. Catch that exact conversion error through Lark's transformer-error wrapper and return a diagnostic; never swallow unrelated exceptions.

Core conversion assertions, with a test-created original token span:

```python
assert parse_numeric_literal("25.0K", span) == 25000.0
assert parse_numeric_literal("250.0p", span) == 2.5e-10
assert type(parse_numeric_literal("1K", span)) is float
```

- [x] Add failing tests asserting `25.0K == 25000.0`, `250.0p == 2.5e-10`, and real type for `1K`; verify unary `-25.0K` and original token spans. Preserve unsuffixed integer/exponent cases.
- [x] Add malformed exponent-plus-suffix, multiple/unsupported suffix, overflow, and nonzero-underflow cases. Assert diagnostics, not traceback. Use mantissas long enough to trigger the finite/range checks without depending on a host integer-conversion limit.
- [x] Add event tests rejecting a scaled real as an integer parameter or `#delay`. Assert no result directory is published and no timescale behavior is introduced.
- [x] Run `PYTHONPATH=src:. python3 -m pytest tests/frontend/test_numeric.py tests/frontend/test_parser.py tests/runtime/test_integer_delay_cli.py tests/ir/test_build.py -q`; confirm new suffix cases fail.
- [x] Implement the exact suffix grammar with unsigned mantissas and Decimal scaling, followed by finite binary64 conversion. Keep existing ordinary-literal behavior intact. Detect nonzero-to-zero conversion and return the original span. Keep sign handling in unary parsing.
- [x] Run the focused command and commit passing changes with `feat: parse LPF engineering numeric suffixes`.

### Task 3: Derivative Semantics, Schema 1.9, and Backend Output

**Files:** Create `src/amsforge/analog_derivatives.py`, `tests/ir/test_derivative_ir.py`; modify frontend analyzer/support, IR build/validate/codec, ngspice lower/render, frontend support/symbol tests, IR codec/mixed tests, backend Verilog-A/CLI tests, and AMS_IR_SPEC/VERILOG_AMS_SUBSET/DECISIONS.

**Interfaces:** Define frozen `DerivativeExpr(kind: str, operands: tuple[DerivativeExpr, ...], span: SourceSpan, symbol: str | None = None, operator: str | None = None, literal_value: int | float | None = None)` and `DerivativeError(ValueError)` carrying `span`. Produce `contains_derivative(value: DerivativeExpr) -> bool` and `validate_derivative_value(value: DerivativeExpr, parameters: Mapping[str, DerivativeExpr]) -> None`. Frontend and IR use small adapters to this same normalized tree; neither imports backend types. Existing `build_analog_ir`, `validate_ir`, codec, `lower_ngspice`, and `render_veriloga` retain signatures.

Core source-to-backend assertion:

```python
source = "module c(p,n); inout p,n; electrical p,n; parameter real c=1e-12; analog I(p,n)<+c*ddt(V(p,n)); endmodule"
ir = build_analog_ir(analyze_text(source, "capacitor.vams"))
assert ir.schema_version == "1.9"
assert "ddt(V(af_d0, af_d1))" in render_veriloga(lower_ngspice(ir))
```

- [x] Write failing tests for `I(out)<+c*ddt(V(out))` and `I(p,n)<+ddt(V(p,n))/k`, plus unary signs, either multiplication order, and sums with derivative-free terms. Assert real type, schema 1.9, exact nested spans, reference resolution, and rendered derivative/name/sign preservation.
- [x] Add context/grammar rejection tests: input target, voltage contribution, analog `if`, conditional expression, condition, event statement/process, parameter initializer, nested derivative, `ddt(I(...))`, wrong arity/type, dynamic coefficient, derivative denominator, product of derivatives, and derivative inside another call. Verify unsupported derivative contexts are diagnosed by analysis as well as compilation.
- [x] Add constant tests for dependent/forward parameters, undefined references, parameter cycles, arithmetic overflow/non-finite results, and zero denominator. Require source-located errors. Do not change existing parameter semantics for derivative-free modules.
- [x] Add codec round-trip tests for 1.9, strict null payloads/types/arity/contexts, missing port directions, and refusal of event processes/bridges. Mutate derivative fixtures to old versions and require rejection. Preserve all existing versioned round-trip tests and canonical outputs.
- [x] Add mixed-source and schema 1.8 IR tests proving no projection bypass admits a derivative. Retain legacy event and pure-analog emitted versions for sources without `ddt`.
- [x] Run `PYTHONPATH=src:. python3 -m pytest tests/frontend tests/ir tests/backend/test_veriloga.py tests/backend/test_cli.py tests/integration/test_mixed_cli.py -q`; verify the new cases fail before implementation.
- [x] Implement the normalized derivative grammar and memoized parameter constant evaluation with cycle/range checks. Add source context traversal and IR context traversal around the shared validator. Map `call:ddt` to `ddt`, choose 1.9 only for eligible pure-analog derivatives, and add direction-preserving 1.9 codec/validation branches. Older and mixed schemas explicitly refuse `ddt`.
- [x] Extend the backend expression kind and renderer to emit `ddt` over renamed voltage probes. Keep input-target rejection and atomic publication unchanged. Update the derivative contract documents in the same task; do not mark this as physical acceptance yet.
- [x] Run the focused command and commit passing changes with `feat: preserve restricted analog derivatives in IR and backend`.

### Task 4: Independent Capacitor and Adapted LPF Measurements

**Files:** Create `benchmarks/cp_pll/README.md`, `provenance.json`, `upstream/lpf.vams`, `lpf_inout.vams`, `capacitor.vams`, `measure.py`, `capacitor-ramp.cir`, `capacitor-rc.cir`, `capacitor-dc.cir`, `capacitor-differential.cir`, `lpf.cir`, `lpf-reference.cir`, and `tests/backend/test_derivative_measurements.py`.

**Interfaces:** `measure.py` is an importable benchmark helper, not compiler semantics. Produce `lpf_expected(t_seconds: float) -> tuple[float, float]` for output voltage and outgoing input current under the spec's stimulus; `within_tolerance(actual: float, expected: float, *, atol: float, rtol: float) -> bool`; and `read_trace(path: Path, columns: tuple[str, ...]) -> tuple[dict[str, float], ...]`. No compiler/rendering code is called to generate independent expectations. The capacitor analytic assertions use elementary ramp/exponential formulas directly in measurement tests.

Core independent-check assertions:

```python
assert lpf_expected(0.0) == (0.0, 0.0)
assert lpf_expected(1.5e-6)[1] < -5e-6
assert not within_tolerance(float("nan"), 1.0, atol=1e-6, rtol=1e-4)
assert not within_tolerance(0.99, 1.0, atol=1e-6, rtol=1e-4)
```

- [x] Obtain the fixed upstream source, verify its SHA-256, and record the exact adaptation as provenance. Retain license evidence from the upstream revision; do not manufacture a license notice. Assert the adapted fixture differs only in the specified declaration and both hashes match the manifest.
- [x] Add failing measurement tests for times before/during/after the ramp using the spec's equations and hand-calculated values. Include sign-sensitive current checks, non-finite data, missing/misordered columns, and corrupted/truncated traces. Define finite corner exclusion windows of two maximum steps (2 ns) around 1 us and 2 us; voltage checks still apply at corners.
- [x] Implement the measurement functions with `math.exp`/`math.expm1`, finite-data checks, and explicit column names. Parse actual sample times rather than assuming a uniform time grid. Tests must reject a negated expected current, an offset trace, and a deliberately inaccurate voltage trajectory.
- [x] Author the decks with the specified solver options/max step and no UIC. Use `R=1 kohm,C=1 nF` for the basic RC case. Use a 0-to-1 V ramp from 1 to 2 us and 50 us horizon for LPF; preserve all LPF parameters. Independently write the positive-R/C reference and document the branch-current orientation and opposite input-terminal current relationship.
- [x] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_derivative_measurements.py -q`; require passing helpers/provenance checks. Run source compile tests proving the original rejects its input contribution and the adapted source produces validated schema 1.9. This commit must not claim physical simulator results.
- [x] Commit only source inputs/helpers/decks/tests with `test: add independent capacitor and adapted LPF benchmark`. Force-add only the named source `.cir` inputs if ignored; never add result directories.

### Task 5: Pinned Physical Acceptance and Final Regression

**Files:** Create `tests/integration/test_container_derivatives.py`, `docs/acceptance/cp-pll-lpf-ddt.md`; update README, PRD, ARCHITECTURE, ROADMAP, and benchmark README with actual results/limits.

**Interfaces:** Reuse `docker/prepare-context.sh` and established launcher identity/mount/user conventions. Add pytest parameterization for `docker` and `podman`, with required-run switch `AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1`; missing required CLI/Engine is a failure. Invoke production `amsforge simulate` for adapted sources and standalone `ngspice` only for the independent reference deck. Use Task 4 helpers for numerical comparisons.

Core sign-sensitive physical assertion, after mapping both recorded currents
to outgoing input-terminal direction:

```python
assert within_tolerance(dut_vout, reference_vout, atol=1e-6, rtol=1e-4)
assert within_tolerance(dut_iin, -reference_iin, atol=1e-10, rtol=1e-3)
```

- [x] Add failing acceptance tests covering capacitor DC/ramp/RC/differential behavior and LPF/reference comparison. Write explicit trace vectors and map source branch currents to outgoing terminal currents. DC derivative current is compared against zero using the current absolute budget; capacitor ramp interior uses `C*dV/dt`; RC uses its documented analytic response.
- [x] Include original-LPF CLI rejection with no publication, all measured quantities finite, two LPF runs per launcher, and byte-identical IR/model.va/model.cir across repeats and launchers. Check numeric traces with the approved policies, excluding only current corner windows. Capture versions, image tag/digest, image ID, revision, profile version, hashes, solver settings, and thresholds.
- [x] Run the focused host frontend/IR/backend suites and `git diff --check`; commit the implementation and tests before creating clean acceptance images. Retain clear tested-revision identity; acceptance records may be a later documentation-only commit.
- [x] Run `AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_derivatives.py -q` from the clean execution checkout. Require both launcher cases to pass, with no launcher skip. Investigate mismatches without changing the model signs or weakening tolerances.
- [x] Run `PYTHONPATH=src:. python3 -m pytest -q` from the clean tested checkout. Record every failure/skip and resolve implementation failures before declaring completion. The optional host-library skip is distinct from mandatory physical acceptance.
- [x] Obtain a whole-change code review; fix blocking findings with focused failing tests, and repeat only the checks affected by subsequent changes. Record review boundaries and any nonblocking limitations.
- [x] Write the acceptance evidence and update public support/status documentation. State that original input-target rejection, full PLL hierarchy/events/noise, mixed derivatives, and final M4 CDR acceptance remain outside the result. Include hashes/tool identities and the actual tested implementation revision, then commit documentation with `docs: record adapted LPF derivative acceptance`.

## Plan Self-Review and Handoff

Coverage: source/profile positions and captured-source hashing are in Task 1;
literal conversion/type/range behavior in Task 2; shared derivative grammar,
context restrictions, parameter evaluation, old/mixed schema rejection, and
backend output in Task 3; provenance/sign-sensitive independent measurements
in Task 4; both launchers, atomic failures, repeated artifacts, full regression,
review, and public documentation in Task 5. Each Review Focus item has explicit
tests in its owning task. No spec requirements are intentionally deferred
inside this LPF slice.

Recommended execution method: Native, because the five tasks depend closely
on one parser/semantic/IR/backend pipeline and the final physical acceptance
must exercise the complete integration. A whole-change independent review
remains required. The human must review this plan and select the execution
method before implementation begins.
