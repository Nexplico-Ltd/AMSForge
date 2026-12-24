# Source Cross Events with OSDI and the AMSForge Runtime

Date: 2026-10-13.
Status: Approved by the owner on 2026-10-13; implementation plan review pending.

## Intent and decision

The owner selected expanded language support as the objective, selected OSDI
plus the existing AMSForge event runtime as the architecture, selected
`@(cross(...))` as the first construct, and approved the initial restricted
scope and subsequently approved this written specification. This document
defines its executable contract. Implementation requires review of the
subsequent implementation plan.

Success means compiling the admitted source construct deterministically,
executing each resolved crossing body with preserved state and source identity,
and proving synchronization with the analog solver. Performance improvement is
not an acceptance requirement. Unsupported forms must fail explicitly.

M5.1's direct built-in ADC/DAC/DFF candidates remain unqualified. This proposal
does not promote those mappings. Analog equations continue through OpenVAF/OSDI;
crossing detection belongs to the ngspice adapter; crossing bodies execute using
AMSForge's deterministic runtime. No source body is translated into `.control`.

## Requirements and references

- `docs/PRD.md`: deterministic compilation and explicit supported subsets.
- `docs/DECISIONS.md`: frontend/backend separation, explicit OSDI loading,
  discontinuity handling, and accepted model-output crossing refinement.
- `docs/VERILOG_AMS_SUBSET.md`: cross recognition currently does not establish
  source-level execution.
- `docs/AMS_IR_SPEC.md`: project schemas 1.10 and 1.11, source origins,
  domain projection, initialization and ownership.
- `docs/COSIM_PROTOCOL.md`: exact time, inclusive horizon, event phases,
  arrival snapshots, D2A batching and same-time limits.
- `docs/MIXED_SIGNAL_CONFIGURATION.md`: explicit endpoint binding and backend
  restrictions.
- `docs/acceptance/m51-native-feasibility.md`: the native mapping evidence boundary.
- [Accellera VAMS-2023 LRM](https://www.accellera.org/images/downloads/standards/v-ams/VAMS-LRM-2023.pdf),
  Sections 3.2.2 and 5.10.3.1-2: numeric initialization and monitored events.

The LRM describes transient-only cross events after time zero, directional
monitoring, solver-selected omitted tolerances, and stateful monitor placement
restrictions. Analog-assigned numeric variables start at zero. Those language
requirements are distinct from the implementation contracts below. This is a
restricted supported subset, not complete Verilog-AMS conformance.

## Admitted source and entry point

The first entry point is the existing project analyze/compile/simulate flow,
including a project containing one module. Existing single-source legacy flows
retain their contracts and diagnose this construct as unavailable until separately
extended. Existing project hierarchy and origin mapping apply.

An admitted event appears directly in an analog block:

```verilog
module crossing_counter(clk);
    input clk;
    electrical clk;
    parameter real vth = 0.9;
    integer count;
    analog begin
        @(cross(V(clk) - vth, +1))
            count = count + 1;
    end
endmodule
```

The event expression is exactly `V(node) - threshold`, where `node` is an
elaborated scalar electrical port or node and `threshold` is a finite numeric
constant expression over immutable parameters. The direction is required and
must evaluate at compilation to integer -1, 0 or +1. Parameter specialization
must finish before backend monitor construction.

The body admits blocks, blocking assignments to scalar integer/real state,
and the already implemented numeric expressions, `if` and `case` forms.
It cannot probe analog values, call analog operators, contribute to a branch,
wait, delay, perform NBA updates, or contain nested event controls. Existing
numeric checks remain authoritative. Each writable state has one source owner;
multiple cross bodies writing one state are rejected in this checkpoint.

Each admitted cross-owned variable defaults to typed zero before analog
initialization. Constant declaration initializers already supported by the
project frontend may override that baseline. Ordinary event declarations keep
their existing initialization rules. A variable assigned both continuously and
by a crossing body, or by an ordinary digital process and a crossing body, is
rejected. Read-only use by existing digital processes is permitted; ownership
validation must identify its cross owner.

Unconditional analog equations may coexist in the block but cannot read the
cross-owned state. Such dependencies fail with a source-located diagnostic.
Electrical feedback uses an explicit existing D2A binding and value map.
Consequently, sample-and-hold bodies using `V(in)` and direct analog expressions
using held state remain outside this first checkpoint.

Other refused forms include omitted direction, additional tolerance/enable
arguments, differential probes, arbitrary monitored arithmetic, mutable
thresholds, cross calls used as numeric expressions, dynamically conditional
monitor placement, loops, event unions and indexed state. No refused form is
silently rewritten or delegated to OpenVAF.

## Semantic representation and IR

Add project schema 1.12 only for projects using this feature. Older projects
continue to emit their current schemas. Older schemas reject new nodes.

Represent each monitor as a typed `cross_event` descriptor with a stable ID,
electrical reference, threshold expression, constant direction, body ID,
source span and elaborated origin. The body is an immediate, non-suspending
process with explicit `cross` ownership, not a binary edge subscriber.
Cross-owned declarations retain their analog source context and explicit
initialization policy even though their bodies use runtime numeric operations.
The storage/dispatch projection must not relabel the source context as digital.

IR validation checks descriptor/body references, threshold dependencies,
direction, state ownership, placement and the prohibited domain reads. The
analog projection omits crossing bodies and cross-owned declarations. The
runtime projection retains those declarations and bodies. No private integer
toggle is invented to encode notifications.

For an elaborated electrical reference, configuration schema 1.1 introduces
`backends.ngspice.cross` as an ordered array of records with exactly `target`,
`node`, and `observation`. `target` is the fully qualified electrical reference;
`node` is the concrete deck voltage node; `observation` must be `model_output`
in this checkpoint. Every distinct monitored reference must have exactly one
record; missing, duplicate and unused bindings fail. Several source monitors
may share that record. Threshold and direction remain source-defined.
Schema 1.0 remains supported for projects without cross events.

The existing binding proof must validate observation classification; a label
alone cannot qualify a node. Unknown classifications, capacitor-state and ideal
source observations are rejected for this checkpoint rather than downgraded to
sample-only monitoring. A cross-only project may use empty A2D/D2A arrays;
project routing must recognize its monitor descriptors as mixed execution.

## Monitor lifecycle and numerical contract

Initialization captures the accepted operating-point voltage and establishes
private monitor history without firing a body. Cross-owned state already has
its initial value. No cross event occurs at physical time zero, including
initial same-time settling. Rejected native trials cannot change monitor history
or publish events.

Use a monitor-specific accepted sign history instead of A2D's binary center
initialization or hysteresis. A rising event requires an established negative
side followed by an accepted strictly positive side; a falling event requires
the converse. An exact-zero sample preserves the previous nonzero side and
does not itself dispatch. Initial zero followed by one nonzero side establishes
a baseline without dispatch. A zero plateau followed by the opposite side
dispatches once on departure; touching zero and returning to the original side
does not dispatch. Repeated callbacks of the same accepted observation cannot
repeat a notification. Direction filtering retains the private sign history.

The pinned adapter must refine the crossing before delivering the first
accepted point on the opposite side. Existing `accepted-crossing-refinement-v1`
is a candidate mechanism, not proof of this lifecycle. Its untripped-baseline
restriction, exact-zero behavior, rearming and duplicate endpoint handling must
be covered by physical tests. If additional native lifecycle support is needed,
it requires a separately identified patch/capability with locked source, header,
binary and sidecar evidence; it must not alter the accepted A2D contract.

The default backend crossing bracket target is 0.1 fs, independent of DES event
grouping and waveform comparison budgets. Omitted source tolerances use the
documented backend policy. No timestamp is interpolated, rounded to a source
tick or backdated. The actual accepted native timestamp is represented under
the existing exact-rational endpoint rules.

A native bracket target is not a universal error bound on an analytic root.
Integration error, threshold plateaus and pulses missed entirely between trial
points remain separate limitations. Record maximum step and bracket capability;
validate smooth crossings against independent equations and repeat at a smaller
maximum step. Failure to qualify an endpoint must fail execution, not fall back
to a coarse monitor.

At most 64 distinct native monitors are active, counting existing A2D endpoints
and the cross monitor inventory together. Resource limits are checked before
execution. Sharing identical monitor parameters is permitted internally only
if every source body keeps its separate identity and invocation record.

## Runtime arrivals and synchronization

Extend analog arrivals with an ordered batch of monitor notifications separate
from A2D state updates. Each includes monitor identity, actual direction and an
accepted-observation identity. Validate the complete batch before mutating
runtime state: unknown IDs, wrong directions, duplicates, nonfinite timestamps
and inconsistent times are terminal errors. Legacy adapters supply an empty
batch and retain their behavior.

A boundary carrying only cross notifications is valid, including when the body
writes the same value as before. The coordinator's early-arrival and progress
checks must use pending monitor notifications, not require an A2D state change.
Accepted-observation identities are consumed once; do not merge distinct
crossings merely because the physical time is equal.

The first checkpoint requires zero event-time grouping tolerance when source
cross events are present. At an arrival, capture sampled-real values, commit
existing A2D input updates, and enqueue cross bodies in elaborated source order
before draining active work. Ordinary work already queued at that time retains
its insertion order. Cross bodies execute in the active phase with blocking
statement order; NBA and following deltas retain the existing scheduler rules.
The initial checkpoint rejects `settle_d2a_before_a2d=True` with source cross
events to avoid introducing an unqualified tie policy.

After drain, apply each D2A source's final value once and reevaluate at the same
physical time. Current direct-feedthrough restrictions remain enforced.
Distinct qualified same-time monitor notifications can begin another iteration;
each counts against dispatch and same-time limits. Errors include source span
and monitor identity. A repeated native observation is consumed without
reexecuting the body or creating an artificial delta.

The horizon is inclusive: notifications resolved at the horizon are drained
fully, including their triggered digital work and final D2A batch. No body from
a later accepted point executes. The analog solver must not advance beyond
the earlier of the next scheduled runtime event and the requested horizon.

## Artifacts and failure behavior

Compile output contains schema 1.12 IR, the OSDI-compatible analog source,
normalized configuration and source-origin mapping. Source `cross` calls and
their bodies must not appear in emitted OpenVAF input.

Simulation evidence records the normalized monitor inventory, actual backend
capability identity, initialization baselines, crossing direction/time,
source-body activations and every assignment, including repeated same-value
writes. Saved verification reconstructs inventory from captured source/IR and
configuration; it cannot start native tools. Parent publication validates the
new evidence before atomic output publication. Existing evidence remains valid.

Unsupported source forms and invalid configuration fail before native startup.
Unavailable or mismatched backend capabilities, invalid callback payloads,
nonfinite observations and synchronization limits terminate the run explicitly.
No success directory is published after failure.

## Verification and acceptance

Tests must establish semantics rather than mirror the lowering implementation:

1. Parser/analyzer: typed cross syntax, exact spans, hierarchy origins,
   constant specialization and every refused form above.
2. IR: round trips, rejection in older schemas, ownership, domain projection,
   zero initialization and preservation of legacy nullable event state.
3. Scripted adapter/runtime: both directions, initial negative/positive/zero,
   zero touch/plateau/departure, direction filtering, duplicate observations,
   repeated assignments and multiple source bodies sharing an endpoint.
4. Synchronization: scheduled event before/after/at a crossing, active/NBA/delta
   order, sampled snapshots, inclusive horizon, cross-only arrivals, D2A feedback,
   malformed batches and zero-time bounds with source-located diagnostics.
5. Native physical: independent smooth model-output waveform roots; negative,
   positive and exact-zero baselines; both directions; exact-zero intermediate
   samples; plateau/touch behavior; rearming; trial rejection and analog history
   preservation; multiple monitor registration; unavailable-capability refusal.
6. Repeated required Docker and Podman project CLI runs: identical state and
   source assignment identities, bounded crossing error on independent smooth
   fixtures, smaller-step convergence, evidence hashes and offline tamper checks.
7. Focused compiler/runtime/backend regression followed by the practical broader
   regression required by the engineering contract. Existing CDR CI selection
   and numeric/golden policies remain unchanged.

For smooth physical fixtures with independently known roots, the initial timing
budget is 1 fs per crossing and the smaller-step timing difference is at most
1 fs. This is a new fixture-specific budget, not a modification of existing
benchmarks or a universal source guarantee. An unmet budget blocks promotion;
changing it requires a documented numerical decision.

Implementation is accepted only when the admitted constructs pass all applicable
layers, unsupported cases refuse clearly, legacy semantics remain intact, and
documentation agrees with the compiler. No product support claim is made by
this design document.

## Expected changes and delivery boundary

Likely changes span frontend parsing/classification/semantic analysis, project
elaboration, IR models/builders/validation/serialization/projection, mixed
configuration, event session dispatch, coordinator arrivals, ngspice monitoring,
project routing, artifact evidence and saved verification. A native capability
extension may also affect pinned build inputs and physical fixtures.

Update README, PRD, subset, IR, configuration, protocol and architecture docs
when behavior lands. Record the selected architecture in DECISIONS after owner
approval. The next implementation plan must separate source/IR, generic runtime,
native qualification and CLI/evidence tasks with an explicit native promotion
gate. Continuous reads of held state, analog sampling in bodies, timer,
transition, general expressions and built-in-model selection are later scopes.
