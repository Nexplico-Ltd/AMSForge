# M3.3 Source-to-CLI Mixed-Signal Execution

**Status:** Proposed for written-spec review
**Milestone:** M3.3, completion of M3 / v0.3 synchronization acceptance

## Intent and Accepted Scope

The user wants the next milestone to finish M3. The accepted scope connects
Verilog-AMS source, explicit bridge configuration, mixed-domain AMS-IR, and
CLI execution to the accepted M3.1 coordinator and M3.2 ngspice adapter.
A small closed-loop circuit proves end-to-end execution, deterministic
ordering, reproducibility, and bounded failure. Full behavioral CDR execution,
independent golden data, and waveform correlation remain M4 / v0.4 work.

The user approved both the input/component boundaries and the synchronization,
diagnostic, and acceptance design in conversation. This document makes those
choices concrete for a separate written-spec review before implementation.

## Requirement and Decision Alignment

Implement FR-11 through FR-15 and the v0.3 exit criteria in PRD section 5.3
and ROADMAP: configurable bridges, earliest-boundary synchronization,
deterministic same-time iteration, and actionable bounded failure.

ADR-010 and ADR-011 remain authoritative for runtime and backend semantics.
Their statements assigning full CDR and correlation to v0.3 conflict with
PRD sections 5.3/5.4 and ROADMAP. This spec proposes an explicit follow-up
architecture decision, to be accepted during implementation review, assigning
those deliverables to M4 and retaining their MVP obligation. Until that
decision is accepted and the documents agree, M3 completion must not be
claimed. The implementation must update the affected statements together.

## Inputs and CLI Contract

Use a single mixed-domain source module and a versioned UTF-8 JSON bridge
configuration. Do not introduce proprietary Verilog-AMS bridge syntax.
Support these commands:

```sh
amsforge compile model.vams --bridges bridges.json --emit-ir model.ir.json
amsforge compile model.vams --bridges bridges.json --backend ngspice --output-dir build/model
amsforge simulate model.vams --bridges bridges.json --testbench model.cir --until-tick 4000000 --output-dir artifacts/model
```

`--bridges` selects the mixed-domain compilation/execution path. Simulation
requires a testbench, an explicit finite inclusive `--until-tick`, and a
positive configured physical tick period. Existing analog-only and event-only
commands preserve their contracts. Mixed source without explicit bridges
fails clearly. Mixed backend compilation emits validated IR, lowered analog
source, an inspectable deck template, and normalized backend configuration;
it does not claim successful execution.

The JSON configuration has `schema_version: "1.0"`, `module`, `bridges`,
`runtime`, and `backends.ngspice` sections. Reject unknown fields, duplicate
JSON keys, unsupported versions, and non-finite numeric values. Resolve
configuration diagnostics to its path and JSON pointer; retain module and
symbol spans from the source for semantic diagnostics.

Generic A2D records declare `id`, `target`, `channel`, `quantity: "voltage"`,
`threshold`, `hysteresis`, `edge_direction`, and `encoding: "binary"`.
Threshold and hysteresis use volts; hysteresis is nonnegative. Generic D2A
records declare `id`, `source`, `channel`, `quantity` (`voltage` or `current`),
`value_map` as numeric pairs, and `update: "ideal"`. M3.3 rejects other
encodings and transition profiles.

Runtime settings contain exact `tick_period_seconds` and
`event_time_tolerance_seconds`, plus positive DES dispatch and same-time
iteration limits. Exact times use integer numerator/positive denominator
objects; tick period must be positive and event tolerance nonnegative. Use
existing runtime defaults for omitted tolerance and limits.

The ngspice section maps A2D channel IDs to deck observation nodes and D2A
channel IDs to external source names/kinds. It also supplies exact positive
`max_step_seconds` and a positive wall timeout. Each bridge must have exactly
one matching backend endpoint, with no unused endpoints. Physical bridge
semantics reside in IR; node names, external-source identities, library
selection, maximum step, and ABI handling reside in the backend configuration.

## Supported Source and Ownership

Combine existing supported analog contributions and conditionals with existing
scalar event processes in one module. Electrical ports are available to the
analog partition; event variables remain module-local scalar integer/real
state. Do not extend event expressions with analog probes or analog expressions
with event-variable reads. Preserve existing supported-subset checks for each
partition and reject unsupported constructs before lowering.

A2D targets are mutable scalar integers owned exclusively by their bridge.
Source processes cannot initialize or assign them. D2A sources are mutable
numeric event variables; a bridge may read an A2D-owned variable for direct
feedback, as supported by M3.2. Bridge IDs are unique, A2D targets have one
owner, and D2A channels have one driver. Unknown symbols, mismatched types,
duplicate mapping keys, and illegal domain accesses fail explicitly.

The testbench owns circuit topology, stimulus, transient settings, and
external sources. Lowered analog source owns source-defined analog behavior.
The acceptance deck must load and instantiate the compiled analog model using
the established OpenVAF/OSDI contract. Missing model or endpoint connections
fail validation. There is no inferred bridge or automatic connection repair.

## IR and Component Boundaries

Introduce mixed-domain schema 1.8. Preserve readers, renderers, and behavior
for schemas 1.0 through 1.7. Schema 1.8 contains analog and event processes,
shared declarations with explicit domain ownership, and ordered typed bridge
records. IDs are unique and deterministic; source spans remain attached to
all source-derived nodes. Bridge records additionally retain configuration
path and JSON pointer provenance. No ngspice node or source names appear in
the backend-neutral IR.

A focused configuration reader performs structural validation. The mixed IR
builder performs source/configuration semantic validation. The IR validator
independently enforces the same ownership and reference rules on serialized
input. Canonical JSON is newline-terminated and deterministic.

Partition validated mixed IR into explicit analog and event views through
shared projection helpers. Both views preserve original IDs and spans; they
must not reconstruct source or reinterpret expressions. Adapt current builder,
lowerer, EventSession, and binding validation entry points to accept these
views without copying or weakening their validation logic. Keep frontend
semantics independent of the adapter.

A production mixed simulation runner compiles the analog projection with
OpenVAF, validates the supplied deck, creates the ngspice adapter, and invokes
the existing coordinator with the event projection and typed bindings. Close
the adapter on success and failure. CLI code handles routing and diagnostics;
configuration, orchestration, and artifact publication belong in focused
modules rather than expanding the CLI into a second runtime.

## Synchronization and Numerical Semantics

Use exact rational physical time and the existing inclusive horizon. Neither
domain may advance past the earliest known boundary. At each boundary:

1. Commit A2D notifications in binding order.
2. Drain DES active, NBA, and delta work using existing M2/M3 ordering.
3. Map and batch final changed D2A values.
4. Apply updates and reevaluate analog state at the same physical time.
5. Repeat until quiescent or the configured bound fails.

Preserve ADR-010 tolerance grouping and independent dispatch/iteration bounds.
Preserve ADR-011 sampled Schmitt crossings, ideal source updates, callback-time
normalization, and retained transient analysis. Threshold semantics become
explicit in generic bridge IR; their implementation still uses the accepted
ngspice sampler. Maximum step bounds sampling resolution, not event equality.
Analog solver tolerance and future waveform comparison tolerance remain
independent.

M3.3 supports the existing capacitor-state circuit subset. Reject UIC and
unsupported direct observed-voltage feedthrough. Narrow pulses between accepted
samples remain outside the crossing guarantee; document the resolution limit.
No new same-time analog solver capability is implied.

## Artifacts, Provenance, and Failure

Simulation publishes a new output directory only after all stages succeed.
Use the established staging and atomic publication contract, including
preservation of a destination created concurrently. Failure removes only the
invocation's staging files and never replaces an existing result.

Publish `model.ir.json`, `bridges.json` (normalized input configuration),
`model.va`, `model.osdi`, `model.cir` (template), `testbench.cir`,
`synchronization.ndjson`, `events.ndjson`, `assignments.ndjson`, `state.json`,
`manifest.json`, and captured OpenVAF/ngspice diagnostics. The state artifact
records exact final physical time and declaration values/initialization state.
The manifest records source, configuration, and deck hashes; horizon; numerical
settings; limits; schema versions; tool/library identity and digest; and
available pinned-container identity. Do not claim a waveform correlation
report. Binary model and tool logs are not byte-determinism acceptance targets.

Compile failures identify source spans and/or configuration pointers. Runtime
failures include stage, physical time, bridge IDs, iteration count, and source
context when available. Fail on unmapped values, non-finite state, invalid
decks/endpoints, unavailable tools/libraries, solver failure, timeout, DES
limits, and cross-domain non-convergence. Never substitute a fake backend or
silently approximate an unsupported construct.

## Tests and Acceptance

Inspect existing construct, IR, CLI, runtime, and backend tests before code
changes. Add tests before the intended semantics and run focused suites plus
the practical regression suite under the repository workflow.

Cover configuration parsing, schema compatibility, canonical round trips,
source/configuration provenance, illegal ownership and domain references,
backend endpoint matching, partition correctness, and unchanged existing CLI
routes. Test atomic publication and cleanup for compilation and every execution
stage, including a concurrent destination.

A committed mixed-domain RC fixture must contain executable source-defined
analog behavior and event reactions. It must demonstrate a real crossing,
DES reaction, a mapped D2A change, altered capacitor trajectory, and completion
at the configured horizon through the production CLI.

Use deterministic adapters to test event-before-crossing,
crossing-before-event, simultaneous boundaries, blocking/NBA ordering,
repeated same-time updates, and bounded zero-time oscillation. The ngspice
fixture cannot establish direct-feedthrough same-time solver support.

Run the CLI fixture twice in each pinned Docker and Podman environment on a
clean committed revision. Require byte-identical IR, synchronization, event,
assignment, and state artifacts within each launcher. Compare corresponding
results across launchers when the tool/image identity is identical. Record
execution identities and test evidence; skips are not acceptance passes.

M3 is complete only when the end-to-end fixture and synchronization/failure
cases pass, existing routes remain compatible, documentation agrees on scope,
and no generated build artifacts are committed. Passing M3 does not complete
the CDR or MVP requirements.

## Documentation and Planning Handoff

Update README, PRD, ARCHITECTURE, DECISIONS, ROADMAP, VERILOG_AMS_SUBSET,
AMS_IR_SPEC, COSIM_PROTOCOL, and container instructions for the new public
contracts. Document bridge JSON fields, CLI examples, artifact names, sampled
crossing limitations, and the retained M4 CDR/correlation obligations.

After written-spec approval, use writing-plans to order configuration and IR,
partition/lowering integration, production runner and CLI, tests/fixtures,
documentation alignment, and pinned acceptance evidence. The written plan
must then be reviewed and its execution method selected before implementation.
