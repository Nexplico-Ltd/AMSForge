# Native Clock Crossing Refinement

## Goal and authorization

The user requested a fix after the saved-run diagnosis identified sampled
clock detection reversing the Alexander decision near 227 ns. Implement a
backend correction and qualify it against the unchanged frozen CDR reference.
The existing native inline execution method and sequential heavy-job policy
continue to apply.

## Chosen design

Add circuit-scoped native voltage-trip monitors for proven `model_output`
A2D endpoints. At a converged transient trial, before irreversible acceptance,
check the armed threshold against the last accepted node voltage. If a trip
occurred across a step longer than 0.1 fs, reject that trial and halve the step
using ngspice's existing transient retry path. Accepted points before the trip
advance the left bracket; the first accepted trip is bounded by a 0.1 fs
bracket. No rejected observation is delivered to Python, and the adapter keeps
the actual accepted timestamp. Native RC and OSDI integral history use the
existing retry mechanism; no solution reset or post hoc timestamp change.

Clock refinement applies only to proven model outputs. Capacitor-state and
ideal-source observations retain their current route. Configured CDR maximum
step remains 1 ps, event tick 1 fs, grouping tolerance zero and nominal/refined
solver options unchanged. Unobserved pulses shorter than a native step remain
outside this trip-bracketing guarantee.

Model `$bound_step` lowering was considered and rejected: the pinned OpenVAF
23.5.0 crashes for constant and dynamic calls. Whole-run tiny steps are too
expensive and change the frozen maximum-step setting. Python backdating would
leave native feedback state at the wrong time.

## Native interface and lifecycle

`ngSpice_ClearCrossings(void)` clears the current circuit's monitor set.
`ngSpice_AddCrossing(const char *node, double threshold, int direction,
double resolution)` appends one monitor; direction is +1 or -1. Both return
boolean success and require a paused, initialized, incomplete transient.
Time zero is allowed after the operating-point transient observation.
Reject missing/ground/branch nodes, nonfinite values, nonpositive resolution,
invalid direction, already-tripped baselines and more than 64 monitors.
Baselines are directional: rising trips are armed only below threshold and
detect values at or above it; falling trips are armed at or above threshold
and detect values strictly below it. This preserves the zero-hysteresis
Schmitt rule that equality is High and avoids treating an equal High baseline
as an already-completed falling edge. The adapter's stop condition uses the
same strict falling comparison when hysteresis is zero.

Monitor state belongs to the circuit, is initialized empty, and is cleared on
restart. Registration records the accepted voltage and time; accepted points
update those baselines. A rejected trial does not alter them. Multiple
monitors refine the earliest detected trip; ordinary Newton/LTE rejection
continues normally. A nonrepresentable refinement step fails explicitly.
The monitors are fixed-size circuit fields, so circuit destruction needs no
additional allocation cleanup.

The adapter clears and arms monitors before each positive advance using
current Schmitt state and threshold/hysteresis. Same-time reevaluation and
external excitation notification retain existing semantics. Native failures
make the adapter terminal with bridge/time context.

## Identity and evidence

Add a third pinned patch and dedicated binary sidecar
`accepted-crossing-refinement-v1`, binding all three patch hashes, upstream
archive/revision, configure arguments and actual library digest. Require it
for model-output A2D before loading the model/circuit. Existing storage and
discontinuity capabilities remain separately validated.

Completed manifests record `ngspice_crossing_refinement` with strategy
`native-bisection-before-accept-v1`, exact 0.1 fs resolution, endpoint nodes,
bridge IDs, thresholds/hysteresis and the verified capability. Parent result
validation checks required model-output evidence against captured bridges.
Saved-run verification validates present blocks offline; legacy absence
remains valid and does not imply corrected clock accuracy.

## Required verification

1. Compile a constant-frequency analog oscillator and verify crossings just
   before and after an exact DES boundary; preserve exact simultaneous policy.
2. Verify both polarities, repeated pauses, analog phase/RC preservation and
   invalid native registrations. Show the old sample route fails the close
   boundary case.
3. Verify capability/hash rejection, strict recorded evidence, multiple
   endpoints, required worker publication and legacy saved-run compatibility.
4. Execute full 4096 UI CDR twice nominal and once refined in Docker and
   Podman, with all six frozen metric families and refinement passing.
5. Execute practical regression and CP-PLL compatibility gates sequentially.
   Retain failures, successful runs, commands, identities and resources.

No golden regeneration, tolerance widening, frozen source/configuration
change or unsupported frontend expansion is authorized by this design.
