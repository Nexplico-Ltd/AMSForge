# AMS-IR Port Direction Design

## Goal

Add explicit Verilog-AMS port direction to AMS-IR so analog backend output can
preserve source semantics instead of guessing. This amends M1.3; it does not
change the checkpoint's artifact-generation boundary. M1.3 still generates
deterministic Verilog-A and an ngspice netlist template without claiming
simulator execution.

## Contract

AMS-IR 1.1 adds a required `port_direction` field to each declaration. Port
declarations carry exactly one of `input`, `output`, or `inout`; every
non-port declaration carries `null`. The root `ports` list continues to match
the ordered port declarations. All other schema 1.0 entity and type semantics
are unchanged. Newly compiled source uses 1.1.

The frontend preserves direction from syntax through semantic statements,
symbols, and IR generation. The IR remains backend-neutral. Validation rejects
an electrical input port used as a contribution target with a source-located
diagnostic. Output and inout ports remain valid contribution targets.

Readers accept schema 1.0 and 1.1. A 1.0 document is not upgraded during
decode/encode and no port directions are inferred. The ngspice backend may
accept portless 1.0 modules, but must reject 1.0 modules with ports because
the information needed to emit Verilog-A correctly is absent. IR 1.1 ports
are rendered with their declared direction.

## Data flow

`port_declaration` syntax already recognizes input, output, and inout. The
direction must be attached to each declared name in a declaration, represented
in semantic/symbol data, serialized by the IR 1.1 codec, and checked by IR
validation. Backend validation applies its legacy-schema compatibility rule
before lowering, and rendering uses the direction stored in validated IR. No
backend default direction is allowed.

## Diagnostics and failure behavior

- Missing, invalid, or non-port direction data in schema 1.1 is an IR
  validation error.
- An electrical input contribution is rejected at the contribution/target
  source span.
- A portful IR 1.0 module is rejected by the ngspice backend with a diagnostic
  explaining that schema 1.0 does not encode port direction.
- Existing 1.0 documents without ports remain readable and backend-eligible.
- Failures occur before publishing generated artifacts.

## Verification

Tests cover syntax-to-symbol-to-IR propagation for all three directions,
strict 1.1 schema validation, 1.0 round-trip preservation, backend handling of
portless and portful 1.0, Verilog-A direction rendering, and rejection of
input-port contributions. Existing M1.3 lowering and all-or-nothing output
tests remain in force.

## Scope and migration

This does not add new source syntax, event constructs, simulator execution, or
IR migration tooling. Schema 1.0 remains readable; its missing port semantics
are not guessed. The general AMS-IR schema and M1.3 milestone contract are
updated in `docs/AMS_IR_SPEC.md` and `docs/PRD.md`, respectively.
