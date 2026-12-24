# Post-v0.5 Roadmap Extension

Date: 2026-10-13.

Status: Written specification approved; implementation plan awaiting review.

## Goal and agreed intent

Extend the AMSForge roadmap beyond v0.5 with actionable, cumulative milestones
for mixed-signal model authors and verification engineers. The user selected
the priority order: signal observation, performance measurement and improvement,
then ngspice/XSPICE integration expansion. The user approved the proposed
v0.6 through v1.0 structure on 2026-10-13.

Success means that each planned milestone identifies user value, deliverables,
dependencies, tests, exit criteria and unsupported assumptions. This task
updates planning documents; implementation of the proposed subsystems requires
separate designs and qualification. Release labels express delivery order,
not dates or claims of implemented support.

The request's M0.5 label is interpreted as the existing v0.5 Agent Skill release.
Existing M5.1 naming and evidence are retained rather than renumbered.

## Existing requirements and evidence

The design follows the source-of-truth order in AGENTS.md:

- Accepted architecture decisions in [DECISIONS.md](../../DECISIONS.md) retain
  precedence, particularly backend separation, exact event ordering and
  source traceability.
- [PRD.md](../../PRD.md), Sections 4, 7 and 10, define determinism,
  verification, provenance and post-MVP boundaries.
- [ROADMAP.md](../../ROADMAP.md) records accepted v0.4 MVP scope, the M4.1
  publication gate, v0.5 Agent Skill work and the M5.1 investigation.
- [ARCHITECTURE.md](../../ARCHITECTURE.md) already separates the frontend,
  AMS-IR, event runtime, synchronization coordinator and ngspice adapter.
- [COSIM_PROTOCOL.md](../../COSIM_PROTOCOL.md) and
  [MIXED_SIGNAL_CONFIGURATION.md](../../MIXED_SIGNAL_CONFIGURATION.md) define
  existing timing, bridge and observation contracts.

The implementation already includes bounded trace streaming, selected callback
observations, sampled-real arrival snapshots, specialized CDR observations and
restricted source cross events. v0.6 generalizes user access to supported
observations; it does not claim these foundations are absent.

The [M5.1 feasibility record](../../acceptance/m51-native-feasibility.md) rejects
the investigated direct built-in ADC/DAC/DFF mappings. No native source mapping
or speedup is qualified; prototype, equivalence and measurement exit criteria
remain unmet. The [mapping inventory](../../acceptance/m51-native-mapping.md)
records initialization, hysteresis, assignment visibility and scheduling
blockers. ADR-029's accepted source cross path does not overturn this result:
continuous equations run through OpenVAF/OSDI, ngspice supplies qualified
accepted observations, and AMSForge executes event bodies.

M4.1 publication gates remain required before the v0.5 release. ADR-027 retains
CP-PLL as optional external input. ADR-028 excludes CDR tests from CI; this
planning update does not add them back. Targeted local physical qualification
can still be required for future changes that affect relevant behavior.

## Chosen approach and alternatives

Choose incremental engineering capability: expose observations, establish
reproducible performance evidence, optimize measured costs, then investigate
additional native integration. This gives users useful intermediate releases
and supplies evidence for later architectural decisions.

A Rust-first rewrite would commit to a large migration before identifying the
dominant costs. Rust acceleration remains a conditional experiment within
v0.7, rather than a required rewrite or an analog solver replacement.

A native-execution-first program would encounter the demonstrated M5.1 semantic
mismatches before delivering general observation and measurement tooling.
v0.8 instead separates integration infrastructure from narrowly qualified
execution experiments. Built-in availability alone never proves equivalence.

## Milestone sequence

| Release | Planned scope | Primary dependency |
| --- | --- | --- |
| v0.6 | Signal Probing & Waveform Tooling | Existing source maps, traces and observation adapters |
| v0.7 | Performance Engineering | Validated observations and reproducible workloads |
| v0.8 | ngspice/XSPICE Integration | Performance evidence and preserved M5.1 blockers |
| v0.9 | Validated Language & Interoperability Expansion | User-selected use cases and qualified execution capabilities |
| v1.0 | Stable Engineering Workflow | Accepted supported scope and compatibility evidence |

Each release retains applicable requirements and accepted behavior from earlier
releases. Research may run independently, but promotion requires its documented
semantic and numerical gates. A Rust or native-execution no-go result does not
block useful improvements in its parent release; the decision and limitations
must be recorded explicitly.

## v0.6: Signal Probing & Waveform Tooling

Deliver a common observation workflow for selected supported electrical
voltages, scalar event variables and bridge signals. Resolve requested signals
through canonical identities, hierarchy aliases and original source spans.
Keep backend vector names in adapters. An invalid, ambiguous or unavailable
probe fails clearly instead of inferring an endpoint.

Internal checkpoints:

- **M6.1: Probe selection and identity.** Define explicit selection, an
  inspectable inventory, source/hierarchy mapping and adapter capability checks.
- **M6.2: Recorded observations and export.** Stream bounded output with signal
  type, initialization status, exact available timing and provenance. Export
  analog/scalar records to CSV and supported binary event signals to VCD.
- **M6.3: Waveform and event inspection.** Align recorded observations with
  assignments and bridge events for offline debugging and comparison.

The recording contract distinguishes accepted analog solver samples, requested
sample times, committed event changes and existing arrival snapshots. Event
records preserve tick, delta, phase and stable ordering where available. Native
analog timestamps are not promoted to event phases or exact source time by
guessing. Uninitialized event state remains explicit; unsupported VCD types
must be rejected rather than silently coerced. Branch currents and internal
analog quantities are later capability-dependent extensions, not initial
promises.

Observation is separate from behavioral sampled-real bridges. A passive probe
must not write model state or generate source triggers. Requested sampling may
introduce solver stops; its policy and numerical effects must be recorded and
qualified. Interpolation is explicitly labeled and cannot redefine a crossing
or create evidence for an uncaptured event.

Exit criteria require deterministic export, strict selection diagnostics,
source mapping, bounded storage, atomic publication and failure cleanup. Tests
compare executions with and without probing: event ordering and assignments
remain identical, and analog differences satisfy the applicable unchanged
numerical policy. Format tests cover uninitialized values, multiple changes at
one physical time and legacy saved-run compatibility. The first release needs
a headless offline inspection workflow; an interactive GUI is a later option.

## v0.7: Performance Engineering

Establish reproducible workloads that vary event density, simulation duration
and probe count. Cover event-only execution and small analog/event feedback;
use the accepted CDR locally when relevant. Optional external benchmarks retain
their explicit input and licensing boundaries.

Internal checkpoints:

- **M7.1: Baseline and profiling.** Separate frontend/lowering and native
  compilation/setup costs from transient execution, DES dispatch, callback and
  synchronization processing, and trace serialization/I/O.
- **M7.2: Measured improvements.** Optimize identified hot paths, allocations,
  data copies, callback processing and output work without weakening semantics.
- **M7.3: Conditional Rust acceleration investigation.** Prototype a measured
  runtime hot path and record an evidence-based adoption or no-go decision.

Measurements include wall and CPU time, peak process-tree memory, output size,
event throughput, callbacks, analog advances and logical synchronization
counts. Actual operating-system context switches are measured separately;
logical synchronization calls are not labeled context switches. Record workload
hashes, probe policy, toolchain/image identity, thread settings and repeated
sample distributions. Profiled timings and normal benchmark timings are
separate, and missing resource observations are explicit.

Freeze scenario-specific improvement targets and regression budgets after the
baseline and before evaluating an optimization. No speedup factor is presumed
in this roadmap. Existing bounded streaming and callback caches are baseline
features, not new unmeasured improvements.

Rust candidates include DES execution, queue operations and trace processing,
chosen by measured cost. Retain Python as the reference implementation and
preserve integer/rational time, overflow checks, nullable initialization, source
diagnostics, delta/NBA ordering and artifact contracts. The experiment measures
language-boundary costs as part of complete workloads. The analog solver remains
ngspice; moving Python orchestration alone does not imply faster analog solves.

Exit criteria require repeatable baselines, documented improvements or no-go
decisions, unchanged semantic/numerical gates and complete provenance. Any
promoted Rust path additionally needs differential runtime tests, deterministic
artifact checks, reproducible packaging and explicit engine selection without
silent fallback. Microbenchmark wins alone cannot qualify production adoption.

## v0.8: ngspice/XSPICE Integration

Extend the existing ngspice integration in independently reviewable stages:

- **M8.1: Capability and model management.** Inventory required APIs, model
  libraries and downstream patches by actual binary identity; validate loading,
  compatibility, lifecycle and reproducible build inputs.
- **M8.2: Narrow execution feasibility.** Investigate a separately designed
  custom code model or alternative deterministic built-in composition that
  directly addresses documented M5.1 blockers.
- **M8.3: Qualification and adoption decision.** Compare qualified candidates
  with the existing external runtime on shared source/configuration and
  repeatable performance workloads. Promote only proven mappings.

The external co-simulation runtime remains the reference execution path.
Frontend and AMS-IR semantics stay backend-neutral; model generation and native
workarounds belong in adapters/lowering. Explicitly selected native execution
must reject unsupported input without silently switching engines.

Qualification covers startup and uninitialized state, threshold equality and
hysteresis, both crossing directions, repeated same-value assignments, exact
ties, active/NBA/delta ordering, delayed work, final D2A batching, retained
analog state, inclusive horizons and bounded zero-time failures. Native event
node histories cannot stand in for missing source assignment records.

Exit criteria for integration infrastructure require capability and lifecycle
tests. Execution adoption additionally requires construct-level equivalence,
synchronization and waveform comparisons under unchanged criteria, repeated
physical qualification and measured workload benefit. Failed feasibility
remains a recorded no-go with explicit unsupported mappings; production native
execution is not a mandatory outcome of the research.

A simulator upgrade or additional patch has its own reviewed design, binary
capability evidence and qualification. A newer manual is descriptive input,
not proof that the locked binary exports an API or preserves behavior.

## v0.9: Validated Language & Interoperability Expansion

Prioritize concrete models supplied by users. Separate broader event/analog
constructs, richer discipline/connectmodule behavior, RNM interoperability and
additional benchmark/backend work into individual projects with their own
design, plan and acceptance. These are candidate tracks within a release,
not a promise to implement every language feature.

Exit criteria for each selected increment require explicit semantics,
source-preserving versioned IR, deterministic execution or lowering,
construct-level tests and clear rejection of adjacent unsupported cases.
Cross-domain additions require synchronization tests; interoperability defines
value encodings, timing, ownership and failure behavior explicitly. A runnable
example with independent expected behavior is required for each adopted track.

## v1.0: Stable Engineering Workflow

Stabilize the documented supported subset and end-to-end workflow. Publish CLI,
configuration and artifact compatibility policies, schema evolution and
migration guidance, reproducible installation/runtime instructions and
regression/qualification procedures. Stabilize probe/export formats adopted by
earlier releases. Known unsupported behavior remains visible.

Exit criteria require compatibility tests for the declared supported versions,
clean installation and example reproduction, retained provenance and qualified
supported workflows. v1.0 does not promise full IEEE Verilog-AMS, a commercial
simulator replacement or an additional platform without separate evidence.

## Documentation implementation boundary

After written-specification review and implementation-plan approval, update:

- `docs/ROADMAP.md`: replace the generic later-candidates paragraph with the
  release sequence and detailed deliverables, tests, dependencies and exit
  criteria. Insert new release sections after the existing M5.1 record and
  before historical M3.3/CP-PLL sections. Preserve historical acceptance and
  the M5.1 no-go status, including unmet prototype/measurement criteria.
- `docs/PRD.md`, Section 10: replace the generic later-candidates summary with
  a concise matching sequence. Describe M5.1 as the existing investigated
  no-go rather than the next unstarted investigation. Keep technical semantics
  in their dedicated specifications and preserve Sections 1-9.

No runtime, CLI, IR schema, accepted architecture decision, golden data, native
build or CI selection changes are part of this documentation implementation.
Each future subsystem follows a separate specification/plan cycle. Exact CLI
flags, probe schemas, Rust libraries and custom model interfaces belong to those
designs; this roadmap does not select them prematurely.

## Verification and review

Inspect existing `tests/docs/test_milestone_alignment.py` and
`tests/docs/test_prd_consistency.py` before edits. Run the existing documentation
suite after this specification and after the later roadmap update. This
reversible planning-only change needs no runtime tests or heavy physical runs.

Review the written artifact for milestone order, cumulative requirements,
clear planned versus accepted status, conditional research outcomes,
preserved M4.1/M5.1/ADR-027/ADR-028/ADR-029 scope, consistent PRD summaries,
pure English, valid relative links and absence of unspecified success criteria.
Run `git diff --check` and stage only task-owned documentation. Do not include
the user's untracked ngspice manual or generated artifacts.

## Supporting technical references

- [ngspice shared-library interface](https://ngspice.sourceforge.io/shared.html)
  describes programmatic control, data callbacks and pause/resume integration.
- [ngspice XSPICE model development](https://ngspice.sourceforge.io/xspicehowto.html)
  describes custom code-model development and runtime-loaded model libraries.
- [PyO3 performance guide](https://pyo3.rs/main/performance.html) describes
  boundary conversion and allocation costs relevant to a Rust experiment.

These references identify mechanisms and tradeoffs. Installed capability
evidence and AMSForge's accepted semantics determine qualification.
