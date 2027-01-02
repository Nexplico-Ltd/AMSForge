# Vector Ports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Execute fixed-width vector ports by deterministic scalar expansion.

**Architecture:** `frontend/vectors.py` expands one parsed module; the analyzer and the project
elaborator both call it. Elaboration additionally binds whole vectors and positional connections.

**Tech Stack:** Python 3.11+, Lark 1.3.1, OpenVAF 23.5.0, locked ngspice.

**Spec:** `docs/superpowers/specs/2026-12-30-vector-ports-design.md`

## Global Constraints

- Unsupported constructs fail with a source location. Scalar output stays byte-identical.
- Regenerate the parser tables after a grammar change.

## Review Focus

- Very large ranges must fail instead of exhausting memory.
- `input [4:0] a; electrical [0:4] a;` must fail instead of choosing one range.
- Opposite range directions across an instance bind left bound to left bound.
- A discrete vector bit must never hold a value other than 0 or 1.
- An index outside the declared range must fail.

### Task 1: Expansion pass
- [x] Test `tests/frontend/test_vector_syntax.py`: order, ranges, indices and every rejection.
- [x] Add `expand_vectors(module: SyntaxModule) -> VectorExpansion(module, vectors, diagnostics)`.
- [x] Call it from `_analyze_module`.

### Task 2: Project elaboration
- [x] Test `tests/frontend/test_vector_elaboration.py`: whole, bit, positional and invalid connections.
- [x] Accept positional connections in the grammar and bind vectors in `elaboration.py`.

### Task 3: Backend
- [x] Test `tests/backend/test_vector_terminals.py`: terminal map, 20 accepted, 21 rejected.
- [x] Add the limit in `lower_ngspice`, map comments in `render_netlist`, `source` in `origin-map.json`.

### Task 4: Real tools and documentation
- [x] Test one-hot stimulus and a mixed-domain bus with OpenVAF and ngspice.
- [x] Update the subset, the ADR and the configuration guide; run the regression suite.
