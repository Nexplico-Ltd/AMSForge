# CDR Analog Integral Backend Correction Implementation Plan

Status: User approved on 2026-09-30; all four tasks implemented and verified.
See [the measured execution record](../../acceptance/cdr-source-execution.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute the frozen 4096 UI CDR with a qualified analog integral correction and reproducible strict observations.

**Architecture:** Preserve schema 1.11 `idtmod` semantics and origins. A backend-only pass hoists one zero-origin native integral per operation and computes algebraic modulo. Project artifacts expose the chosen strategy and generated-state origins; physical tests qualify the generated model before full-loop execution.

**Tech Stack:** Python, pytest, immutable backend records, Verilog-A, pinned OpenVAF 23.5.0, ngspice 44.2 executable and verified shared library, Docker.

**Spec:** `docs/superpowers/specs/2026-09-30-cdr-integral-backend-correction-design.md`, accepted by the user on 2026-09-30. The original execution design and plan remain authoritative outside the corrected native-operation selection.

## Global Constraints

- Preserve backend-neutral schema 1.11, source spans, and instance origins.
- Generate `u=c+idt(f,0.0)` and `k=u-m*floor(u/m)` with exactly one native integral per operation.
- Record strategy `zero-origin-integral-modulo-v1`; no automatic fallback.
- No frontend support for general `idt`, `floor`, reset, offset, variable modulus, tolerance arguments, or nested integral calls.
- Preserve frozen source, reference, stimulus, acquisition policy, and numerical budgets.
- CDR horizon: 4.096 us, `until_tick=4096000000`, 1 fs tick, 1 ps maximum solver step, zero grouping tolerance, 1800 s wall timeout.
- Publish 4097 actual Vctrl samples and complete source-mapped event observations atomically.
- Keep the raw native capability failure as separate characterization; never count it as a passing corrected-model gate.
- No correlation, lock, or MVP claim from source execution alone.

## Review Focus

- Source/helper name collisions and repeated identical calls must produce distinct, stable state identities (Task 1).
- Two specialized VCO instances must keep independent solver states and their correct source origins (Tasks 1 and 2).
- A conditional integral must never silently become an intermittently evaluated solver state (Task 1).
- Pause at or near a wrap, and feedback updates at that time, must retain phase and both crossing directions (Task 3).
- Nonfinite observations, missing grid endpoints, or a failed repeated run must leave no success directory (Task 4).

## File Structure and Dependencies

- `src/amsforge/backends/ngspice/integral.py` (new): backend record transformation and stable helper allocation.
- `model.py`, `lower.py`, `render.py` in the same directory: generated-state metadata, original IR identity propagation, invocation, and rendering of backend-only `idt`/`floor` kinds.
- `src/amsforge/project_commands.py`: serialize strategy and generated-state mapping into project artifacts and manifests.
- New backend tests separately own lowering, batch physical probes, and shared-library probes. Existing project CLI and full CDR tests cover publication.
- Task 1 -> Task 2; Task 3 depends on Task 1; Task 4 depends on Tasks 2 and 3. Execute inline in this existing isolated worktree; no subagent tool is available in the current session.

### Task 1: Deterministic Integral Lowering

**Files:** Create `src/amsforge/backends/ngspice/integral.py`, `tests/backend/test_cdr_integral_lowering.py`; modify `src/amsforge/backends/ngspice/{model,lower,render}.py`, `tests/ir/test_project_ir.py`.

**Interfaces:**
- Retain `lower_ngspice(module: IRModule) -> BackendModule` and `render_veriloga(module: BackendModule) -> str`.
- Add immutable `BackendIntegral(helper_name: str, ir_expr_id: str, origin_id: str | None, span: SourceSpan)` and `BackendModule.integrals: tuple[BackendIntegral, ...] = ()`.
- Append optional `ir_id` and `origin_id` fields to backend expression and statement records; preserve existing positional construction compatibility.
- Add `lower_integrals(module: BackendModule) -> BackendModule` in `integral.py`; `lower_ngspice` invokes it after ordinary record lowering. The original integral expression identity and enclosing assignment origin travel to generated helpers.

- [x] **Step 1: Add failing construct/backend tests.** `test_integral_has_one_native_state_and_modulo`, `test_integral_helpers_are_stable_and_collision_free`, `test_two_integral_instances_keep_independent_states`, `test_conditional_integral_rejected_at_source_span`, and `test_models_without_integrals_are_unchanged`. Assert one `idt(` per original operation, no emitted `idtmod(`, one `floor(` per operation, preserved original IR bytes/schema, helper metadata origins/spans, immutable metadata, and byte-stable repeat rendering. Use initial phases 0.6 and -0.4 and moduli 1.0 and 2.0. Test collisions with `__af_integral_0` and all backend/source declaration names. Replace only existing renderer expectations in IR tests; preserve frontend/IR expectations.
- [x] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_cdr_integral_lowering.py tests/ir/test_project_ir.py`. Confirm failures concern the missing correction/metadata, not malformed fixtures.
- [x] **Step 3: Implement the backend pass.** Allocate `__af_integral_N` names in stable statement traversal order, checking both source names and emitted names. Insert a private real declaration and assignment immediately before each supported original assignment; replace its circular integral by the modulo expression using helper references. Set source/IR identity on generated records. Reject integral-bearing statements under conditionals unless already reduced by existing lowering; do not add constant folding. Backend-only `idt` and `floor` nodes cannot be accepted through `_lower_expr` as source/IR kinds.
- [x] **Step 4: Run GREEN and compatibility tests.** Run Step 2, then `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_lower.py tests/backend/test_expressions.py tests/backend/test_veriloga.py tests/backend/test_mixed_compile.py tests/ir`. All selected tests must pass; review old-schema output and derivative restrictions.
- [x] **Step 5: Commit.** `git commit -m "feat: lower CDR circular integrals through zero-origin analog state"` after staging only Task 1 files and checking the staged diff.

### Task 2: Generated-State Origins and Strategy Provenance

**Files:** Modify `src/amsforge/project_commands.py`, `tests/integration/test_project_cli.py`; create `tests/backend/test_cdr_integral_provenance.py`; update `docs/ARCHITECTURE.md`, `docs/VERILOG_AMS_SUBSET.md`, and the selected-approach section of the original execution design.

**Interfaces:**
- Consume `BackendModule.integrals` from Task 1.
- Add `integral_provenance(module: BackendModule) -> dict[str, object]` to `integral.py`. For integral-bearing modules return `{'analog_integral_strategy': 'zero-origin-integral-modulo-v1', 'generated_integrals': [...]}`; otherwise return `{}`.
- Each generated-integral entry contains `helper_name`, `ir_expr_id`, `origin_id`, and `span` serialized using the project's existing source-span representation.
- Add these keys to `origin-map.json` and compiled/completed project manifests. Preserve existing symbol aliases and ports; helpers are backend state, not new DES symbols. Derive metadata from the same lowered analog model that renders `model.va`.

- [x] **Step 1: Add failing provenance tests.** `test_compiled_cdr_records_integral_strategy`, `test_completed_project_records_integral_strategy`, `test_two_instances_map_helpers_to_correct_origins`, and `test_nonintegral_project_keeps_existing_manifest_contract`. Compile the frozen source twice and assert identical model/origin bytes; resolve every helper's origin to the VCO instance and span. Use existing mocked simulation infrastructure for the completed manifest test, without claiming physical acceptance. Assert no helper enters event state and legacy projects acquire no spurious strategy.
- [x] **Step 2: Run RED.** `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_cdr_integral_provenance.py tests/integration/test_project_cli.py` must reproduce absent metadata.
- [x] **Step 3: Implement shared provenance serialization and project publication integration.** Both compile and simulate use Task 1 metadata, not source scanning. Update backend behavior documents to the approved correction and link ADR-020; describe the finite-horizon qualification limit and preserved native failure.
- [x] **Step 4: Run GREEN.** Run Step 2 plus `PYTHONPATH=src:. python3 -m pytest -q tests/backend/test_provenance.py tests/benchmarks/test_cdr_observations.py tests/docs`. Confirm artifact determinism and no legacy contract drift.
- [x] **Step 5: Commit.** `git commit -m "feat: record generated CDR integral strategy and origins"` after staging only Task 2 changes.

### Task 3: Qualify the Actual Generated Analog Model

**Files:** Create `tests/backend/test_cdr_lowered_vco.py`, `tests/backend/test_cdr_lowered_vco_shared.py`, `tests/backend/cdr_vco_probe.py`. Retain `tests/backend/test_cdr_native_vco.py` unchanged.

**Interfaces:**
- Test helper `compile_probe(tmp_path: Path, source_text: str) -> tuple[BackendModule, Path]` builds a minimal project through production elaboration/IR/lowering/rendering and compiles the generated Verilog-A, returning the model and OSDI path. Keep helpers in tests; do not handwrite the corrected expression as the DUT.
- Use existing `NgspiceAnalogAdapter.initialize`, `advance(limit: Fraction)`, and `close` for shared probes; existing model-output proof binds clock nodes.
- Analytic expectations derive from the independent integral formula, never from generated text or DUT samples.

- [x] **Step 1: Add physical tests.** `test_generated_vco_initial_phase_and_four_edges`, `test_generated_vco_frequency_and_modulus_cases`, `test_generated_vco_full_horizon`, and `test_generated_vco_shared_pause_and_feedback`. Test initial low clock for 0.6 cycles, four crossings at (.4,.9,1.4,1.9)/995e6 over 2 ns; use the existing 4 ps diagnostic bound at a 2 ps step. Parameterize constant, ramped, zero, negative frequency, modulus 2, and initial phase -0.4/1.2. Expose phase through a test-only source contribution and compare its modulo analytic integral. Stream long-probe analysis to avoid retaining millions of Python rows. At 4.096 us assert exactly 8151 transitions and phase near 0.12 with independently justified trace-precision error accounting; do not reuse rounded sample times as the integration oracle.
- [x] **Step 2: Run the batch prerequisite.** Under `localhost/amsforge-cdr:working`, mount the checkout with `PYTHONPATH=/workspace/src:/workspace`, set `AMSFORGE_REQUIRE_NGSPICE_COSIM=1`, and run `python3 -m pytest -q tests/backend/test_cdr_lowered_vco.py`. Any missing tool is a failure. Record the image identity and raw traces. This existing image is diagnostic until a fresh image is built in Task 4.
- [x] **Step 3: Run shared stop/resume and feedback tests.** Run `tests/backend/test_cdr_lowered_vco_shared.py` in that profile using the verified storage library. Pause before and after first wrap (0.99 ns/1.02 ns), near successive threshold crossings, and repeatedly with the configured 1 ps step. Drain crossing arrivals and retain both polarities. Apply a control change during a pause and compare the piecewise analytic integral; phase must not reset. Bound edge error by the configured solver step, accounting separately for serialization precision, and never widen the CDR numerical budget.
- [x] **Step 4: Retain raw native characterization.** Run `tests/backend/test_cdr_native_vco.py` separately, save its complete failing output and installed tool identities, and explicitly label it as the known native-path defect. Do not xfail the corrected-model tests. If generated-model tests fail, diagnose before proceeding; do not patch frontend semantics or solver budgets.
- [x] **Step 5: Commit.** `git commit -m "test: qualify generated CDR analog phase and pause behavior"` after reviewing physical evidence and staging only the new test files.

### Task 4: Full Frozen CDR Execution and Acceptance Evidence

**Files:** Modify `tests/integration/test_cdr_physical.py`, `tests/integration/test_project_cli.py`, `docs/acceptance/cdr-source-execution.md`, `docs/CDR_BENCHMARK.md`, `docs/DEVELOPMENT_HANDOFF.md`, and `README.md`. Retain ignored raw evidence under the existing `.superpowers/sdd/2026-09-29-m4-verilog-ams-cdr-execution/` ledger directory.

**Interfaces:**
- Consume Task 2 manifest fields and Task 3 qualified generated model.
- Keep the public `simulate --project ... --until-tick 4096000000` interface and observation artifact names.
- Extend the physical gate to run twice in distinct fresh destinations, validate both manifests, and compare complete observation bytes/hashes. Do not compare destination-specific manifest paths as deterministic output.

- [x] **Step 1: Extend acceptance assertions and negative tests.** Require the recorded strategy, VCO helper origin, exact rational horizon, 4097 finite Vctrl samples including both endpoints, all six declared binary signals, one recovered-data decision per rising clock, tool/library/container identities, and correct artifact hashes. Add `test_cdr_nonfinite_observation_publishes_no_success` and `test_cdr_missing_endpoint_publishes_no_success` using existing failure injection/mocked publication infrastructure. A failed second physical run must fail acceptance even if the first passed.
- [x] **Step 2: Run focused regressions.** `PYTHONPATH=src:. python3 -m pytest -q tests/integration/test_project_cli.py tests/benchmarks/test_cdr_observations.py tests/benchmarks/test_cdr_frozen.py tests/backend/test_cdr_integral_lowering.py tests/backend/test_cdr_integral_provenance.py`. Any earlier incomplete wiring/observation behavior uncovered here must be resolved within its existing contract.
- [x] **Step 3: Build a fresh pinned profile and run both full physical gates.** Use the unchanged `docker/Dockerfile.ci`, with the exact source revision and dirty-state build arguments recorded. Run Task 3 generated-model tests and `tests/integration/test_cdr_physical.py` with mandatory-tool mode. Preserve commands, image digest, shared-library hash/capability, raw outputs, wall time, peak memory, and failure diagnostics. Verify frozen hashes before and after execution. Enforce the unchanged 1800 s timeout; do not treat a short failure as full-run performance evidence.
- [x] **Step 4: Run the broader regression.** `PYTHONPATH=src:. python3 -m pytest -q tests/frontend tests/ir tests/runtime tests/backend tests/bridges tests/benchmarks tests/integration/test_project_cli.py tests/docs --ignore=tests/backend/test_cdr_native_vco.py`. Run native characterization separately as in Task 3. Report optional host-tool skips and physical mandatory results separately. Request an independent whole-change review if a review tool is available; otherwise report self-review explicitly.
- [x] **Step 5: Update measured status and commit.** Update acceptance, handoff, benchmark status, and README only according to actual full-run results. Keep native failure evidence and finite-horizon limits. Record completion only if both full runs and required gates passed. Check frozen inputs and `git diff --check`; commit with `git commit -m "test: accept frozen CDR source execution with qualified integral lowering"` only on actual acceptance, otherwise use an accurate failure-record message.

## Plan Self-Review and Handoff

The four tasks cover backend state generation, original identity/provenance,
conditional evaluation restrictions, numerical/paused physical qualification,
full frozen execution, deterministic repetition, atomic failure, and documentation.
All five Review Focus cases have named owning tests. Production changes remain
inside backend lowering and project artifact orchestration; frontend/IR language
support and frozen inputs are unchanged. No product implementation is authorized
by this planning artifact alone. User review of this plan precedes execution;
retain the existing inline execution method because no subagent tool is available.
