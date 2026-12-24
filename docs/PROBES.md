# Probe selection and identity

M6.1 provides passive signal discovery, deterministic selection, static adapter
capability checks, saved plans, and explicit approval of material plan changes.
M6.2 adds recording, bounded streaming, timing and initialization records, and CSV/FST
export. A valid plan declares an existing observation primitive;
it does not qualify a native simulation or capture a waveform.

## Project CLI

The initial CLI requires the existing project JSON input. Single-source probing
is not supported. Use the same explicit bridge configuration and native deck as
the project's supported mixed-signal flow when analog bindings are needed.

```sh
amsforge probe list --project project.json --format json
amsforge probe validate --project project.json --config probes.yaml \
  --bridges bridges.json --testbench testbench.cir --format json --output plan.json
```

`list` accepts `--bridges`, `--testbench`, and `--output` too. An unbound mixed
project can be listed through analysis-only IR; listing does not establish
observability. `validate` requires all participants of each selected operation
to provide unique static bindings. Event-only selections need no native deck.
Neither command starts event execution, native simulation, or compiler processes.

The exit codes are 0 for success, 1 for execution/file I/O failure, 2 for invalid
input or validation failure (including argparse usage), and 3 for approval
required. Text is the default; `--format json` emits a typed result artifact on
stdout. `--output` always writes JSON, regardless of stdout format. Output parents
must already exist. Publication uses a private sibling temporary and atomic
no-replace hard link: existing files and symlinks are refused, concurrent winners
remain untouched, and failure removes only the invocation's temporary file.

## Configuration and selectors

JSON and safe YAML use the same strict schema, version `1.0`:

```yaml
schema_version: "1.0"
probes:
  - select: top.pll.vctrl
    operation: voltage
  - select: top.**.lock
    operation: event_value
```

Each request contains only `select` and `operation`, both nonempty strings.
Missing/unknown fields, duplicate mapping keys, wrong types, empty probe arrays,
unsafe YAML tags, recursive aliases, nonfinite numbers, unsupported versions,
and unavailable operations fail explicitly. Use `list` for inventory-only work.
Configuration locations are retained for diagnostics where the input parser can
recover them. Equivalent YAML and JSON have identical semantic fingerprints.

Dotted paths match hierarchy segments. `*` matches one whole segment; `**`
matches zero or more. Partial globs, character classes, expressions, and branch
currents are unsupported. Unknown exact paths report `PROBE_NOT_FOUND`;
zero-match globs report `PROBE_NO_MATCH`.

Verilog escaped identifiers begin with a backslash and require terminating
whitespace. Dots and stars within them are literal: the YAML single-quoted
selector `'top.\node.with*stars '` addresses one literal leaf segment. After the
terminator, only a dot or end is accepted. JSON needs the backslash escaped.
Selector syntax does not extend the compiler's supported source-language subset.

## Inventory and operations

Inventory entries expose immutable public paths, aliases, source spans, port
views/directions, kind, backend-neutral metadata, and IDs. Electrical aliases
connected by elaboration share an entity; event aliases share one only when they
share a proven state slot. Ports are views of entities. The canonical display
path is the minimum public path; identity uses the elaborator's original
connectivity representative and declaration name, never generated `af_sN`
names. IDs use `sig_` plus a full domain-separated SHA-256 digest. Source file
locations are diagnostic metadata. IDs reproduce for equivalent elaboration;
cross-design persistence after connectivity changes is not promised.

| Kind | Core operation | Required roles |
| --- | --- | --- |
| `electrical_node` | `voltage` | analog |
| `event_variable` | `event_value` | event |
| `bridge_signal` | `bridge_value` | analog and event |

Bridge public paths are `(top_module, explicit_bridge_id)`. A path collision
with another entity fails rather than choosing an ambiguous target. Bridge
relations remain distinct from their endpoints. `bridge_value` means a value
transferred at the declared commit boundary, not continuous analog sampling.

The event adapter declares supported scalar state slots without constructing a
runtime session. The ngspice adapter reuses existing proven capacitor-state and
model input/output observation mappings plus explicit bridge endpoints. Hidden
internal electrical nodes, missing native decks, incomplete bindings, and
unsupported operations fail even when an inventory path exists. Native vector
names and access details stay inside the adapter. Static capability evidence is
separate from runtime/numerical qualification.

Bridge endpoint names alone do not establish capability. State observations need
proven model derivative storage or an explicit capacitor without direct external
source feedthrough; model-output and ideal-source observations require their
declared topology proof. D2A requires a unique source of the declared kind with
an explicit finite DC initial value and `EXTERNAL` binding. Bridge topology proof
uses flat, self-contained decks; include/subcircuit/conditional/control expansion
is unsupported. Invalid analog bindings affect only requests requiring analog
participation. Native destination identity is hashed into opaque binding keys,
so remapping remains visible to approval classification without exposing names.

Requests deduplicate by `(signal_id, operation)` while retaining matched aliases
and selection provenance. Independent errors are aggregated deterministically.
The operation registry is built and frozen before validation; registration order
does not alter its fingerprint. Additional registrations specify applicable
kinds, required roles, and mandatory parameters, and never imply recording
support. Mandatory parameters are not supplied by schema `1.0` requests.

## Python API

```python
from pathlib import Path
from amsforge.project import load_project
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir
from amsforge.probes import (
    ProbeContext, ProbeConfig, ProbeRequest, get_signal_inventory,
    build_probe_environment, standard_operations, validate_probes,
)

design = elaborate_project(load_project(Path("event-project.json")))
context = ProbeContext(design, build_project_ir(design))
inventory = get_signal_inventory(context)
result = validate_probes(
    context, ProbeConfig((ProbeRequest("top.lock", "event_value"),)),
    registry=standard_operations(),
    environment=build_probe_environment(context, deck_bytes=None),
)
```

For mixed designs pass the same parsed bridge configuration to `build_project_ir`
and `ProbeContext`, and captured deck bytes to `build_probe_environment`.
Inventory is lazy and cached only in its frozen context; new elaboration or
bridge inputs require a new context. No global mutable registry/cache is used.

`ProbeRequest` also accepts `HierarchicalSelector` containing an immutable tuple
of `Identifier`, `EscapedIdentifier`, `WildcardSingle`, or `WildcardRecursive`.
String and typed selectors normalize identically. `parse_probe_config` accepts
bytes with explicit `format="json"` or `"yaml"` and a required `source_path`.
Ordinary invalid configuration/selection returns structured diagnostics; I/O
and internal failures can raise at the Python boundary.

`render_probe_artifact` and `read_probe_artifact` serialize immutable records;
the reader requires an explicit `artifact_kind`: `inventory`, `validated-plan`,
`pending-plan`, `approval-record`, or `result`. JSON includes `_type` record
discriminators, arrays for tuples, and `schema_version`. Inventory major version
1 accepts compatible optional metadata additions. Configuration, plans, approval
records, and results are strict `1.0` records: duplicate/unknown fields, wrong
types, unknown versions, inconsistent hashes, and contradictory states fail.

## Saved plans and explicit approval

Results have `valid`, `invalid`, or `approval_required` status. Only `valid`
contains `probe_plan`. A pending candidate is a separate, non-executable record;
validation errors take precedence and discard executable plans. Saving an invalid
or pending result never turns it into a validated plan.

Saved plans bind normalized selectors, resolved entities/operations, aliases,
logical backend bindings, capability results, and elaboration/backend/registry
fingerprints. Typed canonical JSON excludes formatting, request order,
duplicates, equivalent selector spelling, and source locations from semantic
hashes. It includes specialized parameter values, kinds, connectivity, port
directions, bridge mappings, and adapter binding evidence. Integers/reals are
tagged distinctly; finite reals use hexadecimal float strings with zero signs
normalized. Hash input has no trailing newline; artifact output does.

`check_probe_plan` re-resolves stored selectors and reruns current capabilities.
It checks reconstructed content even when stored fingerprints claim the current
environment. `revalidate_probe_plan` also accepts a new configuration. Equivalent
policy, entities, operations, and bindings return a fresh valid plan with
`revalidated=True`. Old plans are never overwritten silently. Normalization
version changes trigger fresh validation; no cross-version reuse contract exists.

Added/removed entities, changed operations/bindings, or changed canonical selector
policy require whole-diff approval. A glob and enumerated exact requests remain
different policies even when today's selected set is identical. Reordering,
duplicate removal, and equivalent spelling do not require approval.

```sh
amsforge probe validate --project project.json --config probes.yaml \
  --previous-plan plan.json --format json --output pending.json
# Inspect the complete pending diff and copy its approval token.
amsforge probe approve --plan pending.json --token TOKEN --output approval.json
amsforge probe validate --project project.json --config probes.yaml \
  --previous-plan plan.json --approval approval.json --output accepted.json
```

Include the same `--bridges` and `--testbench` arguments on both mixed validation
invocations. `--approval` may repeat and requires `--previous-plan`. The saved
input can be a typed plan or a result containing the required plan state.

Python uses `approval_token`, `accept_probe_change(pending, token=...)`, and
`apply_probe_approval`. Before use against a current design, call
`check_probe_plan` with current context, registry, environment, and optional
approval records. Tokens bind previous/candidate semantic content, the full diff,
and current fingerprints. Explicit token submission or an identical accepted
record is required. Changed or stale content fails. Records are separate artifacts
with integrity digests; hashes detect inconsistency, not approver identity or
malicious replacement. Authentication and partial approval are outside M6.1.

## Qualification boundary

Construct-level probe tests cover identities, selector syntax, strict inputs,
capabilities, reproducible hashes, artifact integrity, approval, atomic outputs,
and unchanged event snapshots/traces. Existing frontend, IR, bridge, runtime,
CLI, and broader regression suites remain applicable. CDR CI selection remains
excluded by ADR-028. Release-grade native/container gates require their pinned
environments; skipped tests provide no qualification evidence. Waveform capture,
export and numerical comparisons have separate M6.2 qualification gates.

## M6.2 recording and export

Capture uses supported event-only or mixed project simulation. Supply both a
saved validated M6.1 plan and a strict JSON/YAML recording policy. The plan is
revalidated against captured project, bridge and deck bytes before execution.
Single-source and analog-only project recording are unsupported.

```yaml
schema_version: "1.0"
accepted_analog_samples: true
requested_times: ["0", "0.0000000001", "0.0000000005"]
```

Times are nonnegative finite decimal strings in seconds, stored as exact reduced
rationals. The mutually exclusive `requested_grid` object has `start`, `step`,
and `stop` decimal strings. Its positive-step grid is lazy and inclusive when
stop lies on the grid. Requests must increase and remain within the horizon.
Event-only recording requires false accepted acquisition and no analog requests.
Voltage selections require an acquisition mode. Unknown fields and duplicate keys
fail explicitly.

```sh
amsforge simulate --project project.json --probe-plan plan.json \
  --recording-policy recording.yaml --until-tick 500000 --output-dir run
amsforge probe export --run run --format csv --output-dir csv
amsforge probe export --run event-run --format fst \
  --tick-period 0.000000001 --output-dir fst
```

The authoritative pair is `probe-recording.json` and deterministic gzip
`probe-observations.ndjson.gz`, with digests in the run manifest. Metadata includes
signal identities, aliases, source spans, plan, policy, input/tool provenance and
acquisition counts. The streaming reader validates schema, hashes, sequences,
types and completeness. Initial event state appears once per selected signal;
uninitialized values have `initialized: false` and null. Every committed write,
including unchanged values, retains available tick, delta, phase and source order.
Bridge records represent actual transfer boundaries. Analog records distinguish
accepted raw callbacks from requested post-settle snapshots and retain native
floating-point time as hexadecimal separately from exact requested time. No
interpolation, source phase or delta is invented for analog data.

CSV preserves all selected observations in long form with exact time fields and
references. FST defaults to all recorded `event_value` signals. Every selected
signal must have integer type and contain only initialized 0/1 or initial unknown
`x`; incompatible selections fail. Hierarchy aliases share native handles. Its
`final-value-per-physical-time` projection retains the final value per signal at
each physical time; raw recordings preserve all same-time writes. No rounding or
artificial delta-time offsets occur. Mixed runs use their recorded tick period
and reject overrides; event-only runs require an explicit positive exact period.
Effective times must be globally nondecreasing and exactly fit a signed-byte
decimal timescale exponent and unsigned 64-bit timestamps. Native binary crossing
times may exceed those limits; use CSV when rejected. Real events, voltages and
nonbinary integers fail FST preflight rather than being coerced.

Isolated pinned libfst helpers write FST directly and an independent native
reader checks the output. Installed helper/library/license digests and compression
profile appear in `export.json`. No intermediate VCD is generated. Exports publish
atomically into new directories; existing destinations and symlinks are refused,
and failures remove staging. Legacy runs without the authoritative pair fail;
observations are not reconstructed from traces. Records are limited to 1 MiB,
metadata to 16 MiB. Writer finalization and native readback each have a 120-second
deadline.

Requested times add solver stops and capture after same-time DES/bridge settling,
including time zero and the horizon. Legacy callbacks retain pre-settle behavior.
Requested model-input or voltage-dependent model-output capture with D2A
feedthrough is conservatively rejected because same-time algebraic re-solving is
unqualified. Explicit interpolation decks and missing time-zero evidence fail.
Compiler subset checks and bridge semantics remain authoritative. See
[M6.2 acceptance](acceptance/m62-recording-export.md) for executed evidence and
limitations. M6.3 adds offline inspection as described below.

## M6.3 offline inspection

Inspect one completed M6.2 recording without rerunning simulation:

```sh
amsforge probe inspect --run run
amsforge probe inspect --run event-run --signal top.counter \
  --from-tick 10 --to-tick 20 --format json --output inspection.json --all
amsforge probe inspect --run event-run --tick-period 0.000000001 \
  --from 0 --to 0.00000002 --format json
```

Text is the default. JSON schema `1.0` contains the query, selected recorded
signals, original policy and provenance, consumed input hashes, evidence
availability and binding status, counts, and an ordered `timeline`. Each row
retains the complete observation, exact coordinate and its basis, available
scheduler metadata, capture order, assignment/bridge evidence, and available
source statement location. Uninitialized values remain null; unchanged writes
and same-time active/NBA/delta activity are preserved.

Repeat `--signal` for exact saved IDs, canonical paths or aliases. No selector
means all recorded signals. Duplicate selectors collapse; unknown or ambiguous
names fail. Dotted spellings that hide distinct path segments require a signal
ID. Selection does not introduce unrecorded signals.

Bounds are inclusive. Event-only runs use ticks unless a positive exact
`--tick-period` enables seconds. `--from-tick`/`--to-tick` are event-only and
cannot be combined with seconds bounds. Mixed runs use their saved time base
and reject tick bounds and period overrides. Seconds bounds are exact finite
nonnegative decimal strings. Requested analog snapshots use their requested
coordinate while retaining actual native hexadecimal time separately. Accepted
analog samples use the exact rational value of native binary time. Inspection
adds no tolerance, interpolation, filled values or artificial delta offsets.

Rows sort by exact coordinate then recorded observation sequence. Equal-time
capture order does not establish cross-domain causality. Delta and phase remain
attached to event rows; no such fields are invented for analog observations.
A range beginning between changes does not receive a synthetic starting value.

The default display limit is 200 rows. Use positive `--limit N` or `--all`.
`matched_count` counts rows matching signal/range filters; `displayed_count` and
`truncated` describe output limiting. A valid empty range succeeds. All consumed
input is still validated, including hidden rows and unselected signals.

The authoritative recording pair is required. Saved `assignments.ndjson`,
`synchronization.ndjson`, `model.ir.json`, `origin-map.json`, and `manifest.json`
enrich evidence when present. Missing optional evidence is `unavailable`;
insufficient explicit linkage is `unresolved`. Assignment matching uses the
recorded global commit sequence under `passive-commit-v1`, with shared identity,
value and time checks. Saved origin/IR records permit target checks without
opening original source paths. Saved origin records must be well formed and
agree with saved IR when both are present. Tick and physical-time records cannot
be substituted for each other, even if their numeric values coincide. Bridge
matching uses ID, direction, exact time,
iteration and typed value. Multiple compatible candidates are `ambiguous`, not
silently resolved by row number. Candidate references retain artifact digest,
zero-based record index and one-based line number. Initial/analog rows have
`not_applicable` assignment and bridge evidence.

Present malformed or contradictory evidence fails. Native observation IDs and
source scheduler fields retain their own provenance; legacy assignment traces
do not independently attest phase or insertion sequence. Historical runs do
not uniformly hash-bind supplemental evidence. Such content is labeled
`content_checked` with historical binding `unavailable`; hashes are consistency
checks, not authentication. Inspection neither consumes `events.ndjson` nor
claims an inferred dispatch-to-assignment relation.

Inspection snapshots inputs, validates full streams, indexes/sorts on disk, and
spools output before delivery. Writable temporary storage proportional to the
consumed recording/evidence is required; row memory is bounded independently of
run length and same-time group size. Original inputs are rechecked for observed
changes before delivery. Metadata limits remain 16 MiB and individual trace
records 1 MiB. Symlink and non-regular artifacts are refused.

`--output FILE` requires a new destination and existing parent and publishes
atomically without replacing another writer's file. Otherwise the completed
spool goes to stdout. Input failures emit no result bytes; a broken output pipe
can leave transport-level partial bytes. Exit 0 means successful inspection,
including empty or explicitly incomplete evidence; exit 2 means invalid,
unsupported or inconsistent input; exit 1 means operational failure.

Legacy runs without the recording pair and FST/CSV-only inputs cannot be
reconstructed. Two-run comparison, plots, HTML/GUI output and a public Python
inspection API remain future work. See [M6.3 acceptance](acceptance/m63-offline-inspection.md)
for qualification status and executed checks.

## Optional Rust event engine

Saved manifests and recording provenance record the actual event engine when the optional
Rust core was selected. Public trace bytes match the Python reference per route; see
[M7.3 acceptance](acceptance/m73-rust-event-core.md).

M7.4 candidate live execution uses private protocol 3. Offline inspection accepts
saved protocol 2 and 3 identities without importing a native extension. Matching
Python/Rust events, assignments, state and gzip observations were checked across
all official trials; installed CSV/FST export also passes. These correctness
results do not override the [M7.4 performance no-go](acceptance/m74-rust-event-parity.md)
or extend ADR-030's qualified scope.
