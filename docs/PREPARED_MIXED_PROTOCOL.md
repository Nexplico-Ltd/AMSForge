# Prepared Mixed Execution Protocol

Status: Schema 1.0 contract under the owner-approved native worker migration.
The strict metadata codec and shared preparation are connected to the explicit
project-mixed `--cosim-backend python|rust-hybrid|rust-native` selector. All
three explicit workers consume the same prepared bundle and the parent binds
their reported backend and build identity before publication. The standalone
native worker connects owned assets, OpenVAF, the typed coordinator, direct
ngspice execution, recording, solver/source-cross evidence, private result
sealing and terminal records. This remains experimental: full physical
CDR/CP-PLL qualification, installed Python-independence gates and the frozen
performance comparison remain pending. Mixed defaults are unchanged.
Native instrumented/profiled requests are captured around the supervised
process-group run in the Python parent; Rust execution remains outside Python
profile frames and is represented by inclusive supervisor timing and process
resource evidence.


## Ownership

The parent captures source/configuration bytes, elaborates and lowers once,
prepares bindings and passive recording, and writes the immutable bundle. Both
reference and native workers consume the same semantic inputs. Runtime solver
readback, observed capability and output integrity are produced by the actual
worker. The shared parent independently checks results and owns publication.
A manifest seed is not runtime evidence. No compiler or solver semantics are
provided by an LLM or inferred from paths.

## Descriptor and captured assets

The root descriptor is `prepared.json`, UTF-8 JSON, at most 16 MiB. It has exactly
`schema_version` (`1.0`), `kind` (`amsforge-prepared-mixed`), `nonce` (nonempty text),
`assets` and `prepared`. Duplicate object keys, nonfinite numbers (including
exponent overflow), unknown fields/versions and invalid Unicode fail explicitly.
JSON boolean is never an integer. Canonical writers sort keys, omit whitespace,
preserve Unicode, and append one newline; readers accept equivalent key order.

`assets` maps safe relative POSIX filenames to records with exactly `sha256`
(lowercase 64 hex digits), `size` (nonnegative exact integer), `role`,
`logical_path`, `resolved_path`. Asset filenames cannot contain an empty, dot,
parent, backslash or NUL component. Never normalize an invalid name into a valid
one. Logical captured path spellings, including `./` and Unicode, are retained
separately from absolute resolved identities. Source/project identities require
paths. Auxiliary input bytes captured without an original path retain null for
both path fields; never fabricate a filename. Generated assets also have null
logical and resolved paths. Input roles are `source` (one or more), `project`, `bridges`,
`deck` (exactly one each), and optional single `policy`, `solver`, `probe-plan`,
`recording-policy`. Plan and recording policy must occur together. Generated
assets use role `prepared`.

Filesystem readers additionally reject symlinks (including directory components),
unlisted files, changed sizes/digests and unsupported file types. They own
validated bytes before loading/compiling; opening a validated path again must not
allow asset replacement. Original source paths are identity data, not instructions
to reopen files. Stream file hashes under the whole-job deadline; there is no new
aggregate source-size cap. These filesystem obligations are separate from the
metadata-only `parse_descriptor` function.

## Prepared references and complete payload inventory

`prepared` has exactly these references. Each nonnull value names a generated
asset. Distinct semantic arrays retain their source/configuration order.

| Reference | Payload and source of truth |
| --- | --- |
| `module_ir` | Canonical complete AMS-IR; existing strict codec and supported schema |
| `event_ir` | Canonical event partition, including source spans and declarations |
| `physical_program` | Eligibility envelope and existing physical lowered program |
| `source_spans` | Ordered physical-program span table with exact IR source-position shape |
| `resolved_bridges` | Canonical resolved bridge configuration with original identities |
| `backend` | ngspice adapter configuration and actual-input requirements below |
| `runtime` | Exact co-simulation policy and ordered bridge/coordinator bindings below |
| `recording` | Prepared passive recording below, or null if unrequested |
| `manifest_seed` | Input/toolchain/environment identity and static provenance only |
| `artifacts` | Ordered output name -> captured/generated asset map, including model.va/model.cir/model.ir.json/origin-map.json and original input captures |
| `observations` | CDR/source-cross/observation specification below |

A nonnull `recording` reference requires both captured probe inputs, and vice
versa. Do not create a partial recording by omitting one original input.

The physical-program envelope has exactly `schema_version` (`1.0`), `status`,
`program`, `diagnostics`. Supported status has the existing lowered physical
program and empty diagnostics. Unsupported status has null program and a nonempty
array of source-located diagnostics (`category`, `message`, `span`). Unsupported
native lowering does not narrow Python eligibility: the reference can execute
validated event IR; native execution refuses before OpenVAF/ngspice. Performance
cells require equivalent supported eligibility for every arm.

The manifest seed is an envelope with exactly `manifest` (static provenance) and
`job` (`top`, `manifest_path`, `output`, ordered source-asset references in
`sources`, optional `measurement_request`). It carries no worker backend choice;
reference dispatch chooses its engine separately. Runtime payload `until_tick`
is a canonical nonnegative hexadecimal string. Shared worker benchmark arms can
reuse a byte-identical bundle, including nonce; complete CLI jobs retain fresh
nonces/output destinations and compare identical semantic inputs instead.

Only static lowering outputs and captured `inputs/` evidence may be prepared
artifacts. A bundle cannot inject a compiled model, state, trace or other runtime
result. The reader compares runtime policy with captured configuration, event
partition/bindings with validated IR, and declared capabilities with actual needs.

### Exact value conventions

Physical seconds use reduced nonnegative rational hexadecimal numerator and
positive denominator strings, as in the existing physical wire contract. Leading
zeros, uppercase, unreduced values, numeric tokens, booleans and zero denominator
are invalid. Native event coordinates, sequences and identifiers remain arbitrary
precision. Scalar values use the existing tagged integer/binary64 wire form;
finite values and signed-zero bits survive. Raw canonical module/artifact JSON
may be copied by native code without interpreting its decimal numbers.

Every source span has `path`, `start`, `end`; each position has `offset`, `line`,
`column` under the existing IR validation rules. Span indices must resolve and
point to the corresponding captured source identity.

### Backend payload

The canonical backend record contains all `NgspiceCosimConfig` fields:
`a2d`, `d2a`, `max_step_seconds`, `wall_timeout_seconds`, `library_path`,
`sampled_real`, `capacitor_state_nodes`, `model_output_nodes`, `model_input_nodes`,
`solver_precision`, `cross`. Paths are recorded identities/resolution policy,
not permission to load an unchecked library. Prepared runtime deck inputs and
original deck are both inventoried artifacts; source-stop extensions are derived
by the existing backend lowering policy, not guessed in native execution.

Nested records are complete:

- A2D: `bridge_id`, `node`, `threshold_volts`, `hysteresis_volts`,
  `edge_direction`, `observation`.
- D2A: `channel`, `source_name`, `source_kind`.
- Sampled real: `channel`, `node`.
- Cross: `monitor_id`, `node`, `threshold`, `direction`, `body_id`, `span`.
- Solver precision: null or exactly `reltol`, `abstol`, `vntol`.

The worker verifies actual library digest/sidecars, storage, discontinuity and
model-output/source monitor capabilities, thread policy and native solver
readback. Accepted-observation/raw-CKTdump provenance and 0.1 fs refinement remain
unchanged. Never fill evidence from an expected configuration.

### Runtime payload

All `CosimConfig` fields are present: `tick_period_seconds`, `until_seconds`,
`event_time_tolerance_seconds`, `max_same_time_iterations`, `max_events_per_time`.
The record also contains `until_tick`, `settle_d2a_before_a2d`, ordered `a2d`,
`d2a`, `sampled_real`, `cross` bindings, and distinct `required_capabilities`.
The last list is compared with the actual worker's implemented capability set;
there is no permissive default or fallback for unknown/unimplemented names.

Bindings have the existing semantic fields:

- A2D: `id`, `target`, `channel`, `span`.
- D2A: `id`, `source`, `channel`, `value_map`, `span`.
- Sampled real: `id`, `target`, `channel`, `span`.
- Cross: `id`, `body_id`, `direction`, `span`.

Source cross requires arrival-first order and zero grouping. Retain held samples,
atomic input batches, active/NBA and delta order, final D2A batches, inclusive
horizon and independent bounded same-time/dispatch limits. Runtime requirements
must agree with program/configuration bindings even when hashes have been updated.

### Passive recording payload

All `PreparedRecording` fields are present: `plan`, `policy`, `signals`,
`event_bindings`, `bridge_bindings`, `analog_bindings`, `fingerprint`. Plan data
uses the current validated probe artifact. Nested fields are complete:

- Policy: `accepted_analog_samples`, `requested_times`, `requested_grid`,
  `schema_version`; grid: `start`, `step`, `stop`.
- Signal: `signal_id`, `operation`, `kind`, `value_type`, `canonical_path`,
  `aliases`, `source_locations`.
- Event binding: `signal_id`, `target`.
- Bridge binding: `signal_id`, `bridge_id`, `direction`.
- Voltage binding: `key`, `node`, `proof`.

Requested grids remain lazy and include their existing endpoint semantics. The
worker emits all requested acquisition classes, preserves ordering and IDs,
uses the same bounded canonical gzip recording and checks it before success.

### Observation payload

This record contains `cdr_observations`, `cdr_ui_seconds`,
`cdr_control_symbol`, `cdr_control_node`, `observation_times`,
`requested_observation_policy`, `source_config_path`, `source_stop_seconds`,
`source_inputs`, `cdr_inputs`. CDR-only fields are null when disabled;
`observation_times` is an exact compact grid (`start`, `step`, `stop`) or an
ordered time array. `requested_observation_policy` references the prepared
recording policy or is null. `source_inputs`/`cdr_inputs` are ordered artifact
reference maps; no capture reads original files during execution.

The qualified CDR observation mode still requires cdr_top, 4096 UI and a 1 ns UI.
The source monitor baseline, notifications, owned-state initialization, accepted
native observations and runtime deck evidence are generated by execution. The
parent and offline replay reconstruct behavior independently.

## Worker ownership and compatibility

`--cosim-backend` will select `python`, `rust-hybrid` or `rust-native` for project
mixed execution when integration is implemented. The resolver currently exists
as an internal contract only; no new public option or working native backend is
claimed by the metadata stage. Explicit conflicts with `--event-engine` fail.
Omission preserves current domain defaults. Event-only defaults remain Rust.

The native executable owns compiler invocation, one ngspice instance, typed event
execution, synchronization, recording, runtime checks, private results and the
terminal record. It must not use Python/libpython/helper subprocesses. The shared
Python parent owns its monotonic deadline/cleanup reserve, process group,
independent checks and final atomic no-replace rename. Unknown versions, missing
executables and unsupported capabilities fail explicitly with no engine fallback.

Captured-source job schema 1.3 and old readers remain distinct. New worker and
backend evidence is versioned as specified in the approved implementation plan;
saved protocol-2/3/4 evidence remains inspectable without a live extension.

### Internal native result identity

Native worker results use event-engine evidence schema `2.0` with exactly
`schema_version`, `engine=rust`, `implementation=native-worker`,
`distribution_version`, `worker_sha256` and `core_source_sha256`. Extension hashes
and live transport protocol numbers are not part of that schema. Schema `1.0`
keeps its legacy protocol-2/3/4 and extension identity fields unchanged. Saved
recording readers and source-cross replay validate either schema without loading
the executable or Python extension. Schema-1 source-cross evidence still requires
protocol 4; schema 2 requires the native-worker identity instead.

The internal worker writes `native-build-identity.json`, binding compiler,
target, profile, locks, source and dependency inventory hashes to the actual
linked zlib and ngspice identities. The `cosim_backend` schema-1 block records
`kind=rust-native`, the consumed descriptor SHA-256 and the complete build
artifact SHA-256. These saved integrity records do not authenticate a coherently
replaced run. Public native parent selection and live executable revalidation
remain a separate pending integration gate.
