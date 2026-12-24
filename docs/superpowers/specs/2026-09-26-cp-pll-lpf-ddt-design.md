# CP-PLL LPF Input and Time-Derivative Support

**Status:** Proposed for written-spec review
**Milestone:** Incremental compatibility work toward M4; not M4 acceptance

## Intent and Accepted Scope

The user wants to test `aporiachip/cp-pll-verilogams` before building the
final CDR benchmark. The compatibility spike fixed the external revision at
`a6a1ea1c7dc2c300beb2b3e82d984122123a9c65`. It found input syntax barriers,
unsupported analog operators, and a unary-identifier parser crash. The crash
has been repaired separately; this design extends the supported subset.

The first useful execution target is `src/lpf.vams`, rather than the entire
PLL. Support its numeric suffixes and standard header directives, represent
an explicitly limited `ddt` operator in backend-neutral AMS-IR, and execute
the filter through pinned OpenVAF/ngspice. OpenVAF 23.5.0 compiled a minimal
`I(p,n) <+ c*ddt(V(p,n))` probe during design exploration.

The user explicitly selected preservation of the existing input-port rule.
The original LPF declares `input in` but contributes to `I(in)`. It must
continue to fail clearly. The executable fixture changes only `input in;`
to `inout in;`. Preserve every parameter and equation, including signs and
unused parameters. Do not describe this fixture as unchanged-source support.

Full PLL hierarchy, PFD/divider execution, computed delays, noise, VCO
operators, conditional compilation, and `ddx` are outside this change.
Final M4 CDR, independent reference data, and correlation remain required.

## Requirements and Architecture

Follow PRD sections 4.1 through 4.5: deterministic semantics, explicit
rejection, source traceability, backend independence, and provenance.
Preserve the M1.3 prohibition on input-port contribution targets. Do not
relax it simply because another language revision or simulator accepts the
external model. The port adaptation is explicit benchmark input preparation.

The pipeline remains source preparation, parsing, semantic validation,
AMS-IR construction/validation, backend lowering, rendering, and execution.
Source preparation recognizes a narrowly documented built-in header profile;
it is not a general Verilog preprocessor. Numeric conversion belongs to the
parser. Operator eligibility belongs to semantic analysis and IR validation.
OpenVAF/ngspice own derivative realization, numerical integration, and solver
history. AMSForge must not implement a finite-difference approximation.

## Limited Source Input Contract

### Standard Header Directives

Recognize standalone top-level directives with quoted exact names
`disciplines.vams` and `constants.vams`. Leading whitespace and trailing
whitespace or comments are permitted. Other include names, paths, angle
brackets, directives inside a module, and other active preprocessor directives
are rejected at their original locations. Repeated supported includes are
idempotent. Directive-looking text inside comments and strings is not a
directive.

These names select an AMSForge built-in subset profile, not an arbitrary
file search. The discipline profile supplies the already supported
`electrical`/`V`/`I` interpretation. The constants header is accepted for
this fixture, which uses no constant macros; macro references remain
unsupported and must fail explicitly. The profile does not import arbitrary
discipline/nature definitions, redefine symbols, or expand any macros.
User files cannot override these reserved profile names. Document this
limited interpretation beside the CLI examples; do not claim general header
or preprocessing compatibility.

Preparation replaces recognized directive characters with spaces, retaining
line breaks and the original character count. Parse diagnostics and all AST,
IR, and backend spans continue to refer to the original source path, offsets,
lines, and columns. Apply preparation consistently to file and text entry
points, including captured-source simulation paths. Hash the original input,
not the prepared parser buffer. Preparation failures publish no artifacts.

### Numeric Suffixes

Add `K` and `p`, sufficient for the LPF: `25.0K` means `25000.0` and
`250.0p` means `2.5e-10`. Both produce real literals and preserve the span
of the entire original token. Support an unsigned decimal mantissa with or
without a fractional part; signs remain unary operators. Exponent notation
followed by a suffix, multiple suffixes, and other suffixes are not added by
this change. Existing unsuffixed decimal/exponent behavior remains intact.
Use deterministic binary64 conversion and reject overflow/non-finite values
and nonzero values that underflow to zero with source-located diagnostics.

Scaled real literals do not become integer delays or integer parameter values.
Existing event delay/type eligibility rules must still reject such uses.
No source rewrite to exponent notation is performed in the production parser.

## Supported Time-Derivative Semantics

`ddt` is a one-operand analog operator with a real result. For this slice its
operand must be `V(node)` or `V(a,b)` over declared electrical nodes.
Recognize it in unconditional current-contribution values only. Calls inside
conditions, conditional expressions, analog `if` branches, parameter
initializers, event processes, voltage contributions, or other calls are
rejected. Nested derivatives, current derivatives, named branches, and general
numeric operands are not admitted.

A derivative-bearing value is a sum/difference of ordinary supported,
derivative-free numeric expressions and derivative terms. A derivative term
is a permitted `ddt` call optionally scaled by unary signs, multiplication by
finite constant expressions over numeric parameters/literals, or division by
a finite nonzero constant expression. Multiplication may place the constant
on either side. Reject products of derivatives, derivative denominators,
dynamic coefficients, and nonlinear functions of derivatives. This admits
the LPF expressions without promising arbitrary analog-operator semantics.

Validate parameter constants deterministically before publishing executable
artifacts. Both frontend construction and independently loaded IR enforce
the same restricted derivative grammar and contexts. Unsupported cases fail
at the relevant call or enclosing invalid derivative operation span; do not
drop terms, change signs, or serialize opaque source text.

## AMS-IR and Compatibility

Introduce schema `1.9` for pure-analog modules that contain eligible `ddt`.
It extends the schema 1.1 root/declaration/statement structure with expression
kind `ddt`, exactly one `probe_v` operand, real type, source span, and the
existing null unused payload fields. It has no event processes or bridges.
Direction-preserving declarations remain mandatory.

Pure-analog sources without `ddt` still emit 1.1. Other existing source
classes retain their current versions. Readers and canonical writers keep
schemas 1.0 through 1.8 compatible. A `ddt` node in any older schema fails
validation. Mixed-domain schema 1.8 does not gain `ddt` by projection or by
this schema extension; mixed derivative source must be rejected clearly.

Lower schema 1.9 through the existing immutable backend representation with
a dedicated derivative expression kind and original span. Render `ddt(V(...))`
using the established name map. Preserve current target directions and
contribution signs. Tool errors remain backend execution diagnostics, and
failed execution retains the existing atomic-publication contract.

## Benchmark Inputs and Provenance

Version the upstream LPF source and a separately named port-adapted fixture.
Record repository URL, fixed upstream revision, source paths, SHA-256 hashes,
the one-line adaptation, and the available upstream license evidence. The
upstream README states MIT; do not invent an author attribution or an absent
license file. Retain original source comments in the vendored inputs as
required by provenance. All new project documentation and comments are English.

Version a complete ngspice deck and an independent measurement helper.
Record the limited header-profile version in benchmark evidence along with
solver settings, tool identities, image tag/digest, launcher, tested project
revision, input hashes, and tolerances. Existing run manifests continue to
hash the actual simulation input; benchmark provenance also identifies the
upstream original and adaptation. Store generated results outside git.

## Physical Validation and Numerical Policy

### Basic Capacitor

Use an unconditional `I(p,n) <+ C*ddt(V(p,n))` model with inout terminals.
Check current under a finite linear voltage ramp against `C*dV/dt`, excluding
ramp corners. Check a resistor-capacitor step response with `R=1 kohm` and
`C=1 nF`, giving `tau=1 us`, against the analytic exponential response.
Include differential-probe coverage with a nonzero reference potential.
Check DC derivative behavior against zero current.

### Port-Adapted LPF

Use the committed values `R1=25 kohm`, `C1=250 pF`, `C2=5 pF`, giving
`tau=6.25 us`. Start from the zero-input operating point, delay stimulus by
1 us, then ramp the ideal input voltage from 0 to 1 V over 1 us and hold
through a total 50 us horizon. No UIC or implicit initial-state override.

Let `s` denote time since the ramp begins and `a=1 V/us`. During the ramp,
the independent expected output is
`Vout = a*(s - tau*(1 - exp(-s/tau)))`.
After the ramp ends, it is
`Vout = 1 V + (Vout_at_ramp_end - 1 V)*exp(-(s - 1 us)/tau)`.
The expected outgoing current of the adapted LPF input terminal is
`Iin = (Vout - Vin)/R1 - C2*dVin/dt`.
Check ramp-interior and held-input samples and exclude ramp corner samples
from derivative-current comparisons.

The upstream equations are the negatives of the usual passive RC nodal
contributions. Under an ideal prescribed input their output voltage follows
the same RC equation, but input current has the opposite sign. Compare with
an independently authored positive-R/C SPICE reference using equal voltage
stimulus, checking equal output voltage and opposite input-terminal current
after documenting voltage-source branch orientation. Do not silently correct
the upstream signs or infer that this validates the complete PLL loop.

Set `reltol=1e-6`, `abstol=1e-12 A`, `vntol=1e-9 V`, trapezoidal integration,
and maximum step 1 ns. Compare voltage with
`abs(error) <= 1e-6 V + 1e-4*abs(expected)` and current with
`abs(error) <= 1e-10 A + 1e-3*abs(expected)`. The maximum step is at most
one thousandth of the shortest 1 us stimulus/time constant. Comparison
budgets exceed solver tolerances to accommodate integration/sampling error,
not changes in model semantics. Evaluate expectations at actual trace times;
do not interpolate across ramp corners. A failed check requires investigation,
not a tolerance increase without a documented rationale and reviewed change.

Run physical fixtures through both pinned Docker and Podman environments.
Require the physical tests to run for acceptance rather than accepting
launcher skips. Each launcher runs the LPF twice; deterministic IR/backend
artifacts match byte-for-byte, while numeric traces satisfy the stated
measurement policy. Do not require binary OSDI/log byte identity.

## Test and Documentation Plan

- Parser tests: suffix values/types/spans, comment/string-aware header
  handling, repeated headers, malformed/unknown directives, and macro refusal.
- Semantic and IR tests: derivative context/arity/probes, constant scaling,
  nested/nonlinear/dynamic rejection, parameter restrictions, differential
  voltage references, and source locations.
- Codec tests: schema 1.9 round trips, malformed payload rejection, rejection
  in old/mixed schemas, and unchanged legacy canonical artifacts.
- Backend/CLI tests: name mapping, preserved derivative/signs, original
  input-port rejection, adapted eligibility, and atomic failure/publication.
- Physical tests: DC capacitor, ramp current, RC response, adapted LPF,
  independent SPICE comparison, repeated runs, and both launchers.
- Regression: focused suites followed by the full suite from a clean
  checkout containing the tested implementation.

Update README, PRD, supported subset, AMS-IR specification, and relevant
architecture/roadmap descriptions during implementation. Record the limited
header profile and derivative contract in DECISIONS. Do not mark M4, the
original PLL, or unchanged LPF execution complete.

## Completion and Review Boundaries

Success means the limited syntax and operator contracts are deterministic,
all rejections are actionable and source-located, independent capacitor/LPF
measurements pass, physical runs succeed in both launchers, and documentation
matches implementation. Preserve the existing unary crash fix independently.

This document records the conversation-approved design. Written-spec approval
is still required before writing the implementation plan. No implementation
of this design is authorized by the document's existence alone.
