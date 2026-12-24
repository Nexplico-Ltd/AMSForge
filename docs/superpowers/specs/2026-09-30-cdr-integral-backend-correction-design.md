# CDR Analog Integral Backend Correction Proposal

Status: Accepted and implemented on 2026-09-30; generated-model and repeated
full-source physical gates passed. See [the execution record](../../acceptance/cdr-source-execution.md).
Implementation plan: `../plans/2026-09-30-cdr-integral-backend-correction.md`.

## Intent and scope

Unblock the accepted frozen CDR source execution checkpoint without changing
its sources, reference, stimulus, acquisition policy, or numerical budgets.
Preserve the analog frequency integral in backend-neutral schema 1.11. The
ngspice backend owns the correction for the failed pinned native integral
path. Success still requires the original full 4096 UI physical execution,
strict observations, provenance, and atomic failure behavior. This proposal
does not accept the current implementation or claim correlation/MVP success.

This proposal changes only the native-operation selection in the accepted
2026-09-29 execution design. The complementary-edge ownership decision,
bridge topology proofs, DES ordering, solver stops, and source mapping remain
in force. It adds no frontend support for general `idt`, `floor`, reset,
offset, variable modulus, tolerance arguments, or nested integral calls.

## Evidence and alternatives

Direct native probes show that the pinned toolchain loses the 0.6 initial
phase at the first transient point for both `idt` and `idtmod`. Native
`idtmod` then diverges at wrap. See the reproducible evidence in
[the capability failure record](../../acceptance/cdr-source-execution.md).

Three approaches were considered:

1. **Recommended: zero-origin native integration and algebraic modulo.**
   Keep the native analog solver's integration and move constant initial
   phase and wrapping outside the faulty native circular integrator. Minimal
   probes already agree with analytic phase and edge times through the full
   scenario horizon and after a pause. No compiler binary change is required.
2. **Pin a corrected OpenVAF build.** This could preserve native emission,
   but no exact upstream fix and qualified compatible binary have been
   established. It adds compiler build, licensing, provenance, and broader
   regression work before resolving this gate.
3. **Generate a derivative-based phase-state circuit.** This can avoid native
   integral operators but introduces explicit state nodes and initialization
   circuitry. It requires additional solver equivalence and initialization
   proofs; the simpler integral-based candidate has stronger current evidence.

An event-timed VCO changes the benchmark model and is outside this decision.

## Mathematical contract

For an admitted operation `idtmod(f, c, m)` with constant finite `c` and
positive finite constant `m`, generate one analog integral state:

```text
u(t) = c + integral(f(t), start_time, t)
k(t) = u(t) - m * floor(u(t) / m)
```

Thus `0 <= k < m` in exact arithmetic and `u = n*m + k` for integer `n`,
including negative frequency and initial phase. This is the circular-integral
relation specified by
[Accellera Verilog-AMS 2.3.1, Section 4.5.5](https://www.accellera.org/images/downloads/standards/v-ams/VAMS-LRM-2-3-1.pdf).
The integral remains continuous across wraps; only the returned phase wraps.
At DC and transient initialization, the native zero-origin integral is zero,
so the output is the modulo of `c`. A simulator pause must retain the same
integral state rather than initialize a new one.

This is a numerical analog implementation, not an assertion of exact
floating-point arithmetic. Subtracting large cycle counts can lose phase
precision. Qualification covers the 4.096 us scenario and the parameterized
physical gates below; unrestricted long-duration accuracy is not claimed.
No change to solver tolerances or frozen numerical budgets is permitted.

## Backend generation and provenance

Keep `IRExpr(kind="idtmod")`, its operands, source span, and instance origin.
During ngspice lowering, allocate collision-free private real helper names in
stable source order. Hoist exactly one native `idt(f, 0.0)` for each source
operation; never duplicate it when formatting the modulo expression. Emit
helper assignments immediately before the original analog assignment:

```verilog
__af_integral_0 = 0.6 + idt(f0 + kvco*V(control), 0.0);
phase = __af_integral_0 - 1.0*floor(__af_integral_0/1.0);
```

The names above are illustrative; allocation must check all existing names.
Backend records represent the generated helper and modulo expression; the
renderer must not re-read or rewrite source text. Helpers execute on every
analog evaluation. A dynamically conditional integral assignment must fail
with its source location rather than create intermittent solver state.
Constant conditionals may be reduced only by existing deterministic lowering.

Record the selected strategy as `zero-origin-integral-modulo-v1` in generated
backend provenance and the simulation manifest, together with existing tool
and source identities. Use one deterministic strategy for the admitted form,
not an automatic retry after native failure. Preserve source origins for the
original assignment and map generated helpers back to that operation. Old
schemas and analog models without this operation retain their output.

## Required verification and acceptance

Implementation must first add failing backend tests for deterministic helper
allocation, name collisions, exactly one integral per operation, source/origin
retention, dynamic conditional rejection, and explicit strategy provenance.
Existing invalid-arity, initial/modulus, nesting, event-domain, schema, and
restricted derivative tests must continue to pass.

Keep the original native capability failure as a separate characterization
of the pinned toolchain; do not replace its expression or mark it as passing.
Add a physical gate for the actual generated correction, with analytic
expectations independent of the renderer:

- Constant 995 MHz and phase 0.6: initial low clock, exactly four transitions
  over 2 ns, each within the existing 4 ps diagnostic bound at a 2 ps step.
- Continuous and paused runs: compare analytic phase and crossings, not row
  positions. Pause before/after the first wrap and at successive crossings;
  include repeated stops through the shared-library adapter, both polarities,
  and the configured 1 ps CDR step.
- Constant, linearly varying, zero, and negative frequency; nonunit modulus;
  initial phase inside and outside the principal interval. Reject nonfinite
  native observations without success publication.
- Full 4.096 us constant-frequency probe: exactly 8151 transitions and the
  analytic endpoint. Preserve the solver-step crossing budget.
- Full frozen six-source closed loop: exact requested horizon, 4097 Vctrl
  samples, required source-mapped transitions, frozen-input hash verification,
  and complete reproducible tool/runtime/artifact provenance.

The standalone candidate probes are diagnostic evidence only. Shared pause
handling, dynamic closed-loop control, discontinuous D2A feedback, strict
observation publication, resource limits, and repeated deterministic runs
still require physical verification. If a gate fails, stop and diagnose it;
no fallback, source substitution, or budget widening is authorized.

Run focused tests and the broader applicable regression after implementation.
Update the backend behavior specification, execution design, acceptance
record, and handoff with measured results. Physical acceptance is granted
only after the generated correction and full source gates pass; the raw
native characterization is expected to remain a documented failure.

## Review and execution boundary

Approval accepts this backend correction design and permits preparation of
its implementation plan. It does not make the physical CDR run accepted.
The accepted execution design explicitly requires a reviewed backend design
after native capability failure. The user accepted this design on 2026-09-30.
The user approved the concrete implementation plan, and its four tasks are
complete. The measured execution record documents physical qualification;
all existing evidence of the failed native path is retained. Correlation and
final MVP acceptance remain separate requirements.
