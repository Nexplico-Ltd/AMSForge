# M5.1 Native ngspice Mixed-Signal Lowering Feasibility Design

Status: written specification approved by the user on 2026-10-12.
Implementation and native qualification have not started.

## Goal and accepted scope

Determine whether deterministic lowering of supported AMSForge mixed-signal
behavior to built-in XSPICE models can reduce external synchronization overhead
while preserving the existing language, event, bridge, and numerical contracts.
The intended users are developers evaluating a future execution backend.
Success requires evidence of semantic equivalence before a performance claim.

The user selected approach A: characterize candidate models in the pinned
runtime, then implement only mappings whose equivalence can be established.
The first workload set is RC feedback and simple edge-triggered fixtures.
CDR and CP-PLL qualification are later work. An unsuccessful mapping is a valid
investigation result; a speedup is not presumed.

Requirements are M5.1 in `docs/ROADMAP.md` and the post-v0.5 investigation in
`docs/PRD.md`. `docs/DECISIONS.md`, `docs/COSIM_PROTOCOL.md`,
`docs/MIXED_SIGNAL_CONFIGURATION.md`, and `docs/AMS_IR_SPEC.md` define the
existing semantic constraints. This experiment does not supersede ADR-005's
production execution architecture or change the default backend.

## Alternatives considered

1. Characterize semantics first, then introduce a narrow opt-in lowering.
   Selected because mismatches can be attributed to individual mappings.
2. Translate complete fixtures immediately using ADC, DAC, and digital models.
   This can produce an example sooner, but couples bridge and event failures.
3. Move bridges into ngspice while retaining the external DES engine.
   This retains per-event external coordination and addresses less of the goal.

## Semantic inventory and mapping matrix

Inventory all currently supported event and mixed IR constructs, including
initialization, assignments, expressions, delays, recurring processes, trigger
lists, NBA updates, computed delays, sampled-real bindings, bridge policies,
and hierarchy provenance. The inventory is broader than the prototype subset.
Each matrix row records the IR construct, semantic obligations, candidate
built-in model and parameters, exact native identity, probe/test references,
source diagnostic behavior, and one of these classifications:

- Supported: all obligations have passing executable evidence in the pinned
  environment, including ordering and observability.
- Conditional: a precisely stated restriction or missing qualification
  prevents a general support claim. Unqualified rows cannot execute through
  the native lowering.
- Unsupported: no equivalent built-in mapping has been established, with a
  recorded semantic or capability blocker.

Initial candidate rows are:

| Behavior | Candidate | Obligations to investigate |
| --- | --- | --- |
| Binary voltage A2D | `adc_bridge` | Initial center-threshold rule, equality, Schmitt memory, direction filtering, crossing timestamp |
| Binary ideal voltage/current D2A | `dac_bridge` | Exact value map, zero transition time, initialization, no extra analog loading |
| Direct A2D-to-D2A RC feedback | ADC/DAC composition | Same-time final excitation, capacitor state, repeated transitions |
| Single `posedge` constant assignment | `d_dff` with constant data | First and repeated activations, initialization and retained state, zero propagation delay |
| Single `posedge` binary data capture | `d_dff` | Arrival sampling, simultaneous data/clock policy, assignment visibility |

These are candidates, not approved translations. The existing RC source has
an edge-triggered `reacted = 1` process as well as direct bridge feedback;
qualification must cover both. A bridge-only experiment does not establish
equivalence for that complete source.

General arithmetic event state, multiple writers, arbitrary process bodies,
trigger lists, `#0`, positive or computed source delays, NBA assignments,
sampled-real delay capture, and source-before-clock tie policy are outside
the initial executable subset. They receive inventory entries and explicit
native rejection, even when supported by the ordinary backend. Multi-bit
and UNKNOWN logic, automatic bridge inference, custom code models, new
native patches, and a simulator upgrade are outside this design.

## Capability and characterization gate

Use the current locked ngspice 44.2 production runtime and existing OpenVAF
identity. `docker/ngspice/source.json` enables XSPICE, but that flag alone does
not prove that required code-model libraries are installed and loaded.
Record actual model loading, library paths and hashes, native build identity,
configure arguments, and parameter acceptance using minimal isolated decks.
Missing required built-in models are capability blockers. Packaging existing
built-in libraries is permitted only without changing locked native source,
patches, or simulator version, and must record the changed packaging identity.

The local `docs/ngspice-47-manual.pdf`, Sections 8.3.1, 8.3.2, and 8.4.12,
provides candidate descriptions, not proof of behavior in 44.2. Its ADC delay
table and explanatory text differ; its flip-flop table lists positive minimum
delays. Inspect pinned implementation and run probes before accepting zero
delays or Schmitt behavior. Record the manual hash and section references in
the matrix; do not add the large currently untracked PDF to the design commit.

Characterize thresholds from below, above, and exactly at each boundary;
initialization inside the hysteresis band; both crossing directions; negative
and inverted D2A value maps; native UNKNOWN output; zero-delay acceptance and
actual behavior; DFF initial state and repeated assignments; and coincident
data/clock changes. A mandatory positive propagation delay is a semantic
blocker, even if a waveform tolerance might conceal it.

Native event observation is also a gate. Establish which API or native output
exposes event times, execution ordering, and repeated same-value assignments.
Retain raw records. Do not synthesize missing delta, NBA, dispatch, or assignment
records by replaying the reference DES after the native run. The supported
subset may exclude ambiguous same-time behavior only through an explicit,
deterministically checked restriction. If such a restriction cannot be checked
before execution, reject the mapping.

## Architecture and data flow

The experiment has four focused units:

1. Capability probes identify and characterize the exact installed models.
2. A pure native lowering consumes validated mixed IR, bridge configuration,
   and an already validated deck binding; it returns generated artifacts and
   a source-to-native mapping or source-located rejection diagnostics.
3. A native runner compiles the analog projection through existing OpenVAF/
   OSDI services, loads explicit built-in models, executes the generated deck,
   captures native observations, and publishes evidence.
4. A comparison/measurement harness runs both engines from identical captured
   inputs and produces semantic results and separate performance measurements.

Frontend analysis and independent IR validation run before native eligibility
checking. The lowering never rewrites source strings to infer semantics.
Backend graph nodes retain IR IDs, source spans, instance origins, bridge IDs,
and the corresponding native instance/node identities. Generated names follow
stable IR/declaration order. The analog projection uses existing ngspice
lowering without redefining contributions or adding frontend constructs.

The ordinary runner retains its `EXTERNAL` source deck. The native runner
creates a private derived deck replacing only the validated D2A bindings with
explicit native bridge instances. Preserve original circuit topology, source
polarity, initial operating point, and source loading. Verify complete endpoint
bindings and reject incompatible source cards. No automatic XSPICE bridges
may silently supply omitted bindings.

Provide an experimental repository harness with an explicit
`--engine external|native` selection and explicit source, bridge, deck, horizon,
and output inputs. It reuses production services; it does not add a public CLI
backend or modify public IR/configuration schemas. Selecting native must fail
clearly on ineligibility. The user may select external for a separate run;
there is no silent fallback inside a native measurement.

## Evidence, diagnostics, and publication

Publish generated IR, analog model, derived deck, normalized configuration,
source mapping, raw native logs and observations, semantic comparison results,
capability results, and a measurement manifest. Capture original input bytes
and hashes, revision, tool/library identities, launcher/image identity, solver
settings, thread policy, observation policy, horizon, and workload definition.
Keep experimental evidence schemas separate from production run schemas.

Unsupported constructs retain source locations; configuration and deck failures
retain the relevant file and pointer/card context. UNKNOWN states, missing
observations, nonfinite values, ignored parameters, native nonconvergence, and
unbounded same-time iteration fail explicitly. Verify native same-time limits
or reject feedback that cannot be executed with bounded failure behavior.
A wall timeout alone does not prove the existing zero-time diagnostic contract.

Use private staging and atomic no-replace publication. Execution failure cannot
publish a successful run. A complete, structurally valid comparison may publish
a numerical/semantic failure as failure evidence. Generated binaries and bulk
run data stay outside Git; commit small source fixtures and summarized evidence.

## Comparison contract

Run both engines with identical original inputs, inclusive physical horizon,
max step, solver settings, thread policy, and observation requests. Existing
golden/reference data remain unchanged. Tests cover RC feedback, edge constant
assignment, binary sampling, time-zero initialization, repeated edges, a final
horizon edge, near-coincident events, exact ties, and bounded feedback failure.
Broader constructs exercise rejection rather than implied support.

Require equal event values, initialization flags, assignment multiplicity,
and all observable active/NBA/delta ordering relevant to the accepted subset.
An uninitialized variable is not an initialized binary zero: the RC `reacted`
state requires explicit attention. Missing ordering/assignment observations
prevent qualification. Exact event-time equality tolerance remains zero where
configured zero. A native double is recorded with its actual value, not rounded
or backdated to fabricate agreement with reference rational timestamps.

Compare raw crossing evidence under the existing first-accepted-sample bridge
contract. Different crossing semantics are not justified by numeric proximity.
Apply existing waveform/solver policies only where defined for the fixture.
M3.3 RC acceptance currently establishes feedback behavior and repeatability,
not a numerical cross-backend waveform budget. Therefore a new RC waveform
budget cannot be silently inferred from max step or event grouping. Record
pointwise errors on matching requested observation times and mark numerical
qualification unavailable when no applicable policy exists. A separate explicit
policy decision is required to introduce any new acceptance limit.

No resampling, fabricated phase/delta records, weakened tolerances, or changed
golden data may make a failed comparison pass. If a required contract cannot
be observed or reproduced, classify it as a blocker before performance promotion.

## Performance experiment

Measure only semantically qualified workloads for equivalence-based speedup
claims. Exploratory timings for failed mappings may be retained but must be
labeled non-equivalent. Separate deterministic generation, OpenVAF compilation,
native setup/model loading, transient execution, evidence publication, and
end-to-end costs. Reuse the same compiled analog binary for both execution
engines in runtime-only comparisons and report its identity.

Use three predetermined event-density levels, 1x, 10x, and 100x, with a fixed
horizon and exact tick period. Prepare explicit identical stimulus decks for
each pair. Choose one common max step resolving the shortest workload pulse;
validate actual event counts and record the full definition before measurement.
Include RC feedback as a separate workload, without silently changing its
accepted source/deck to increase rate. Warm up each engine once, then collect
five measured pairs per workload/density, alternating engine order. Retain
individual observations and report median, range, and external/native ratios.

Record wall time, user/system CPU, concurrent process-group peak RSS, actual
event count, analog advance requests, native run/resume commands, shared API
commands, synchronization boundaries, and callback invocations. Count analog
accepted steps separately when exposed; unavailable counters are explicitly
unavailable rather than inferred from commands. Counters must be observational
and must not add per-event stops to the native execution being measured.

OS context switches are separate from logical domain synchronization. On Linux,
capture voluntary/involuntary per-thread counters or equivalent accounting
covering native worker threads, with baseline/end boundaries and recorded
coverage. Account for child processes without treating parent-only counters as
whole-job measurements. Report sampling/exited-thread limitations explicitly.
Match trace/observation policies across engines and disclose unmatched overhead.

## Tests and likely files

- New focused modules under `src/amsforge/backends/ngspice/` for native
  eligibility/lowering and execution, using existing validation and analog
  compilation helpers.
- A repository experiment harness under `scripts/`, with fixture workloads
  and comparison helpers under `tests/backend/` and `tests/integration/`.
- Construct-level deterministic output/source-map tests and explicit rejection
  tests, followed by pinned native capability and physical comparison tests.
- Reuse `mixed_rc_feedback.vams`, its bridge configuration and deck, and
  `tests/backend/run_ngspice_cosim.py` as reference inputs/services. Add separate
  minimal edge fixtures rather than broadening `edge_clock.vams` semantics.
- Write inventory and final results under `docs/acceptance/`; update architecture
  and roadmap only to describe evidenced experimental behavior/status.

Run focused semantic tests, real pinned probes, repeated Docker/Podman
comparisons, and the applicable regression suite after implementation. This
document-only stage runs no compiler or physical qualification tests.

## Decision and stopping conditions

Go means at least the required RC and edge fixture obligations have complete
semantic and numerical evidence, deterministic artifacts, and reproducible
measurements. Recommend production work only with an observed runtime benefit,
reporting its workload/density range and end-to-end compilation tradeoff. No
arbitrary speedup percentage is an acceptance threshold.

No-go records model availability, unavoidable delays, initialization differences,
crossing behavior, event observability/ordering, numeric qualification, or absent
performance benefit as specific blockers. Do not expand into custom code models,
native patches, or a simulator upgrade to rescue this experiment.

A documented no-go can close this investigation. If no equivalent prototype
exists or required numerical policy/evidence is missing, explicitly state that
the roadmap's prototype-equivalence exit criteria remain unmet; do not mark the
full M5.1 milestone accepted. Any subsequent scope or exit-criteria revision
requires an explicit decision. M4.1 publication gates, v0.4 acceptance, and the
existing production backend remain independent of this experimental outcome.
