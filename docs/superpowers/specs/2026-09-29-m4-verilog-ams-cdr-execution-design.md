# M4 Verilog-AMS CDR Execution Design

## Purpose and acceptance boundary

The next M4 checkpoint runs the frozen behavioral CDR source project for the
entire deterministic 1 Gb/s, 4096-bit scenario and captures the signals needed
for later correlation. It connects the independently validated baseline in
`benchmarks/cdr/` to AMSForge's source-project compiler and physical mixed-signal
runtime. The intended user is an engineer who needs a reproducible, inspectable
source-to-trace CDR run before declaring correlation or MVP acceptance.

Success means that the committed `cdr_top` project compiles and physically runs
through 4.096 us, then atomically publishes a complete machine-readable record
of input data, sliced data, recovered data, recovered clock, UP/DN, and Vctrl,
plus source, bridge, deck, tool, and runtime provenance. The run must use the
source's analog `idtmod` VCO, not the adapted sampled-event VCO used for the
CP-PLL checkpoint. The existing source, policy, stimulus, golden data, and
reference code remain immutable inputs. The public `verify` and `report`
commands, six-family comparison pass/fail, and final v0.4/MVP acceptance are
subsequent M4 work. A completed run alone makes no lock or correctness claim.

This scope implements FR-16's source benchmark execution prerequisite and the
capture portion of the v0.4 exit criteria in PRD Section 5.4. It preserves the
ADR-012 separation between M3 execution and M4 CDR acceptance, and the
ADR-015 rule that an adapted event VCO is a different model.

## Selected approach and alternatives

The compiler recognizes only the `idtmod` form required by the frozen VCO:
an analog real assignment from `idtmod(frequency_expression, initial_phase,
modulus)`, with a supported analog frequency expression and finite constant
initial phase and strictly positive finite constant modulus. The initial CDR
instance uses `idtmod(f0+kvco*V(control),0.6,1.0)`. The typed, source-located
operation is retained in project AMS-IR. The originally selected native emission failed physical qualification.
ADR-020 and the accepted
[backend correction design](2026-09-30-cdr-integral-backend-correction-design.md)
supersede that selection with a zero-origin native integral and algebraic
modulo, while preserving the operation in IR.
Compiler and backend failures stop the run; there is no automatic VCO rewrite.

This extends the existing source-project, explicit-bridge, OSDI, and shared
ngspice execution path. A backend-specific phase-state circuit was considered
but would require a separate equivalence argument and additional numerical
state handling. Replacing the analog VCO with an event-timed VCO would change
the benchmark and is outside scope. Pinned OpenVAF/ngspice capability for the
exact native expression is an early implementation gate. If that toolchain
cannot compile or run it faithfully, implementation stops at a documented
capability failure and a new reviewed backend design is needed; no fallback is
silently selected.

## Compilation and IR contract

`benchmarks/cdr/project.json` remains the explicit six-source hierarchy.
Elaboration preserves both source spans and instance origins for the PRBS,
Alexander detector, charge pump, RC filter, and VCO. The project compiler
supports only the additional event expressions, analog real assignment,
conditional voltage output, and `idtmod` expression forms actually required
by these sources. Construct-level checks reject other forms without broadening
legacy single-source eligibility. Project IR schema 1.11 carries the new
source-located analog integral operation; schemas 1.0 through 1.10 retain
their existing meaning. The analog
integral remains a semantic operation in backend-neutral IR rather than being
approximated in frontend code.

Compilation validates finite frequency parameters. The physical run rejects
nonfinite VCO observations; the reference scenario is expected to keep
instantaneous frequency positive, but positivity is an observed scenario
property rather than a static language restriction. Invalid `idtmod` arity, nonfinite
or nonconstant initialization/modulus, unsupported nesting, and use outside
the analog project subset fail at the source span. Backend-specific capability
and rendering checks remain in the ngspice lowering and runner.

## Explicit bridges and analog backend

An executable bridge configuration instantiates exactly the five links in
`bridge_intent.json`: stimulus-bit D2A to data voltage, data-voltage A2D to
sliced bit, UP D2A, DN D2A, and clock-voltage A2D to recovered clock. The
configuration records the 0/1 to 0/1.8 V maps, 0.9 V A2D thresholds, both
clock/data crossing directions, 1 fs DES tick, zero event-time grouping
tolerance, and bounded analog step and runtime. The testbench binds the
elaborated analog ports and required external sources explicitly.

The data D2A source and slicer A2D observe one physical node. A narrow
backend capability may admit direct ideal-voltage-source feedthrough only when
the validated deck proves that one configured external source uniquely fixes
that node relative to ground. On a same-time D2A update, the adapter uses the
source's committed voltage for that A2D channel before DES continues; it may
not reuse the stale ngspice sample. Parallel voltage drivers, non-ground
references, unrecognized dependent sources, or otherwise ambiguous topology
remain rejected. The VCO output observation likewise requires an explicit
backend proof that the generated analog model drives the configured node and
that its sampled values are available at accepted solver callbacks. The
general capacitor-state-only rule remains for ordinary observed nodes.

The existing coordinator owns time, DES delta ordering, A2D commits, D2A
updates, and same-time iteration bounds. At a shared data/clock time, the
stimulus update and slicer notification must precede the recovered-clock
notification and detector sample, matching the independent scenario's
declared ordering. An unresolved simultaneous arrival is an error, not a
reordered trace. Clock threshold notification must stop analog advance at the
first accepted crossing; the recorded error is bounded by the configured
maximum solver step, which is separate from the zero event-time tolerance.

## Outputs, failure behavior, and verification

The run publishes existing project artifacts and a CDR observation view with
exact rational times, named binary transitions, and a complete 1 ns Vctrl
grid including both endpoints. The view is deterministically derived from
physical synchronization, assignment, and analog observation records, with
explicit origin-to-signal mapping; missing, duplicate, out-of-order, or
nonfinite samples fail publication. It does not synthesize missing clock
edges, interpolate lost data events, or compare against golden metrics.
Source and instance maps, frozen-input hashes, bridge/deck hashes, IR schema,
OpenVAF/ngspice identities, shared-library digest, container identity when
available, and solver limits are recorded in the manifest. Success output is
published atomically to a new directory; failure leaves no success directory.

Focused tests cover every newly supported source form, `idtmod` validation and
IR round-trip, generated native expression, exact and ambiguous feedthrough
topologies, initial values, both crossing polarities, and same-time data-before-
clock ordering. Cross-domain tests check edge-to-PD-to-pump feedback and
bounded zero-time failure. Physical checks first run each analog block, then
the complete frozen scenario in a pinned headless profile. The full run must
reach the exact horizon, produce all required transitions and 4097 Vctrl
grid samples, retain the immutable baseline hashes, and record provenance.
Focused and broader regression suites remain required by `AGENTS.md` during
implementation. The later correlation stage consumes these outputs and the
frozen `measure.py`/policy without changing the golden data to match the DUT.

## Risks and limits

The current adapter rejects direct observed-voltage feedthrough, and the
current compiler does not execute the frozen `idtmod` VCO. Both changes need
explicit source, IR, backend, and synchronization checks. Native OpenVAF
support, VCO discontinuity handling, and crossing density are empirical
toolchain gates, not assumed features. The 4096-bit run may require streamed
observations and bounded memory as in the CP-PLL checkpoint. Initial jitter,
non-unity channels, arbitrary `idtmod` expressions, general direct-feedthrough
circuits, and any M4 metric pass claim remain outside this checkpoint.
