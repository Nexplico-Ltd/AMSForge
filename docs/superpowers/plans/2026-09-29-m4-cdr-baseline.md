# M4 Independent CDR Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Freeze a source-defined, independently generated 1 Gb/s behavioral CDR baseline and numerical policy before any AMSForge CDR run.

**Architecture:** Keep benchmark code under `benchmarks/cdr`, separate from product compiler/runtime packages. A deterministic PRBS and PD event model drives an independently integrated charge-pump/RC/VCO loop; strict measurement and generation modules publish candidate goldens, convergence evidence, and provenance. The intended Verilog-AMS source project is captured with the baseline, while product compilation and physical execution remain later M4 work.

**Tech Stack:** Python 3.11+, standard library (`fractions`, `math`, `json`, `hashlib`, `pathlib`), pytest, Verilog-AMS fixture files.

**Spec:** `docs/superpowers/specs/2026-09-29-m4-cdr-baseline-design.md`

## Global Constraints

- Initial scenario: deterministic 7-bit PRBS, 1 Gb/s NRZ, no jitter, unity analog channel, nonzero initial frequency and phase offsets.
- Reference follows event PRBS/D2A, analog input and slicer, event Alexander PD, analog charge pump/RC/VCO, and A2D recovered-clock extraction.
- Reference modules may import standard-library code and each other, but never `amsforge` or DUT outputs.
- Every numeric setting, ordering rule, bit latency, comparison budget, and observed uncertainty is committed before running the DUT CDR.
- Generator creates a new candidate directory and never rewrites tracked goldens or policy.
- Solver controls, same-time tolerance, and waveform comparison budgets remain distinct.
- Source and docs are English. Unsupported DUT constructs remain visibly unsupported until separately implemented with source-located diagnostics.

## File map

- `benchmarks/cdr/source/*.vams`, `project.json`: intended source hierarchy and explicit project manifest; no execution claim in this checkpoint.
- `benchmarks/cdr/scenario.json`: versioned stimulus, physics, initial state, time grid, and event ordering.
- `benchmarks/cdr/reference/prbs.py`: deterministic PRBS and exact NRZ transition generator.
- `benchmarks/cdr/reference/pd.py`: Alexander sampling state and UP/DN event rules.
- `benchmarks/cdr/reference/analog.py`: independent pump/filter equations, phase integration, and crossing solver.
- `benchmarks/cdr/reference/loop.py`: orders events and analog advances; returns typed trace records.
- `benchmarks/cdr/measure.py`: strict trace validation and six metric families.
- `benchmarks/cdr/reference/generate.py`: new-directory candidate generation, refinement, canonical serialization, and hashes.
- `benchmarks/cdr/stimulus.json`, `policy.json`, `reference/provenance.json`, `reference/golden/*`, `reference/convergence.json`: reviewed frozen acceptance inputs.
- `benchmarks/cdr/README.md`: equations, source-to-reference mapping, scenario values, regeneration, limits.
- `tests/benchmarks/test_cdr_*.py`: focused semantics, corruption, convergence, and frozen-input checks.

## Review Focus

1. PRBS all-zero seed or wrong bit order: reject the seed and detect a changed expected sequence in Task 1.
2. Coincident data/clock transitions: use one documented priority and test the exact UP/DN result in Task 3.
3. Crossing at an integration-step endpoint or two crossings in one step: emit each crossing once or fail on unresolved crossing in Task 3.
4. Truncated, duplicated, nonfinite, or phase-shifted golden records: reject with a named input error in Task 4.
5. Existing output path or stale provenance hash: preserve existing files in Task 5 and fail frozen-input verification in Task 6.

---

### Task 1: Freeze scenario shape, intended source, and PRBS

**Files:**
- Create: `benchmarks/cdr/scenario.json`, `benchmarks/cdr/project.json`, `benchmarks/cdr/source/cdr_top.vams`, `benchmarks/cdr/source/prbs.vams`, `benchmarks/cdr/source/alexander_pd.vams`, `benchmarks/cdr/source/charge_pump.vams`, `benchmarks/cdr/source/loop_filter.vams`, `benchmarks/cdr/source/vco.vams`, `benchmarks/cdr/reference/prbs.py`, `benchmarks/cdr/README.md`
- Test: `tests/benchmarks/test_cdr_prbs.py`, `tests/benchmarks/test_cdr_scenario.py`

**Interfaces:**
- Consumes: none.
- Produces: `load_scenario(path: Path) -> Scenario` and `prbs_events(scenario: Scenario) -> tuple[BitEvent, ...]` in `reference/prbs.py`; immutable `Scenario` and `BitEvent` dataclasses defined there. `BitEvent` carries exact `Fraction` time, bit index, binary value, and NRZ voltage. Later tasks consume these names.

- [ ] **Step 1: Write failing tests.** In `test_cdr_prbs.py`, assert the selected nonzero seed emits a pinned first 16 bits, returns to the seed after exactly 127 shifts, emits transitions on exact 1 ns boundaries, and rejects zero seed. In `test_cdr_scenario.py`, assert the JSON has exactly one 1 Gb/s jitter-free scenario with nonzero frequency/phase offsets, finite positive physical settings, explicit ordering and project source list; a changed bit order must fail the pinned-bit assertion.
- [ ] **Step 2: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_prbs.py tests/benchmarks/test_cdr_scenario.py`.** Expect failure before implementation.
- [ ] **Step 3: Implement scenario parsing, exact PRBS generation, and the intended source project.** Record one polynomial, shift direction, output tap, seed, NRZ levels, initial phase/frequency, source hierarchy, and timing contract in `scenario.json` and README. Source files express that contract without pretending unsupported syntax executes today. Use no product imports in the reference.
- [ ] **Step 4: Run the two focused test files.** Expect pass; inspect project/source alignment and exact 127-bit period.
- [ ] **Step 5: Commit.** `git add benchmarks/cdr tests/benchmarks/test_cdr_prbs.py tests/benchmarks/test_cdr_scenario.py && git commit -m "feat: define CDR scenario and deterministic PRBS"`

### Task 2: Independent Alexander PD

**Files:**
- Create: `benchmarks/cdr/reference/pd.py`
- Modify: `benchmarks/cdr/README.md`, `benchmarks/cdr/scenario.json`
- Test: `tests/benchmarks/test_cdr_pd.py`

**Interfaces:**
- Consumes: `BitEvent` and `Scenario` from Task 1.
- Produces: `AlexanderPD.consume(time: Fraction, kind: str, value: int) -> tuple[PulseEvent, ...]`; `PulseEvent(time: Fraction, signal: str, value: int)` is an immutable dataclass. `kind` is `data` or `clock`; `signal` is `up` or `dn`.

- [ ] **Step 1: Write failing tests.** Pin the documented early/center/late sampling truth table for all binary triplets, no-transition behavior, UP/DN polarity for an early and late clock, and pulse reset behavior. Assert event times and order, not only counts.
- [ ] **Step 2: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_pd.py`.** Expect failure.
- [ ] **Step 3: Implement the state machine and document the complete truth table.** Fix edge polarity, initial sample state, pulse duration/reset, and simultaneous sample rule in `scenario.json`; PD must not infer missing samples or create overlapping undefined pulses.
- [ ] **Step 4: Run the focused file.** Expect pass.
- [ ] **Step 5: Commit.** `git add benchmarks/cdr tests/benchmarks/test_cdr_pd.py && git commit -m "feat: add independent Alexander detector reference"`

### Task 3: Analog reference and deterministic loop

**Files:**
- Create: `benchmarks/cdr/reference/analog.py`, `benchmarks/cdr/reference/loop.py`
- Modify: `benchmarks/cdr/README.md`, `benchmarks/cdr/scenario.json`
- Test: `tests/benchmarks/test_cdr_analog.py`, `tests/benchmarks/test_cdr_loop.py`

**Interfaces:**
- Consumes: `Scenario`, `BitEvent`, `prbs_events` (Task 1), `AlexanderPD`, `PulseEvent` (Task 2).
- Produces: `simulate_reference(scenario: Scenario, step_seconds: Fraction) -> ReferenceRun` in `loop.py`; `ReferenceRun` contains ordered input, slicer, recovered-clock, UP/DN, and recovered-data events plus fixed-grid `(time, vctrl, phase)` observations. `advance_analog(state: AnalogState, to_time: Fraction, current_amperes: float, scenario: Scenario, max_step_seconds: Fraction) -> tuple[AnalogState, tuple[Crossing, ...]]` lives in `analog.py`.

- [ ] **Step 1: Write failing tests.** Check charge-pump polarity, a constant-current RC analytic subcase, constant-voltage VCO crossing times, nonzero initial phase/frequency, analog NRZ slicer threshold behavior, and recovered-bit sampling. Check a crossing exactly at a step boundary and rejection of an unresolved double crossing. Pin one simultaneous data/clock case through the full loop and assert event priority. Assert complete horizon and monotone trace times.
- [ ] **Step 2: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_analog.py tests/benchmarks/test_cdr_loop.py`.** Expect failure.
- [ ] **Step 3: Implement independent ODE and event coordination.** Integrate pump/filter state and VCO phase with a fixed-step RK4 reference, split steps at stimulus/PD events and observation times, bracket each recovered-clock crossing, and bisect to the configured crossing resolution. Apply the configured slicer threshold to the analog NRZ node and sample recovered data at the documented clock phase. Stop integration at each crossing before processing its PD and pump consequences. The loop coordinates exact-time event priority and fails on ambiguous multiple crossings or nonfinite state. Document equations, event priority, and crossing resolution.
- [ ] **Step 4: Run the two focused test files.** Expect pass.
- [ ] **Step 5: Commit.** `git add benchmarks/cdr tests/benchmarks/test_cdr_analog.py tests/benchmarks/test_cdr_loop.py && git commit -m "feat: add independent CDR analog loop reference"`

### Task 4: Strict CDR measurements

**Files:**
- Create: `benchmarks/cdr/measure.py`, `benchmarks/cdr/policy.json`
- Modify: `benchmarks/cdr/README.md`
- Test: `tests/benchmarks/test_cdr_measure.py`

**Interfaces:**
- Consumes: `ReferenceRun` (Task 3) serialized as canonical event and waveform records; `policy.json` defines horizon, UI, lock windows, pairing, pipeline delay, units, and budgets.
- Produces: `measure_cdr(events_path: Path, waveforms_path: Path, stimulus_path: Path, policy: dict) -> dict` with acquisition, frequency, phase, Vctrl, activity, and recovered-data families.

- [ ] **Step 1: Write failing tests.** Pin window boundary inclusion, earliest persistent acquisition, frequency ppm, signed phase bias and peak/percentile rule measured from recovered sampling edges to the paired data transitions, voltage grid alignment, UP/DN count and duration, fixed bit latency, and zero-error calculation. Reject truncated, duplicate, nonfinite, out-of-range, and shifted-PRBS records, with named input errors. Assert no valid lock report from insufficient post-acquisition bits.
- [ ] **Step 2: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_measure.py`.** Expect failure.
- [ ] **Step 3: Implement strict parsers and measurements.** Define exact edge pairing and outlier behavior in policy. Record solver, event-time, and waveform policies separately. Write comparison budgets as provisional independent engineering limits; final values are frozen by Task 6 before DUT execution.
- [ ] **Step 4: Run the focused file.** Expect pass.
- [ ] **Step 5: Commit.** `git add benchmarks/cdr tests/benchmarks/test_cdr_measure.py && git commit -m "feat: measure CDR lock and data recovery strictly"`

### Task 5: Candidate generation and provenance

**Files:**
- Create: `benchmarks/cdr/reference/generate.py`
- Modify: `benchmarks/cdr/README.md`
- Test: `tests/benchmarks/test_cdr_generate.py`

**Interfaces:**
- Consumes: `load_scenario`, `simulate_reference`, `measure_cdr` (Tasks 1, 3, 4).
- Produces: `generate(output: Path, scenario_path: Path, policy_path: Path) -> dict`; creates versioned stimulus, candidate nominal and two finer runs, canonical golden data, per-run measurements, refinement comparisons, source/input SHA-256, and convergence report in a new directory.

- [ ] **Step 1: Write failing tests.** Use a short deterministic fixture to assert canonical bytes across clean reruns, exact source/input hashes, three distinct step sizes, separate convergence metrics for all six measurement families, and no file changes when output exists. Reject stale or missing inputs.
- [ ] **Step 2: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_generate.py`.** Expect failure.
- [ ] **Step 3: Implement candidate generation.** Write into a new directory; hash the source project, scenario, policy, reference modules, and measurement code, and record Python/tool identity. Fail the candidate gate on nonlock, nonconvergence, missing postlock bits, edge-count mismatch, or budget inconsistency. Runtime/host timestamps may appear only outside canonical golden bytes.
- [ ] **Step 4: Run the focused file.** Expect pass.
- [ ] **Step 5: Commit.** `git add benchmarks/cdr tests/benchmarks/test_cdr_generate.py && git commit -m "feat: generate independent CDR candidates and provenance"`

### Task 6: Freeze the reviewed baseline

**Files:**
- Create: `benchmarks/cdr/stimulus.json`, `benchmarks/cdr/reference/golden/nominal.json`, `benchmarks/cdr/reference/convergence.json`, `benchmarks/cdr/reference/provenance.json`, `tests/benchmarks/test_cdr_frozen.py`
- Modify: `benchmarks/cdr/policy.json`, `benchmarks/cdr/README.md`, `docs/CDR_BENCHMARK.md`, `docs/ROADMAP.md`

**Interfaces:**
- Consumes: Task 5 candidate directory and all prior modules.
- Produces: committed immutable CDR baseline and `test_cdr_frozen.py` checks that bind policy, source, stimulus, reference, golden, and convergence hashes.

- [ ] **Step 1: Generate candidates into a new private directory.** Use the documented command with nominal and two finer steps; inspect lock, all six metrics, crossing refinement, and acquisition resolution. Adjust only reference/scenario defects or pre-DUT scenario choices, rerun focused tests, and record the reason for each change.
- [ ] **Step 2: Write failing frozen-input tests.** Check every hash, a clean canonical regeneration, positive uncertainty envelopes, comparison budgets greater than their documented uncertainty margins and no larger than committed engineering limits, and rejection of one altered policy/golden byte.
- [ ] **Step 3: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_frozen.py`.** Expect failure until reviewed candidates and policy are promoted.
- [ ] **Step 4: Promote the validated candidate and finalize policy.** Commit exact scenario values, lock thresholds, numerical budgets, tool identity, uncertainty rationale, and source hashes. Update `CDR_BENCHMARK.md` and `ROADMAP.md` to say that the baseline is frozen while physical CDR/verify/report acceptance remains pending.
- [ ] **Step 5: Run `PYTHONPATH=src:. pytest -q tests/benchmarks/test_cdr_*.py` and the broader regression suite when practical.** Expect pass; `git diff --check` must pass. Do not regenerate goldens from a DUT result.
- [ ] **Step 6: Commit.** `git add benchmarks/cdr tests/benchmarks/test_cdr_frozen.py docs/CDR_BENCHMARK.md docs/ROADMAP.md && git commit -m "test: freeze independent CDR baseline and policy"`

## Execution boundary

Stop after Task 6. A later plan covers product source compilation, analog VCO/A2D support as needed, public `verify`/`report`, and pinned Docker/Podman M4 acceptance. Do not claim v0.4 MVP completion from the independent baseline alone.
