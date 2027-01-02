# M3.3 Mixed-Signal Configuration

M3.3 compiles one source module containing supported analog contributions and
scalar event processes. Explicit bridges are compiler inputs; no proprietary
Verilog-AMS bridge syntax or implicit domain conversion is introduced.

```sh
amsforge compile model.vams --bridges bridges.json --emit-ir model.ir.json
amsforge compile model.vams --bridges bridges.json --backend ngspice --output-dir build/model
amsforge simulate model.vams --bridges bridges.json --testbench model.cir --until-tick 4000000 --output-dir artifacts/model
```

Simulation requires a new output directory, a testbench, and an inclusive
nonnegative decimal tick horizon. Event-only and analog-only commands retain
their existing contracts. `analyze` retains its existing recognition scope;
configuration-aware semantic checks run through mixed compilation.

## Configuration Format

The complete runnable example is
`tests/integration/fixtures/mixed_rc_feedback.bridges.json`. JSON is UTF-8,
versioned with `schema_version: "1.0"`, and has these required top-level fields:

| Field | Meaning |
| --- | --- |
| `module` | Exact source module name. |
| `bridges.a2d` | Ordered binary voltage observation bridges. |
| `bridges.d2a` | Ordered ideal voltage/current excitation bridges. |
| `runtime` | Tick period, event grouping tolerance, and limits. |
| `backends.ngspice` | Observation nodes, external sources, and solver step/timeout. |

Every A2D record requires `id`, `target`, `channel`, `quantity: "voltage"`,
finite `threshold`, nonnegative finite `hysteresis`, `edge_direction` (`rising`,
`falling`, `both`), and `encoding: "binary"`. Voltages are in volts. Initial
state is 1 at or above the center threshold, otherwise 0. With hysteresis,
trips occur at center plus/minus half the width. Disabled directions update
the comparator's internal state without emitting a notification.

Every D2A record requires `id`, `source`, `channel`, `quantity` (`voltage` or
`current`), `value_map` (an array of finite numeric input/output pairs), and
`update: "ideal"`. Values are volts or amperes according to quantity. Missing
runtime map entries fail; they are never interpolated. Bridge IDs and logical A2D channels are unique; distinct logical channels
may observe the same physical node. A2D targets have one owner and D2A channels have one driver. A2D targets must be
mutable integers with no source initializer or process writer. D2A sources are
mutable numeric event variables, including an A2D target for direct feedback.

`runtime.tick_period_seconds` is required and positive. Exact time values
are objects with integer `numerator` and positive integer `denominator`.
`event_time_tolerance_seconds` defaults to zero and must be nonnegative.
`max_same_time_iterations` defaults to 100; `max_events_per_time` defaults to
10000; both must be positive integers. Booleans are not numeric integers.

`backends.ngspice.a2d` records require `channel` and `node`.
`backends.ngspice.d2a` records require `channel`, `source_name`, and
`source_kind` (`voltage` or `current`, matching quantity). Endpoints must match
bridge channels exactly, without unused or duplicate entries. External source
names are unique ignoring case. The backend requires positive exact
`max_step_seconds` and positive finite `wall_timeout_seconds`.

Unknown fields, duplicate JSON keys, invalid versions, non-finite values,
unsupported profiles, and unresolved references fail with source or JSON
pointer context. Event expressions cannot probe analog nodes; analog
expressions cannot read mutable event state. Numeric parameters may be shared.

## Deck and Backend Requirements

The deck must declare `pre_osdi model.osdi`, `.model af_instance af_model`, and
an `N1` instance matching the generated model's port count. The runner loads
OSDI through the shared library before circuit initialization; the deck's
`pre_osdi` declaration is a binding contract rather than a circuit card.
Use explicit DC-initialized `EXTERNAL` voltage/current sources and one finite
`.tran` analysis covering the run. The DC value is the source value until the first
D2A update; it is not an offset added to D2A values. Includes, library file dependencies, user
control sections, and unsupported file-backed stimuli are rejected.

The pinned ngspice-44.2 shared library supports OpenVAF models through its
`osdi` API command. The adapter loads a temporary safe-path symlink to the
compiled model before initializing the retained transient. This avoids ngspice
retaining quotation marks in model paths and supports staged paths with spaces.
The deck's `pre_osdi model.osdi` declaration is validated separately. No
additional simulator build is required. Set `NGSPICE_SHARED_LIBRARY` or
`AMSFORGE_NGSPICE_SHARED_LIBRARY` to select an explicit host library file.

Crossings are the first accepted samples satisfying a trip inequality.
Maximum step bounds sample spacing, not continuous crossing accuracy or pulse
detection. Ideal D2A updates support capacitor-state circuits; UIC and direct
observed-voltage feedthrough remain unsupported. Event grouping, solver
accuracy, and future waveform comparison tolerances are distinct.

## Output and Failure

Backend compile emits `model.ir.json`, `model.va`, `model.cir` (template), and
normalized `bridges.json`. It does not compile OpenVAF or claim a completed run.
Simulation additionally emits `model.osdi`, copied `testbench.cir`,
`synchronization.ndjson`, `events.ndjson`, `assignments.ndjson`, `state.json`,
`manifest.json`, and `openvaf.stdout`, `openvaf.stderr`, `ngspice.stdout`, and
`ngspice.stderr`. Shared-library messages retain stdout/stderr prefixes in
`ngspice.stdout`; `ngspice.stderr` is empty when there is no separately captured
stream. State records exact final time, values, and initialization flags.

The manifest records source/configuration/deck hashes, runtime numerical
settings and limits, schema versions, tool versions, library path/digest, and
available container identity. Canonical semantic artifacts are deterministic;
binary models and diagnostic logs are not byte-identity acceptance targets.
Output publication is atomic without replacement. Invalid input, failed tools,
solver failures, timeout, unmapped values, and non-convergent zero-time loops
publish no success directory. Library load failures never fall back to a test
adapter. Full CDR and correlation remain M4 requirements.

## Held real-voltage observations (configuration 1.1)

Configuration `1.1` retains the `1.0` fields and requires two additional
arrays: `bridges.sampled_real` and `backends.ngspice.sampled_real`. Empty arrays
are allowed. A semantic observation record has exactly:

```json
{"id":"control","target":"top.vco.control_sample","channel":"control",
 "quantity":"voltage","encoding":"real","sample":"arrival_snapshot"}
```

Its backend endpoint has exactly `channel` and `node`, for example
`{"channel":"control","node":"cp_out"}`. Every channel needs one endpoint.
Bridge IDs, external targets, and observation channels cannot conflict across
binary and real observations. A sampled target must be a mutable real with
no source initializer or writer. It cannot be an event trigger operand.

Projects resolve qualified target identities through elaboration. Schema
1.10 IR records these observations with bridge direction `sampled_real`.
The coordinator requires adapter `configure_samples` and `sample_at`
capabilities only when observation bindings are present. Configuration 1.0
and adapters without these methods retain their existing contract.

## Explicit CDR observation topologies

An ngspice A2D endpoint may specify `observation` as `capacitor_state`
(the existing default), `ideal_source`, or `model_output`. The ideal-source
mode requires a flat, self-contained deck proving one configured EXTERNAL
voltage source fixes the observed node relative to ground. Parallel voltage
or dependent drivers, non-ground references, unbound sources, and unknown
attached elements fail validation. A generated N1 input is admitted only
when source-derived contribution analysis proves it undriven by the model.

Model-output mode requires source-derived proof of a single-ended voltage
contribution to the bound N1 port. An unproven output or parallel voltage
driver fails. Threshold transitions still come from accepted native callback
values. A source update uses its committed voltage for ideal-source same-time
reevaluation, rather than a stale solver sample.

The optional runtime boolean `settle_d2a_before_a2d` defaults to false. When
true, DES work already due at an analog arrival runs first, then D2A updates
and same-time input observation settle before arrival A2D levels are committed
as a batch. This provides the frozen CDR's data-before-clock tie ordering.
Existing delta, dispatch, and same-time limits remain active.

The optional runtime boolean `cdr_observations` selects the frozen `cdr_top`
4096 UI observation contract (1 ns UI, 4.096 us horizon). Other modules or
horizons fail explicitly. It requests actual physical stops at all 4097 grid
times and stages `cdr-grid-raw.ndjson`, `cdr-events.ndjson`, and
`cdr-vctrl.ndjson`. Named events include source/instance origins and explicit
source initializers. Missing endpoints, nonfinite voltages, corrupt aliases,
duplicate clock levels, or missing recovered-data decisions prevent publication.
Manifest hashes cover the validated named artifacts. This mode does no golden
comparison. Physical CDR acceptance is currently blocked by the native VCO
capability failure described in `acceptance/cdr-source-execution.md`.

## Explicit ngspice solver precision

Project mixed-domain `simulate` accepts `--solver-profile FILE` with
`--project`, `--bridges`, and `--testbench`. The profile is strict JSON schema
1.0 with exactly `schema_version`, `backend: "ngspice"`, and `options` containing
`reltol`, `abstol`, and `vntol`. RELTOL is dimensionless and strictly between
zero and one; ABSTOL (amperes) and VNTOL (volts) must be positive finite numbers.
Duplicate keys, additional options, nonfinite values, and numeric strings fail.

The profile owns all three tolerances; a testbench that also defines one,
including an abbreviation or continuation, fails before native tools start.
Original testbench and profile bytes are preserved. The adapter reads current
native options after the accepted time-zero pause and requires them to match.
Saved artifacts are `inputs/solver-profile.json`, `ngspice-runtime.cir`, and
`ngspice-solver-options.txt`, bound by manifest `ngspice_solver` SHA-256 records.
Unprofiled calls retain existing execution settings. Invalid CLI combinations
return 2; project input, tool, or audit failures return 1 without publishing
a successful run directory.

## Source cross endpoints (configuration 1.1)

Optional `backends.ngspice.cross` is an array of exact endpoint records:

```json
{"target":"top.clk","node":"clk","observation":"model_output"}
```

Every canonical source cross node requires exactly one endpoint. Qualified
connected aliases resolve to the same canonical identity; duplicate aliases or
unused/missing endpoints are refused. `model_output` is a claim requiring an
actual voltage contribution and matching concrete OSDI port connection. A label
alone is insufficient. No capacitor or ideal-source cross endpoint is supported.
The existing configuration 1.1 sampled-real arrays remain required, including
empty arrays. Source cross runs require zero event-time tolerance and
arrival-first synchronization. Native source endpoints and A2D jointly use at
most 64 slots; duplicate source endpoint fanout shares one native slot.

For D2A feedback, source monitor outputs must be proven free of instantaneous
algebraic input dependence. Backend dependency analysis follows scalar and
voltage assignments and branch controls, treating `idtmod` output as held state.
Unproven electrical inputs, current probes, and derivatives outside that state
barrier are conservatively refused before tool loading. This can reject safe
models whose independence would require additional topology/state proof; it
does not add analog reevaluation or infer an approximate event.

## Vector signals

A bridge connects one bit. Name it as in the source, for example `"target": "code[3]"` or, inside an
instance, `"source": "top.gate.code[0]"`. Every bit needs its own bridge, channel and endpoint. A
vector that drives D2A bridges needs an initial value, such as `logic [4:0] code = 0;`.
