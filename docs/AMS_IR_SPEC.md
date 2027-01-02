# AMS-IR Specification

**Status:** M2.4 event source with nonblocking assignments emits schema 1.4;
delay-only event source retains 1.3, ordinary event source retains 1.2,
pure-analog source emits 1.1, and readers retain 1.0 compatibility

## Purpose and scope

AMS-IR is the backend-neutral, source-mapped semantic boundary between
Verilog-AMS analysis and later lowering. Version 1.0 represents eligible
pure-analog modules only. It contains no executable event, bridge, simulator,
or opaque source-text nodes. A valid IR artifact does not imply that a backend
can execute the model.

## JSON schema 1.0

The root object has exactly `schema_version`, `name`, `ports`, `declarations`,
`analog_processes`, and `span`. `schema_version` is the string `"1.0"`.
`ports` is an ordered array of declared names whose declaration `kind` is
`port`; internal electrical nodes and parameters cannot be listed as ports.
`declarations` and `analog_processes` are ordered arrays. The module itself
has no node ID.

Every declaration has exactly `id`, `name`, `kind`, `value_type`, `domain`,
`span`, and `initializer`. The initializer is an expression object or `null`.
Kinds are `electrical`, `port`, `parameter`, `real`, `integer`, `variable`,
and `net`. Electrical declarations are real and analog. Analog ports must
also be real. Scalar declarations use domain `none`. Version 1.0 accepts
numeric value types `integer` and `real` for declarations. Parameter
initializers may depend on literals and other parameters, but cannot read
analog nodes or invoke probes or `transition`.

Each analog process has exactly `id`, `statements`, and `span`. A statement
has a `kind` discriminator:

- `contribution`: exactly `kind`, `id`, `target`, `value`, and `span`. The
  target is a voltage or current probe and the value is numeric.
- `if`: exactly `kind`, `id`, `condition`, `then_statements`,
  `else_statements`, and `span`. The condition is numeric or boolean;
  both branches are ordered statement arrays.

Each expression has exactly `id`, `kind`, `value_type`, `span`, `operands`,
`literal_value`, `symbol`, and `operator`. Unused payload fields are `null`;
`operands` is always an array. Expressions are trees, and every occurrence
has its own ID. Supported forms are:

| Kind | Operands | Payload and type rule |
| --- | --- | --- |
| `literal` | 0 | Finite JSON number in `literal_value`; integer or real type matches the number. |
| `reference` | 0 | `symbol` names a declaration; type matches it. |
| `unary` | 1 | `operator` is `+`, `-`, or `!`; numeric input; `!` returns boolean. |
| `binary` | 2 | Numeric inputs; `+`, `-`, `*`, `/`, `%`, `**` return the promoted numeric type; `==`, `!=`, `<`, `<=`, `>`, `>=`, `&&`, `||` return boolean. |
| `conditional` | 3 | Numeric or boolean condition, two numeric arms; result is the promoted numeric type. |
| `probe_v`, `probe_i` | 1 or 2 | Electrical references only; real result. |
| `transition` | 1 to 4 | Numeric operands; real result. |

Promotion produces `real` if either numeric operand is real, otherwise
`integer`. Derivative coefficient validation preserves these types: integer
division truncates toward zero, and integer remainder has the dividend sign.
A real parameter reference and a promoted real conditional remain real
even when the selected initializer or arm uses integer literals. Other operators and expression kinds are not admitted by this
schema. A later emitter must reject source constructs it cannot map to
these forms; it must never store them as opaque executable text.

Every `span` has exactly `path`, `start`, and `end`. A position has exactly
`offset`, `line`, and `column`. Paths are nonempty strings. Offsets are
zero-based nonnegative integers; lines and columns are one-based positive
integers. End offsets and line/column positions cannot precede their starts.
Zero-width spans are permitted for source-derived header markers. All
declarations, processes, statements, and expressions require a span.

The following is a valid, readable example. Canonical output is compact and
ends in one newline.

```json
{
  "schema_version": "1.0",
  "name": "m",
  "ports": [],
  "declarations": [{
    "id": "d0", "name": "a", "kind": "electrical", "value_type": "real",
    "domain": "analog", "initializer": null,
    "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
  }],
  "analog_processes": [{
    "id": "p0",
    "statements": [{
      "kind": "contribution", "id": "s0",
      "target": {
        "id": "e1", "kind": "probe_v", "value_type": "real",
        "operands": [{
          "id": "e0", "kind": "reference", "value_type": "real",
          "operands": [], "literal_value": null, "symbol": "a", "operator": null,
          "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
        }],
        "literal_value": null, "symbol": null, "operator": null,
        "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
      },
      "value": {
        "id": "e2", "kind": "literal", "value_type": "integer",
        "operands": [], "literal_value": 1, "symbol": null, "operator": null,
        "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
      },
      "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
    }],
    "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
  }],
  "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 5, "line": 1, "column": 6}}
}
```

## Identity, validation, and version policy

Node IDs are nonempty strings unique across declarations, processes,
statements, and expression occurrences in one module. They are stable under
repeated generation from identical source and configuration; they are not
global or content-addressed IDs. References use declaration names, not IDs.
The builder allocates IDs while visiting merged declarations and analog
processes by source start offset, with parents before their children. The IR
still stores declarations and analog processes in separate ordered arrays.
All port names must resolve to `port` declarations and be unique. The validator
checks these invariants, expression arity and payload, value types, domains,
and spans for both constructed and parsed IR. Invalid JSON fields, duplicate
keys, non-finite numbers, unknown schema versions, and unresolved references
are errors.

The canonical codec validates before rendering and after parsing. It uses
JSON sorted keys, `,` and `:` separators, UTF-8 characters without ASCII
escaping, no NaN or infinity, and exactly one final newline. A breaking
schema change requires a new `schema_version` and a migration note; the
analysis-report version is independent of this IR version. Which IR versions are stable and which
are provisional is decided by [COMPATIBILITY.md](COMPATIBILITY.md).

## JSON schema 1.1

Schema 1.1 preserves all schema 1.0 entities, ordering, type rules, and
canonical encoding. Every declaration has one additional required field,
`port_direction`. Its value is `input`, `output`, or `inout` for a declaration
whose `kind` is `port`; it is `null` for every other declaration kind. A port
must have exactly one direction, and a non-port must not have one. The ordered
root `ports` array continues to list port names and must agree exactly with
declarations of kind `port`.

The frontend carries direction from the parsed port declaration through
semantic analysis and symbol construction into each IR port declaration.
Direction is language semantics, not a backend inference or naming convention.
All other declarations and references retain the schema 1.0 meaning.

Schema 1.1 validation rejects missing or unknown direction values, directions
on non-ports, ports omitted from or added to the root `ports` array, and
electrical input ports used as voltage contribution targets. The latter
diagnostic points to the contribution and its target. A current contribution may
target any electrical port; releases up to 1.0.0 reject it on inputs (ADR-049). Backends must render the recorded direction and must not
silently reinterpret a port as `inout`.

Readers continue to accept schema 1.0 using its exact field set. Since schema
1.0 has no port-direction information, decoding does not infer or invent a
direction. A schema 1.0 module with no ports remains eligible for backend
validation. A backend requiring port directions must reject a schema 1.0
module containing ports, with a source-located diagnostic identifying that
direction information is unavailable. Schema 1.1 writers emit version 1.1;
a 1.0 document must remain version 1.0 when re-serialized so that reading and
writing legacy data cannot silently upgrade its semantics.

## JSON schema 1.2

M2.2 schema 1.2 adds one required field to the root: `event_processes`. The
root has exactly `schema_version` (`"1.2"`), `name`, `ports` (empty),
`declarations`, `analog_processes` (empty), `event_processes`, and `span`.
`event_processes` is a nonempty array in source order. Each process has
exactly `id`, `kind` (`"initial"`), `statements`, and `span`. `statements` is a
nonempty ordered array of blocking assignments. Each assignment has exactly
`kind` (`"blocking_assignment"`), `id`, `target`, `value`, and `span`. `target`
and `value` are the full expression objects defined above, with exactly `id`,
`kind`, `value_type`, `span`, `operands`, `literal_value`, `symbol`, and
`operator`. The target must be a `reference` expression naming a mutable
`variable` declaration and carries its own source span. The value must have
numeric type. An integer target requires an integer value; a real target
accepts integer or real. Event declarations use the schema 1.1 fields exactly:
`id`, `name`, `kind`, `value_type`, `domain`, `span`, `initializer`, and
`port_direction` (`null`). Their kind is `variable` or `parameter`, domain is
`none`, and type is `integer` or `real`. Parameters require a numeric
initializer and variables have a `null` initializer.

Within event assignments, the supported expression forms are literals and
scalar references, unary `+`/`-`, and binary `+`/`-`/`*`. Unary `!`, division,
comparisons, logical operators, conditional expressions, analog probes, and
`transition` are rejected. Numeric values must remain finite; integer
literals and results fit signed 32-bit range. The minimum integer
`-2147483648` may be represented by unary minus applied to magnitude
`2147483648`. Parameter initializer dependencies must be acyclic and cannot
read variables or analog nodes. Variables begin uninitialized; a read before
assignment fails at the reference span during execution.

IDs are unique across declarations, processes, assignments, and every
expression occurrence. Source generation allocates IDs in source order,
parents before children, while the root stores declarations and processes in
separate ordered arrays. Every executable node has a source span. Two
processes may not write the same variable, or have one write a variable the
other reads. Validation checks process pairs in source order and reports the
conflicting reference in the later process. Repeated parameter reads are
valid. Empty event bodies, missing processes, ports, analog processes,
unsupported statement kinds, malformed field sets, and duplicate IDs fail
validation.

This readable example uses one common span for brevity; canonical rendering
sorts keys, uses compact separators and UTF-8, and ends with one newline:

```json
{
  "schema_version": "1.2", "name": "m", "ports": [], "analog_processes": [],
  "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 1, "line": 1, "column": 2}},
  "declarations": [{
    "id": "d0", "name": "x", "kind": "variable", "value_type": "integer", "domain": "none", "port_direction": null, "initializer": null,
    "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 1, "line": 1, "column": 2}}
  }],
  "event_processes": [{
    "id": "p0", "kind": "initial",
    "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 1, "line": 1, "column": 2}},
    "statements": [{
      "kind": "blocking_assignment", "id": "s0",
      "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 1, "line": 1, "column": 2}},
      "target": {"id": "e0", "kind": "reference", "value_type": "integer", "operands": [], "literal_value": null, "symbol": "x", "operator": null, "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 1, "line": 1, "column": 2}}},
      "value": {"id": "e1", "kind": "literal", "value_type": "integer", "operands": [], "literal_value": 1, "symbol": null, "operator": null, "span": {"path": "m.vams", "start": {"offset": 0, "line": 1, "column": 1}, "end": {"offset": 1, "line": 1, "column": 2}}}
    }]
  }]
}
```

Readers continue to accept schema 1.0 and 1.1 with their exact field sets;
they reject `event_processes` in those versions and do not infer missing
port directions. Re-serializing legacy input retains its original version.
Pure-analog source still emits schema 1.1. Event-only source emits schema 1.2
through `compile --emit-ir`; the ngspice backend rejects schema 1.2 rather
than silently discarding event processes. Schema 1.2 does not change the
meaning of any schema 1.0 or 1.1 field.

## JSON schema 1.3

Schema 1.3 preserves schema 1.2's root, declaration, process, and
blocking-assignment fields. The root `schema_version` is `"1.3"`.
`event_processes[*].statements` may additionally contain a delay object
with exactly `kind` (`"delay"`), `id`, `ticks`, and `span`. `ticks`
is a nonnegative JSON integer; booleans, floats, and negative values fail
validation. The span covers the source delay control. IDs remain unique
across all nodes and deterministic in source order. Every event process
must contain at least one blocking assignment.

A positive delay resumes its process at the future tick in delta zero;
a zero delay resumes in the next delta of the current tick. Schema 1.3
retains the event-only, portless restriction and the schema 1.2 expression,
assignment, and conservative cross-process conflict rules. Unknown kinds,
malformed field sets, missing spans, and duplicate IDs fail validation.
Readers retain exact 1.0, 1.1, and 1.2 fields and versions on round trip.
The ngspice backend rejects event IR.

## JSON schema 1.4

Schema 1.4 uses the exact event-only root, declaration, process, expression,
and delay fields of schema 1.3. Its root `schema_version` is `"1.4"`.
Each `event_processes[*].statements` array may contain blocking assignments,
delays, and nonblocking assignments in source order. A nonblocking assignment
has exactly `kind` (`"nonblocking_assignment"`), `id`, `target`, `value`, and
`span`. Its target and value use the same source-mapped expression objects,
numeric type rules, and scalar mutable-variable restrictions as a blocking
assignment. Every process requires at least one blocking or nonblocking
assignment; delays alone are invalid. IDs and spans are required and unique.

The validator applies the existing whole-process cross-process read/write
and write/write conflict rule to both assignment kinds. Unknown statement
kinds, extra or missing fields, malformed expressions or spans, parameter
targets, and duplicate IDs fail validation. A nonblocking assignment is
invalid under schemas 1.0–1.3. Readers preserve exact 1.0–1.3 field sets and
schema versions on round trip. A module with any NBA emits 1.4; delay-only
event source emits 1.3, and ordinary event source emits byte-identical 1.2.
Pure-analog source continues to emit 1.1. The ngspice backend rejects 1.4
event IR.

## M2.5 JSON schema 1.5

Schema 1.5 preserves the event-only root, declaration, process, expression,
assignment, and delay fields of schema 1.4 and adds recursive `if` and `case`
statements. An `if` object has exactly `kind` (`"if"`), `id`, `condition`,
`then_statements`, `else_statements`, and `span`. A `case` object has exactly
`kind` (`"case"`), `id`, `selector`, `items`, and `span`. Its ordered,
nonempty `items` array contains objects with exactly `id`, `labels`,
`statements`, and `span`; `labels` is a nonempty expression array or `null`
for the sole default item. Statement and branch arrays may be empty.

Conditions support numeric/boolean results, exact numeric comparisons, and
short-circuit `!`, `&&`, and `||`; condition-only operators are not admitted
in assignment values or parameter initializers. Case selectors and labels are
integer typed; labels may reference parameters only. Evaluated duplicate
labels fail before dispatch. The validator recursively enforces unique IDs,
source spans, assignment presence, expression contexts, and conservative
whole-process accesses across every branch. Conditional source emits 1.5;
without conditionals, builders retain the lowest compatible schema 1.2, 1.3,
or 1.4. Readers preserve exact fields and versions for schemas 1.0–1.4, and
reject conditional nodes under older schemas. The ngspice backend rejects
event IR 1.5.

## M2.6 JSON schema 1.6

Schema 1.6 preserves the exact root, declaration, statement, expression,
identity, source-span, and canonical encoding rules of schema 1.5. Each
`event_processes` item still has exactly `id`, `kind`, `statements`, and
`span`; `kind` may be `"initial"` or `"always"`. Event processes remain
source ordered. An `always` process has a nonempty statement body and must
contain at least one assignment under the existing process rule. Every
possible path through one complete body must encounter a positive delay.
The validator applies the same conservative `if`/`case` path proof as the
front end, including empty paths from a missing `else` or missing case
`default`; `#0` is not positive.

An event module containing an `always` process emits schema 1.6. Source
without `always` retains the lowest compatible schema 1.2, 1.3, 1.4, or 1.5;
pure-analog source retains schema 1.1. Readers and writers preserve exact
field sets and schema versions for schemas 1.0 through 1.5. Those older
schemas reject `kind: "always"`; schema 1.6 continues to reject unsupported
process kinds, malformed nodes, and invalid source mappings. The analog
backend rejects event IR, including schema 1.6.

## M2.7 JSON schema 1.7

Schema 1.7 retains the event-only root, declarations, statements, expression
forms, source-span rules, and canonical encoding of schema 1.6. Each event
process has exactly `id`, `kind`, `statements`, `span`, and `trigger`.
`trigger` is `null` for `initial` and plain `always`; an edge-controlled
`always` has an object with exactly `edge`, `symbol`, and `span`. `edge` is
`"posedge"` or `"negedge"`, `symbol` names a declared scalar integer
variable, and `span` covers the edge keyword and reference. A trigger is
invalid on `initial`. Edge-controlled processes require an assignment but
are exempt from the positive-delay path proof; plain `always` retains it.

For schema 1.7, each mutable variable has at most one writing process,
counting writes in all branches. Other processes may read that variable,
including as an edge trigger. An edge process cannot write its own trigger
variable. Schemas 1.0 through 1.6 retain their exact process fields,
versions, and cross-process conflict rules. Source with an eligible edge
control emits 1.7; source without one retains the lowest compatible prior
schema.

The runtime watches committed writes. The first committed binary value
establishes a baseline without triggering; subsequent `0 -> 1` and `1 -> 0`
transitions notify matching processes. Any committed watched value other
than `0` or `1` is a source-located runtime error. Blocking writes schedule
matching work in the current active tick and delta, while NBA commits
promote it to the next delta. A queued or executing/suspended process ignores
additional edges until its body completes and rearms. The existing inclusive
`--until-tick` requirement applies to all `always` processes. Event-only
simulation retains the five-artifact atomic publication contract and
records the supplied boundary as `until_tick` in the manifest. The analog
backend rejects event IR, including schema 1.7.

## M3.3 Mixed-Domain Schema 1.8

Schema 1.8 adds ordered `bridges` to the module and permits both existing analog
and event process arrays. Older schema readers/renderers retain their fields.
Every bridge has `id`, `direction`, `symbol`, `channel`, `quantity`, `threshold`,
`hysteresis`, `edge_direction`, `value_map`, `config_path`, and `pointer`.
A2D voltage sensing is binary; D2A numeric mapping is ideal. Source-derived
nodes retain spans, while bridge provenance identifies configuration path and
JSON pointer. Backend node/source names are excluded. IDs are globally unique.
Electrical declarations/ports have analog domain; mutable event variables have
no analog domain. Validation checks both projected domains independently plus
bridge ownership and mapping. A2D targets have no source writer. Projections
preserve IDs/spans and use event schema 1.7 and analog schema 1.1, or 1.9 when
the analog processes contain `ddt` under the schema 1.9 rules below.

**Migration note (ADR-049):** releases up to 1.0.0 reject `ddt` in schema 1.8.
The structure is unchanged, so existing 1.8 documents stay valid; an older
reader rejects a 1.8 document that contains `ddt`.

## Schema 1.9: Restricted Pure-Analog Time Derivatives

Pure-analog source containing eligible `ddt` emits schema 1.9 with the
root and direction-preserving declarations of schema 1.1. The `ddt`
expression has exactly one `probe_v` operand, real result, source span, and
null literal/symbol/operator fields. Event processes and bridges are absent.
Schemas 1.0 to 1.7 reject this kind; mixed schema 1.8 admits it in its analog
processes. Pure analog
without `ddt` still emits 1.1; other existing source classes retain their
versions. Canonical readers/writers preserve legacy contracts.

Eligible derivatives appear only in unconditional current-contribution values
and take V(node) or V(a,b) over electrical references. Derivative-bearing
values support sums/differences, unary signs, multiplication by finite numeric
parameter/literal constant expressions on either side, and division by a
finite nonzero constant expression. Nested derivatives, products of
derivatives, dynamic coefficients, derivative denominators, nonlinear uses,
voltage contributions, parameter initializers, and conditional/event contexts
fail explicitly. Both source analysis and independent IR validation use the
same derivative grammar and constant evaluator. OpenVAF/ngspice perform
numerical integration; AMSForge never substitutes finite differences.

## Project Schema 1.10 Construction Checkpoint

Schema 1.10 represents deterministic project elaboration with analog/event
processes, explicit bridges, and immutable origins. It adds root origins and
origin_id on every declaration, expression, process, statement, and case item.
Origin records contain id, instance_path, module_name, original_symbol,
declaration_span, and nullable override_span. Original source spans remain on
nodes. Instance paths are identifier arrays; they do not replace source paths.
Canonical symbol IDs follow declaration traversal, not string concatenation.

Event process payloads use triggers arrays rather than the legacy trigger
field. This construction checkpoint admits existing single edge terms and
literal and computed delays. Computed-delay payloads have kind, id, span,
origin_id, and integer ticks_expr; ceil has one numeric operand, integer result,
and null literal_value/symbol/operator. Delayed_update and multiple/change
triggers remain reserved until their execution semantics are implemented. No source construct becomes executable
merely because an immutable representation exists.

The project builder types each actual AST expression directly, avoiding span
lookup collisions between repeated instances. Mixed restricted derivatives
retain the existing voltage/current-context and constant-scaling grammar.
Analog projections select schema 1.9 when ddt occurs, otherwise 1.1, and omit
origin metadata for compatibility. Event projections retain schema 1.10
provenance and normalize interface aliases to executable scalar state. Parent
IR retains every original direction and source/override origin. Old schemas
reject origin metadata and extended trigger lists, including in-memory IR.

Strict readers reject unknown/missing fields, forged node-origin references,
ID collisions, bad directions, cross-domain references, invalid drivers,
and unsupported derivative contexts. Canonical old-schema artifacts and their
read/write behavior remain unchanged. Project CLI and physical acceptance are
separate later checkpoints.

Schema 1.10 executes `delayed_update` as a uniquely identified transport commit
in the nonblocking phase. `ticks_expr` has integer type, and target/value use
the same checked numeric assignment rules as ordinary event assignments.
Trigger terms are unique `(edge, symbol)` pairs with edge in
`posedge`, `negedge`, or `change`. Variable initializers are constant numeric
expressions over immutable parameters; external bridge targets have none.

Project analysis applies schema 1.10 construct/type/origin/domain validation even
when mixed execution bindings are not supplied. That analysis-only check does
not make unbound mixed IR executable: normal serialization/deserialization and
execution continue requiring explicit valid bridges. `origin-map.json` links
qualified source aliases and backend port names without encoding connectivity
in user-facing instance paths.

For project IR 1.10, a connected event declaration carries the single initializer
from its connectivity class, including a child output initializer. The initializer
keeps the owning instance and source location even when the state declaration uses
the parent's canonical name. Multiple initializers on one connected state, and
initializers on input ports, are rejected rather than resolved by declaration order.
Top event output initializers establish the same pre-dispatch baseline as variables.

## Project Schema 1.11 Native Analog State Integration

Schema 1.11 extends project IR for the CDR/VCO execution checkpoint with
procedural analog assignment to a local real variable and the restricted
three-argument `idtmod(frequency, initial_phase, modulus)` expression.
The assignment is represented by `analog_assignment` with a real local
reference target and a typed real value. `idtmod` has exactly three operands,
returns real, preserves its source span and origin, and is legal only in the
analog domain.

For this checkpoint, `initial_phase` and `modulus` must be finite numeric
literals, and `modulus` must be strictly positive. Nested `idtmod` in the
frequency operand, indexed targets, delayed analog assignments, and
nonblocking analog assignments are rejected explicitly. Schema 1.11 does not
introduce general Verilog-A procedural semantics.

Analog domain projection retains local real declarations written by
`analog_assignment`. ngspice/OpenVAF lowering emits the corresponding
procedural assignment and native `idtmod(...)` call; AMSForge does not replace
the integral with a sampled or finite-difference approximation. Project IR
without these constructs remains schema 1.10.

Analog local state is excluded from the event declaration projection. Event
processes cannot read or write it. Schema 1.10 cannot encode schema 1.11 nodes;
validation checks this before projecting either domain. The restricted `ddt`
current-contribution grammar remains available in the analog schema 1.11
projection so the CDR filter and VCO can coexist.

Schema 1.11 event projections retain schema 1.11 and source origins. They add
integer bitwise/shift expressions and the independently validated ADR-019
complementary-edge ownership exception. Schema 1.10 event projections retain
single-writer semantics and their earlier expression grammar.

## Project Schema 1.12 Source Cross Events

Schema 1.12 adds ordered `cross_events`, `cross_states`, and `cross_electrical`
arrays to project IR.
Earlier schemas refuse these fields. Each cross descriptor records `id`,
`node` (electrical reference expression), `threshold` (specialized finite literal
expression), `direction` (integer -1/0/1), `body_id`, `span`, `origin_id`, and
`source_aliases` (unique canonical electrical source identities). Body processes
have kind `cross` and immediate typed statements. IDs and source order remain
deterministic; aliases must consistently resolve to a single canonical symbol.

Each owned-state record has `symbol`, `owner_body_id`, `initial_value`, `span`,
and `origin_id`. Initial values agree with typed constant declaration
initialization or typed zero defaults. Ownership is explicit even though scalar
storage uses domain `none`. Validation refuses competing writers, analog
accesses, dangling bodies/nodes, invalid aliases, and unsupported body forms.
Analog projection removes cross bodies and owned state; runtime projection
retains monitor/state metadata and source origins. Backend proof and concrete
node mappings are performed after this semantic boundary.

`cross_electrical` is empty in full source IR. Runtime projection retains typed
electrical declaration proof for each monitored symbol in this separate metadata
array, without adding electrical nodes to mutable DES state. Each proof is a
validated ordinary IR declaration with source origin, real analog type, and
electrical/port kind. Proof names/IDs cannot collide with runtime declarations
or other nodes. Unknown or scalar monitor references fail even when analog
processes and ports are empty; projection is never inferred to waive validation.
