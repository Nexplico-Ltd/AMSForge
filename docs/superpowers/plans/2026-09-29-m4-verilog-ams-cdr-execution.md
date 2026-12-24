# M4 Verilog-AMS CDR Execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the frozen 4096-bit Verilog-AMS CDR source through the physical mixed-signal path and publish complete, provenance-backed observations.

**Architecture:** Add a narrow, source-located `idtmod` project IR operation and preserve it through ngspice/OpenVAF lowering. Extend only proven ideal-source and model-output A2D topology, retain the existing coordinator ordering, and derive a strict CDR observation view from physical traces.

**Tech Stack:** Python 3, existing Lark frontend and AMS-IR, OpenVAF, pinned ngspice 44.2 shared library, pytest, Docker/Podman headless profile.

**Spec:** `docs/superpowers/specs/2026-09-29-m4-verilog-ams-cdr-execution-design.md`

## Global Constraints

- Keep `benchmarks/cdr/source/`, `scenario.json`, `policy.json`, `stimulus.ndjson`, and `reference/` byte-identical; run `verify_frozen()` before physical acceptance.
- Use `benchmarks/cdr/project.json` with top `cdr_top`, 1 fs DES tick, zero event-time grouping tolerance, and the 4.096 us horizon.
- Support only the source forms needed for this CDR. Project IR schema 1.11 carries the analog integral; schemas 1.0–1.10 keep their meaning.
- No automatic VCO replacement or unsupported Verilog-AMS translation. Native `idtmod` capability is a gate; fail clearly if absent.
- Preserve source and instance origins. Backend topology rules stay in `backends/ngspice`.
- Publish only a complete run to a new directory. This checkpoint does not claim metric correlation or MVP acceptance.
- Read `README.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/CDR_BENCHMARK.md`, and the spec before implementation. Summarize the AGENTS.md pre-coding template.

## Review Focus

1. A D2A voltage source sharing an A2D node with another voltage driver must fail before simulation (Task 4 topology test).
2. A D2A change coincident with a clock edge must update the sliced bit before the PD samples (Task 5 synchronization test).
3. An unsupported `idtmod` form must retain the exact source span in diagnostics (Task 2 negative tests).
4. A missing Vctrl grid endpoint or duplicate recovered-clock transition must prevent success publication (Task 6 validation tests).
5. Native compiler success without a physically driven clock output must fail the physical gate (Task 7 observation check).

---

## File map

- `src/amsforge/frontend/{grammar.lark,syntax.py,semantic.py,analyzer.py,support.py}`: recognize and classify only required CDR source syntax.
- `src/amsforge/ir/{model.py,build_project.py,codec.py,extended_validate.py,partition.py}`: source-located schema 1.11 operation and analog assignment, with stable round-trip and partitioning.
- `src/amsforge/backends/ngspice/{lower.py,model.py,render.py,mixed_compile.py}`: native expression rendering and model output binding.
- `src/amsforge/backends/ngspice/{cosim_config.py,cosim_adapter.py}`: narrowly proven direct voltage observation and callback crossing.
- `src/amsforge/runtime/cosim.py`: amend ordering only if Task 5's tests show a gap; retain its public API.
- `src/amsforge/project_commands.py`: connect project execution to strict CDR observation publication.
- `src/amsforge/cdr_observations.py`: validate and render named CDR events and 4097-point Vctrl grid without golden comparison.
- `benchmarks/cdr/{bridges.json,testbench.cir,README.md}`: executable wiring and invocation; never modify frozen baseline inputs.
- `tests/{frontend,ir,backend,runtime,integration,benchmarks}`: construct, topology, synchronization, output, and physical tests.

### Task 1: Pin native VCO capability

**Files:** Create `tests/backend/test_cdr_native_vco.py`; use temporary generated Verilog-A and temporary output only.

**Interfaces:** Produces a capability gate for `idtmod(f0+kvco*V(control),0.6,1.0)` and the square-wave contribution on pinned OpenVAF/ngspice; later tasks rely on its result, not on a replacement model.

- [ ] **Step 1: Write the failing capability test.** `test_native_cdr_vco_compiles_and_toggles` checks successful OSDI generation, initial low output, a falling/rising pair within the expected first two periods, and finite callback values. Mark it with the repository's existing physical-tool skip convention, not a new silent skip.
- [ ] **Step 2: Run the focused test.** `PYTHONPATH=src:. pytest -q tests/backend/test_cdr_native_vco.py`; it must initially fail or report a precise pinned-tool limitation.
- [ ] **Step 3: Use the existing pinned image/library and minimal source to resolve tool invocation and capability.** Record exact tool identity and observed behavior in the test. If the native expression is unsupported, stop implementation, preserve the failure evidence, and return for a reviewed backend design.
- [ ] **Step 4: Re-run the focused test and commit.** Expect PASS with a real toggling analog output; `git add tests/backend/test_cdr_native_vco.py && git commit -m "test: establish native CDR VCO capability"`.

### Task 2: Source-located `idtmod` and analog local state

**Files:** Modify the frontend and IR files in the file map; test `tests/frontend/test_project_parser.py`, `tests/ir/test_project_ir.py`, `tests/backend/test_expressions.py`.

**Interfaces:** `build_project_ir(design, config)` produces schema 1.11 `IRExpr(kind="idtmod", operands=(frequency, initial_phase, modulus))`; the analog local assignment to `phase` remains source-located. `render_ir_json()` and `parse_ir_json()` preserve those fields.

- [ ] **Step 1: Add failing tests.** Compile the exact frozen VCO expression and assert schema 1.11, source span, instance origin, real `phase` assignment, and byte-stable IR round-trip. Parametrize wrong arity, nonconstant or nonfinite initial phase/modulus, nonpositive modulus, nested and event-domain use; assert source-located rejection. Assert a legacy 1.10 project remains 1.10.
- [ ] **Step 2: Run focused tests.** `PYTHONPATH=src:. pytest -q tests/frontend/test_project_parser.py tests/ir/test_project_ir.py tests/backend/test_expressions.py`; expect new tests to fail.
- [ ] **Step 3: Implement the minimum grammar, semantic, builder, validator, codec, and partition changes.** No generic analog function expansion. Keep frequency `f0+kvco*V(control)` typed real; constant arguments must be finite and modulus positive.
- [ ] **Step 4: Render native Verilog-A and run focused tests.** Assert `idtmod(` occurs with the original 0.6/1.0 values, analog assignment precedes the clock contribution, and invalid forms publish no backend output. Expect PASS.
- [ ] **Step 5: Commit.** `git add src/amsforge/frontend src/amsforge/ir src/amsforge/backends/ngspice tests/frontend tests/ir tests/backend && git commit -m "feat: preserve CDR analog integral through project IR"`.

### Task 3: Compile the frozen six-source CDR project

**Files:** Modify `src/amsforge/elaboration.py`, `src/amsforge/ir/build_project.py`, event expression evaluator only where required; test `tests/frontend/test_elaboration.py`, `tests/ir/test_project_ir.py`, `tests/integration/test_project_cli.py`.

**Interfaces:** `compile_project(load_project(cdr_project), bridge_config)` resolves the frozen hierarchy and returns deterministic 1.11 IR; event PRBS and PD behavior remains owned by existing `EventSession`.

- [ ] **Step 1: Add failing construct tests.** Assert right-shift, XOR, bitwise-and/or, timed `always`, `posedge`/`negedge`, PD conditional writes, and exact 100 ps pulse clear from the frozen source. Assert unrelated indexed/four-state forms still fail at their spans.
- [ ] **Step 2: Run focused tests.** `PYTHONPATH=src:. pytest -q tests/frontend/test_elaboration.py tests/ir/test_project_ir.py tests/integration/test_project_cli.py`; expect the new tests to fail.
- [ ] **Step 3: Extend only missing project event operators and hierarchy bindings.** Preserve single-writer checks and data/clock source order; do not edit `benchmarks/cdr/source`.
- [ ] **Step 4: Run the tests and deterministic compile twice.** Compare IR and origin-map bytes; expect PASS and equality.
- [ ] **Step 5: Commit.** `git add src/amsforge tests/frontend tests/ir tests/integration && git commit -m "feat: compile frozen CDR source hierarchy"`.

### Task 4: Explicit wiring and safe data feedthrough

**Files:** Create `benchmarks/cdr/bridges.json`, `benchmarks/cdr/testbench.cir`; modify `src/amsforge/backends/ngspice/cosim_adapter.py` and `src/amsforge/backends/ngspice/cosim_config.py` if the proven topology needs an explicit mode; test `tests/backend/test_ngspice_cosim_adapter.py`, `tests/integration/test_project_cli.py`.

**Interfaces:** The configured data A2D channel observes the exact committed voltage of its uniquely bound ground-referenced ideal D2A source after same-time updates. `NgspiceAnalogAdapter.reevaluate(time)` retains its signature.

- [ ] **Step 1: Add failing tests.** Parse exactly five links matching `bridge_intent.json`; check maps 0→0 V, 1→1.8 V, thresholds 0.9 V, both directions, 1 fs tick, and zero grouping tolerance. Add direct-source same-time high/low notification tests. Add rejection tests for parallel drivers, non-ground source, dependent source, missing source, and ordinary direct feedthrough.
- [ ] **Step 2: Run focused tests.** `PYTHONPATH=src:. pytest -q tests/backend/test_ngspice_cosim_adapter.py tests/integration/test_project_cli.py`; expect new cases to fail.
- [ ] **Step 3: Add narrow deck topology proof and source-value observation.** Never infer arbitrary analog node voltage from a D2A value. Keep capacitor-state observation behavior unchanged.
- [ ] **Step 4: Run focused tests and commit.** Expect PASS; `git add benchmarks/cdr/bridges.json benchmarks/cdr/testbench.cir src/amsforge/backends/ngspice tests/backend tests/integration && git commit -m "feat: wire safe CDR data bridges"`.

### Task 5: Clock crossing and simultaneous event order

**Files:** Modify `src/amsforge/backends/ngspice/{mixed_compile.py,cosim_adapter.py}` and `src/amsforge/runtime/cosim.py` only as required; test `tests/backend/test_ngspice_cosim_adapter.py`, `tests/runtime/test_mixed_synchronization.py`.

**Interfaces:** Physical clock A2D uses validated model-output node samples; `CosimCoordinator.run()` retains earliest-boundary synchronization and delivers data A2D before clock A2D on a tie.

- [ ] **Step 1: Add failing tests.** Confirm initial clock low from 0.6-cycle phase, both 0.9 V crossing directions, one recovered-clock notification per accepted transition, and first crossing before analog advance limit. A tied data change and rising clock must give the PD the new bit; a tied falling clock must update its boundary sample. A non-model-driven clock node must fail.
- [ ] **Step 2: Run focused tests.** `PYTHONPATH=src:. pytest -q tests/backend/test_ngspice_cosim_adapter.py tests/runtime/test_mixed_synchronization.py`; expect new cases to fail.
- [ ] **Step 3: Implement model-output proof and stable same-time notification ordering.** Reuse existing DES phase/delta rules, keep same-time iteration bounds, and reject unresolved tie order.
- [ ] **Step 4: Run focused tests and commit.** Expect PASS; `git add src/amsforge/backends/ngspice src/amsforge/runtime tests/backend tests/runtime && git commit -m "feat: synchronize CDR clock and data crossings"`.

### Task 6: Strict CDR observation view

**Files:** Create `src/amsforge/cdr_observations.py`, `tests/benchmarks/test_cdr_observations.py`; modify `src/amsforge/project_commands.py`.

**Interfaces:** `render_cdr_observations(run_dir: Path, *, horizon: Fraction, ui: Fraction, origins: dict) -> dict[str, bytes]` returns deterministic named event and Vctrl-grid NDJSON for atomic publication; it does no golden comparison. The project runner invokes it only for the explicit CDR project/configuration, not for all mixed projects.

- [ ] **Step 1: Add failing tests.** Synthetic physical traces yield named input/sliced/recovered/clock/UP/DN transitions and 4097 Vctrl samples at `n*1 ns`, `0<=n<=4096`. Assert exact rational times, source/instance mapping, same-time priority, and stable bytes. Missing endpoint, duplicate clock level, nonfinite value, or corrupt origin mapping raises before publication.
- [ ] **Step 2: Run focused tests.** `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_observations.py tests/integration/test_project_cli.py`; expect new cases to fail.
- [ ] **Step 3: Implement strict extraction and fixed-grid observation scheduling.** Obtain physical samples at required grid times rather than interpolating missing solver data. Connect artifacts and manifest hashes to the existing staged publisher.
- [ ] **Step 4: Run tests and commit.** Expect PASS, including unchanged non-CDR project output; `git add src/amsforge/cdr_observations.py src/amsforge/project_commands.py tests/benchmarks tests/integration && git commit -m "feat: publish strict physical CDR observations"`.

### Task 7: Full physical CDR gate and documentation

**Files:** Create `tests/integration/test_cdr_physical.py`, `docs/acceptance/cdr-source-execution.md`; modify `benchmarks/cdr/README.md`, `docs/CDR_BENCHMARK.md`, `docs/VERILOG_AMS_SUBSET.md`, and `README.md` for observed support only.

**Interfaces:** The public project CLI compiles and simulates the frozen CDR with explicit bridges/deck, producing the Task 6 artifacts and a completed manifest at exactly 4.096 us.

- [ ] **Step 1: Add the physical acceptance test.** Check `verify_frozen()`, exact frozen source hashes, complete horizon, all six named event signals, clock toggling, 4097 finite Vctrl points, tool/library identity, deck/config/source hashes, and no success directory on missing physical output. Do not assert six metric-family pass/fail in this checkpoint.
- [ ] **Step 2: Run the focused physical test in the pinned headless profile.** Expect a failing gap first, then fix only implementation defects in Tasks 2–6. Do not alter frozen inputs, goldens, or tolerances to pass.
- [ ] **Step 3: Run the complete 4096-bit scenario.** Use a fresh artifact destination; record exact command, image digest, tool versions, wall time, peak memory, run hash, and limitations in `docs/acceptance/cdr-source-execution.md`.
- [ ] **Step 4: Run focused and broad regression.** `PYTHONPATH=src:. pytest -q tests/frontend tests/ir tests/runtime tests/backend tests/benchmarks tests/integration tests/docs`; expect PASS. Check `git diff --check`, `git status --short`, and absence of tracked generated artifacts.
- [ ] **Step 5: Update user-facing documentation and commit.** State that physical CDR source execution passes but six-family correlation, `verify`/`report`, and final v0.4 acceptance remain pending. `git add tests/integration/test_cdr_physical.py docs/acceptance/cdr-source-execution.md benchmarks/cdr/README.md docs/CDR_BENCHMARK.md docs/VERILOG_AMS_SUBSET.md README.md && git commit -m "test: accept physical CDR source execution"`.
