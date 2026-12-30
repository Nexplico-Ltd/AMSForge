# Fixed-Width Vector Ports Design

**Status:** Approved by the owner on 2026-12-30.
**Origin:** public issue `Nexplico-Ltd/AMSForge#1`.

## Intent

Carry fixed-width vector ports from source to simulation while preserving port order, direction,
range direction and bit indices, for electrical and discrete signals. OpenVAF 23.5.0 rejects vector
ranges, so the backend needs scalar terminals in any case.

## Approaches

1. **Chosen: expand vectors to scalars directly after parsing.** One deterministic pass serves the
   standalone and the project paths. AMS-IR, runtimes and bridges keep scalar semantics.
2. Vector types in AMS-IR: a new schema and changes in every consumer, and the OpenVAF backend would
   still have to expand them. Rejected.
3. Expansion in the ngspice backend only: elaboration, bridges and the event runtime would not see
   bits. Rejected.

## Semantics

- `[a:b]` expands to `name[a] ... name[b]`, left bound first. The scalar name is the source spelling
  `name[index]`, which no source identifier can collide with.
- Vectors are electrical, or two-state `logic`, `reg`, `bit` or `wire`. `x` and `z` are not modeled.
  A write to a discrete vector bit must be provably 0 or 1; other values would need truncation.
- A discrete vector may have an integer constant initializer that fits its width; the right bound is
  the least significant bit. A D2A source needs this initial value.
- Bounds and indices are integer constant expressions without parameters.
- A whole vector may appear only as an instance connection. Bits bind by position from the left bound,
  as in Verilog. Different widths are an error.
- Instances accept positional connections in declared port order, but not mixed with named ones.
- Bridge configurations name one bit, for example `code[3]`.
- The source-to-terminal map is recorded: as comments in a standalone `model.cir`, and as `source` in
  `backend_ports` of a project's `origin-map.json`.
- The locked ngspice reads at most 20 nodes for one OSDI device (`INP2N`). Lowering a model with more
  electrical ports fails with a located diagnostic. Models are not split automatically.

## Non-goals

Whole-vector expressions, variable indices, part selects, parameterized ranges, unpacked arrays,
four-state values, and automatic wrapper generation. Each is reported, never approximated.
