# Adapted Noise-Free CP-PLL Closed-Loop Design

**Status:** Proposed for written-spec review
**Milestone:** Compatibility checkpoint toward M4, not final MVP acceptance

## Intent and Approved Direction

The user chose complete CP-PLL compatibility before the final CDR benchmark,
then selected an explicitly adapted, noise-free closed loop as the first
execution target. The approved architecture combines event-domain PFD,
divider, and VCO with analog CP and LPF. Block-level validation precedes
closed-loop execution. Hierarchy and connections are deterministic compiler
work; the implementation must not silently rewrite unsupported source.

The upstream identity remains aporiachip/cp-pll-verilogams revision
`a6a1ea1c7dc2c300beb2b3e82d984122123a9c65`. Nominal parameters are a 50 MHz
reference, 10 GHz output, division ratio 200, 100 uA charge-pump current,
50 MHz/V VCO gain, and 0.9 V nominal control voltage. Preserve the upstream
R1=25 kohm, C1=250 pF, C2=5 pF values and record unused parameters.

Success means the adapted source passes analyze, compile, and simulate,
independently verified blocks form a stable closed loop, repeated pinned
Docker and Podman runs satisfy frozen measurement policies, and every source
adaptation is inspectable. This checkpoint does not claim unchanged upstream
execution, noise compatibility, CDR acceptance, or completion of M4.

## Scope and Delivery Boundaries

This is one integrated design with ordered implementation checkpoints:

1. Deterministic scalar hierarchy and parameter elaboration.
2. Physical-time computed delays and sampled-real analog observations.
3. Noise-free adapted blocks with independent unit and physical references.
4. Closed-loop execution, measurements, provenance, and acceptance evidence.

Each checkpoint must pass its focused tests before its consumer is added.
The implementation plan must retain these boundaries as separate reviewable
changes. No general Verilog preprocessor, arbitrary analog events, stochastic
runtime, arrays, user functions, continuous phase integration, transition
operator replacement, or full SystemVerilog elaboration is included.

## Source Adaptations and Provenance

Vendor the six relevant original files: pfd, cp, lpf, vco, divider, and
pll_top. Preserve originals and source hashes; keep executable adaptations
under distinct paths. Record upstream path, fixed revision, original and
adapted hashes, and a per-file change inventory. Retain available upstream
MIT license evidence without inventing missing license text.

Adapted files explicitly select one implementation and contain no active
ifdef branches. Use scalar integer event signals rather than four-state reg
or wire behavior. Expand engineering literals not already supported into
ordinary exponent notation in the adapted files. Noise terms are removed
from the adapted model, never ignored by the compiler. Replace complement
of binary state with `1 - state`. Replace unsupported transition profiles
with explicitly ideal boundary drives in this benchmark.

Retain the LPF input-to-inout adaptation. Its negative nodal contributions
are preserved until independent CP/LPF sign tests establish the intended
charging direction. If any sign must change, add a separately named adapted
fixture and document each equation change. The original and existing LPF
fixtures and their acceptance tests remain unchanged. Do not automatically
correct signs during lowering.

The upstream top feeds VCO control from cp_out, not the LPF auxiliary output;
retain that connection. Do not repurpose the constant lock_det monitor as an
acceptance flag. The new reference source and deck are explicit benchmark
inputs; the original Cadence testbench is not claimed executable.

## Hierarchy and Elaboration

Add an explicit project input listing source paths and a selected top module.
Resolve only these files, with no implicit directory search. Support finite,
acyclic module instances, named scalar port connections, and named constant
numeric parameter overrides. Duplicate modules, recursive instances,
unresolved modules or ports, duplicate overrides, invalid parameter types,
and multiple event drivers fail with source context.

Extend source representation to compilation units and instance declarations.
Resolve parameters in each instance before expression eligibility checks.
Support scalar integer event ports and existing electrical ports; forbid
implicit analog/event conversion. Electrical connectivity is a net relation;
event inputs alias a single owning output or explicit bridge target. Preserve
input contribution restrictions and existing single-module CLI behavior.

Elaboration produces canonical qualified instance/symbol identities and an
immutable flat executable projection, retaining declaration/statement spans,
instance paths, and override origins. This is deterministic elaboration, not
manual source concatenation. Do not flatten by string substitution. Keep
backend node names outside semantic connectivity.

## Event Timing and Adapted Blocks

Retain integer tick scheduling and exact rational physical-time conversion.
For the benchmark, one tick is 1 fs and event grouping tolerance is zero.
Add computed delay operands with finite nonnegative integer results. Capture
a delay value when its control is reached; later state changes do not alter
an already scheduled continuation. Zero delay retains next-delta behavior.
Do not reinterpret existing integer delays as seconds.

Add the arithmetic needed by the adapted model, including typed division
and an explicit checked ceiling-to-integer operation. Integer division
truncates toward zero; real division returns finite binary64. Invalid
operands, division by zero, nonfinite results, and integer overflow fail at
the expression span. Independently loaded IR repeats these checks. Parameter
and dynamic delay expressions retain their distinct validation contexts.

The VCO starts low, toggles first after its initial computed half-period,
and samples control at initialization and each subsequent half-cycle start.
Clamp sampled control to [0, 1.8] V and calculate
`freq = 10e9 + 50e6 * (control - 0.9)` in Hz. Require positive finite frequency.
Schedule each half-period as `ceil((0.5 / freq) / 1e-15)` ticks, checked against
integer range. A pending edge is never rescheduled by intervening observations.
This sampled oscillator is an explicitly different model from upstream idtmod
and from upstream stochastic jitter; validate its discrepancy separately.

The divider starts with count=0 and output=0. On each input rising edge,
increment the count; every N/2 edges reset it and toggle output after 50 ps.
Require positive even N. Delayed values are captured at scheduling time.

The PFD starts with both outputs low. Reference and feedback rising edges
set their respective internal flags. When both flags are high, one reset is
scheduled 300 ps later. Output changes follow flag changes by 80 ps using
captured values. Events at one time process input captures before reset;
reset then clears both flags. This deterministic tie policy is an explicit
adaptation. Input pulses are not suppressed by a blocking reset wait.
Represent required edge lists and captured delayed updates explicitly in IR;
use a single owner for each mutable state. Do not bypass writer validation.

## Analog Observation and Synchronization

Existing A2D targets are binary integers. Add a separately typed sampled-real
voltage binding with one bridge-owned real target and an explicit backend
observation endpoint. It supplies no edge trigger and cannot have a source
initializer or process writer. Event expressions read the bound variable,
never call V or I directly.

At initialization and every analog arrival, obtain a coherent voltage sample
at the arrival time before DES drain. Hold that sample throughout the entire
same-time settlement, including reevaluation iterations. The VCO reads this
snapshot when calculating its next half-period. Refresh only when physical
time advances. Thus immediate D2A changes cannot retroactively change a
scheduled edge or introduce an unbounded sample-feedback iteration.

Preserve binary A2D commit, DES drain, final D2A update, and same-time analog
reevaluation ordering. Retain existing causality and iteration limits.
Expose observations through a backend-neutral adapter extension; ngspice node
lookup and binary64 endpoint normalization stay in its adapter. Existing
adapters and schema 1.8 programs remain compatible through explicit capability
checks. Missing sampling capability fails rather than using a test adapter.

CP consumes explicit ideal voltage drives for UP/DN. Its adapted current
law preserves upstream thresholds, current magnitude, and output resistance;
transition and noise contributions are explicitly absent. Check current
orientation together with the LPF before claiming restoring feedback.

## IR, Configuration, CLI, and Artifacts

Reserve AMS-IR schema 1.10 for elaborated and extended execution. It includes
validated hierarchy provenance, scalar event connectivity, computed delays,
captured delayed updates, supported edge lists, sampled-real bridge records,
and the restricted derivatives in mixed analog projections. Version bridge
configuration separately for the new sampled-real records. Do not admit new
nodes to old schemas. Preserve canonical reading/writing of schemas 1.0-1.9.

The implementation plan must specify exact node payloads, project/configuration
JSON fields, and CLI argument exclusivity before implementation. Use explicit
project input for analyze/compile/simulate; retain all single-source forms.
All entry points and independently loaded IR share deterministic validation.
Generic extensions require construct-level tests, not only benchmark tests.

Publish canonical elaborated IR, normalized configuration, generated analog
model/deck, event and synchronization traces, sampled voltages, final state,
measurements, and provenance. Record all source files, project/configuration,
deck, adaptations, tool/library versions and hashes, image tag/digest,
launcher, numerical settings, and project revision. Failed runs publish no
success directory; existing destinations are never replaced.

## Independent Validation and Frozen Numerical Policy

Use independent analytic and SPICE checks for constant-control VCO frequency,
divider ratio/delay, PFD edge/reset tables, CP polarity, and passive RC response.
For sampled VCO timing, independently compute expected integer ticks using
high-precision arithmetic, including rounding-boundary probes. Each scheduled
half-period differs from ideal by less than 1 fs plus separately bounded
binary64 evaluation error. Verify exact expected event ticks where defined.

Author an independent noise-free loop reference from the documented equations
and event rules, without importing compiler/runtime implementation helpers.
Its identity and provenance must be versioned. A fine-step continuous-phase
reference separately characterizes the sampled VCO adaptation. Neither
reference may be regenerated to excuse an implementation failure.

Before physical block implementation, commit a benchmark numerical-policy
artifact defining solver controls, observation interval, comparison budgets,
reference convergence checks, and rationale. Freeze it before viewing results
from the implementation under test. Before closed-loop implementation, commit
converged reference datasets and fixed loop thresholds. These are ordered
acceptance gates in the implementation plan, not discretionary follow-up work.

The nominal loop run covers 40 us from zero operating-point initialization,
with no UIC, a 50 MHz ideal reference, and VCO initialization as above. Define
lock as every complete 1 us window in the final 5 us satisfying frozen bounds
on mean divided-clock frequency error and peak reference/feedback phase error.
Report the earliest window after which lock persists to the end. Record
control voltage, output/divided clock edge times, UP/DN pulse widths/activity,
frequency error, phase error, and acquisition time. Do not copy the upstream
approximately 25 us statement into a pass threshold without independent
reference evidence.

Closed-loop acceptance requires correct restoring polarity, observed lock,
reference agreement under the frozen policy, and a timestep-convergence check.
A stable but unlocked loop is a failed checkpoint. A reference that fails to
lock requires a reviewed adaptation or scope change before implementation;
never loosen a threshold to rename that result successful.

Require two clean runs under each pinned Docker and Podman launcher.
Canonical compilation artifacts match byte-for-byte. Each run independently
satisfies measurement budgets; do not require OSDI or logs to match as bytes.
Bound wall time and event counts; retain sufficient measurements while avoiding
unnecessary copies of high-rate traces in memory.

## Tests, Documentation, and Review

Inspect existing frontend, IR, event timing, bridge, synchronization, backend,
and CLI tests before changes. Add focused construct tests for hierarchy and
source origins, parameter specialization, expression types, computed delay
capture, simultaneous PFD inputs/reset, sampled-real ownership and snapshot
timing, mixed derivatives, schema rejection/round trips, atomic failures,
and CLI routing. Add physical single-block tests before complete-loop tests.
Run focused suites and the full regression suite at acceptance.

Update README, PRD, ROADMAP, ARCHITECTURE, DECISIONS, supported subset, AMS-IR,
co-simulation protocol, configuration and container documentation. Add benchmark
README, adaptation inventory, numerical policy, reference provenance, and
acceptance evidence. Keep generated build/simulation artifacts outside Git.

## Review and Implementation Gate

This document records the approved conversational architecture. Written-spec
review is still required. After approval, use writing-plans to define the
exact contracts and ordered implementation tasks; the written plan then
requires review and execution-method selection before product changes.
