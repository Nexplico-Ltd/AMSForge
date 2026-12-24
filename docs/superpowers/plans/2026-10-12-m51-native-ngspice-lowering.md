# M5.1 Native ngspice Lowering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish which built-in XSPICE mappings preserve AMSForge semantics and measure qualified native execution against external co-simulation.

**Architecture:** Characterize the locked runtime before implementing native translations. Pure lowering consumes validated IR and explicit bindings; isolated native execution and a repository harness capture evidence. Unsupported or unobservable mappings take an explicit no-go path.

**Tech Stack:** Python >=3.11, standard library, existing AMSForge/Lark services, pinned ngspice 44.2 with XSPICE and OSDI, existing OpenVAF, pytest, Linux, Docker and Podman.

**Spec:** `docs/superpowers/specs/2026-10-12-m51-native-ngspice-lowering-design.md`

## Global Constraints

- The first workload set is RC feedback and simple edge-triggered fixtures.
- Event-time equality tolerance remains zero where configured zero.
- Warm up each engine once, then collect five measured pairs per workload/density, alternating engine order.
- Use three predetermined event-density levels, 1x, 10x, and 100x, with a fixed horizon and exact tick period.
- No resampling, fabricated phase/delta records, weakened tolerances, or changed golden data may make a failed comparison pass.
- Selecting native must fail clearly on ineligibility; no silent fallback.
- Frontend and public IR/configuration schemas remain unchanged.
- Custom code models, new native patches, and a simulator upgrade are outside this design.
- Missing waveform policy means unavailable qualification, not an implicit new tolerance.
- Generated binaries and bulk run data stay outside Git.
- Project documents, code comments, configuration, and commits use English.

## Review Focus

- A capability report for another library/model binary must not authorize execution: pin with Task 1's identity-mismatch test.
- Case-insensitive source aliases and reversed terminal polarity must not replace the wrong deck card: pin with Task 3's binding tests.
- Uninitialized integer state and repeated same-value assignments must not disappear into native binary state changes: pin with Tasks 2 and 5's observation tests.
- Concurrent destination creation and worker timeout must preserve existing outputs and terminate descendants: pin with Task 4's publication/lifecycle tests.
- Threads or descendants disappearing during resource collection must not produce a falsely complete context-switch total: pin with Task 6's accounting tests.

## Execution setup and dependency order

At execution time read the spec, AGENTS.md, README, PRD, architecture, relevant
IR/subset specifications, and tests. Use the worktree skill to detect an
existing isolated checkout or create one. Record the engineering task template
before coding. This planning commit stays on the current branch; implementation
is a separately reviewed stage.

Sequence: Task 1 -> Task 2 -> capability gate -> Tasks 3 and 5 -> Task 4 ->
Task 6 -> Task 7 -> Task 8. Task 5's comparison code can be implemented before
Task 4; its physical comparisons require Task 4. Every task follows a failing
meaningful test, minimal implementation, passing focused tests, and a small
commit. Do not run container builds per unit-test step.

If Task 2 establishes a decisive blocker for every initial candidate, complete
Task 3's rejection path, Task 7's native rejection interface, and Task 8's
no-go evidence. Skip native execution and qualified performance tasks, recording
why. This closes the investigation without claiming the full M5.1 exit criteria.
An unavailable capability or comparison policy is not successful qualification.

## File structure and shared interfaces

New backend modules:

- `src/amsforge/backends/ngspice/native_evidence.py`: immutable experimental
  identity, capability, observation, source-map, and report types; strict codecs.
- `native_capability.py`: isolated model probes and evidence binding.
- `native_lower.py`: eligibility, native graph generation, explicit deck binding.
- `native_run.py`: isolated execution, raw observations, atomic publication.
- `native_compare.py`: semantic/numerical comparisons; no timing thresholds.
- `native_measure.py`: resource/call counters and repeatable experiment summary.
- `native_experiment.py`: captured inputs, both-engine orchestration, harness API.
- `scripts/m51-native-ngspice.py`: thin argparse entry point with explicit engine.

Types live in `native_evidence.py`, use frozen dataclasses and tuple fields, and
have no mutable shared defaults. Exact time is `Fraction`, recorded doubles keep
`Fraction.from_float` identity, and finite values are checked at input boundaries.
Experimental JSON uses `schema_version="1.0"`, canonical sorted keys, and strict
required/unknown-field handling. The module defines:

- `NativeIdentity(library_path: str, library_sha256: str, model_hashes: tuple[tuple[str, str], ...], revision: str, configure_args: tuple[str, ...])`.
- `ProbeResult(name: str, status: str, obligations: tuple[str, ...], artifact_hashes: tuple[tuple[str, str], ...], reasons: tuple[str, ...])`; status is `pass`, `fail`, or `unavailable`.
- `CapabilityEvidence(identity: NativeIdentity, probes: tuple[ProbeResult, ...], observation_fields: tuple[str, ...])`.
- `NativeDiagnostic(code: str, message: str, span: SourceSpan | None, config_path: str | None, pointer: str | None)`.
- `NativeSourceMap(ir_id: str | None, bridge_id: str | None, span: SourceSpan | None, origin_id: str | None, native_name: str)`.
- `NativeArtifacts(files: tuple[tuple[str, bytes], ...], source_map: tuple[NativeSourceMap, ...], identity: NativeIdentity)`.
- `NativeEligibility(eligible: bool, diagnostics: tuple[NativeDiagnostic, ...])`.
- `Observation(time: Fraction, kind: str, symbol: str, value: int | float | None, initialized: bool, phase: str | None, delta: int | None, sequence: int | None, evidence_ref: str)`.
- `ExecutionEvidence(engine: str, identity: NativeIdentity, observations: tuple[Observation, ...], final_time: Fraction, artifact_hashes: tuple[tuple[str, str], ...])`.
- `ComparisonPolicy(event_tolerance: Fraction, waveform_atol: float | None, waveform_rtol: float | None, policy_path: str | None, policy_sha256: str | None)`; accept only applicable pre-existing policy bytes, or leave waveform limits absent.
- `ComparisonResult(status: str, checks: tuple[tuple[str, str, str], ...])`; status is `pass`, `fail`, or `unqualified`, check status is `pass`, `fail`, or `unavailable`.
- `RunMeasurement(engine: str, workload: str, density: int, repetition: int, phase_seconds: tuple[tuple[str, float], ...], user_cpu_seconds: float, system_cpu_seconds: float, peak_rss_bytes: int, counters: tuple[tuple[str, int | None], ...], coverage: tuple[str, ...])`.
- `ExperimentInputs(source_path: str, source_bytes: bytes, bridge_path: str, bridge_bytes: bytes, deck_path: str, deck_bytes: bytes, until_tick: int, library_path: Path, output_dir: Path)`.

Do not make `ProbeResult.status=pass` alone an authority to translate: Task 2
must bind all required obligations and observations to stored raw evidence.
Plan test examples use fixture builders defined in their named test file.

### Task 1: Reproducible capability probes and strict evidence

**Files:** Create `native_evidence.py`, `native_capability.py`,
`tests/backend/test_native_capability.py`, `tests/backend/native_capability_probe.py`,
and `tests/backend/fixtures/native_xspice/` input decks.
Modify container packaging only if installed built-in model libraries are missing.

**Interfaces:** Produce `probe_capabilities(library_path: Path, output_dir: Path, *, timeout_seconds: float) -> CapabilityEvidence`,
`validate_capability(evidence: CapabilityEvidence, library_path: Path) -> None`,
`serialize_capability(evidence: CapabilityEvidence) -> bytes`, and
`parse_capability(data: bytes) -> CapabilityEvidence`.

- [ ] Write `test_identity_mismatch_rejected` (changed library or model hash
  raises `ValueError`), `test_probe_unknown_model_is_unavailable` (never pass),
  and `test_capability_codec_rejects_duplicate_keys_and_nonfinite`.
  Assert round-trip equality and deterministic bytes for valid evidence.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_capability.py -q`;
  expect new tests to fail before implementation.
- [ ] Implement strict codecs and isolated probes for ADC, DAC, and DFF model
  availability. Record native source lock, model libraries, parameter readback,
  raw logs and deck hashes. Use argument-list subprocesses and timeouts; load
  one ngspice library per child process. No host simulator substitution.
- [ ] Run the focused command; expect all unit tests to pass. Run the probe in
  the pinned container with `--library /opt/amsforge/tools/ngspice-storage/lib/libngspice.so
  --output-dir /artifacts/m51-capability`; expect complete evidence with explicit
  pass/fail/unavailable results, not necessarily supported mappings.
- [ ] Commit exact new files and any required built-in packaging change with
  `feat: characterize pinned XSPICE model availability`.

### Task 2: Semantic characterization and full construct inventory

**Files:** Extend `native_capability.py` and probe fixture directory; create
`tests/backend/test_native_characterization.py`,
`tests/integration/test_container_native_capability.py`, and
`docs/acceptance/m51-native-mapping.md`.

**Interfaces:** Consume Task 1 evidence; produce
`qualified_mappings(evidence: CapabilityEvidence) -> frozenset[str]` with keys
`a2d_binary`, `d2a_binary`, `posedge_constant`, `posedge_capture` only when every
associated obligation is evidenced. This function checks evidence completeness;
it does not certify arbitrary circuits from a single passing deck.

- [ ] Add `test_missing_ordering_evidence_disqualifies_edge_mapping`,
  `test_positive_minimum_delay_disqualifies_zero_delay_mapping`,
  `test_initial_unknown_differs_from_uninitialized_integer`, and
  `test_repeated_same_value_assignment_requires_dispatch_evidence`.
  Assert no qualified key for each incomplete/non-equivalent probe set.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_characterization.py -q`;
  expect failure, then implement obligation checking and additional minimal probes.
- [ ] Probe threshold equality and hysteresis band initialization, direction
  filtering, inverted/negative voltage/current maps, zero rise/fall and DFF
  propagation delays, coincident data/clock, repeated edges, and same-time limits.
  Inspect pinned native implementation when needed. Verify event observation
  APIs/output against raw evidence; shared analog `SendData` alone is not proof
  of digital delta or repeated assignment visibility.
- [ ] Inventory every supported IR construct and bridge policy using current
  specs/builders/validators. Write supported/conditional/unsupported rows with
  reasons, source/probe references, exact identities and manual hash/sections.
  Mark unsatisfied observation or numerical obligations explicitly.
- [ ] Run focused characterization tests and
  `AMSFORGE_REQUIRE_NATIVE_XSPICE=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_native_capability.py -q`.
  The new integration module must fail on absent required engines and validate
  two runs per Docker/Podman, preserving real failures as failed probe results.
- [ ] Commit with `feat: qualify native mapping obligations and record blockers`.
- [ ] Evaluate the capability gate from saved evidence. Record remaining paths;
  follow the no-go branch if all initial mappings are blocked.

### Task 3: Pure eligibility and deterministic native lowering

**Files:** Create `native_lower.py`, `tests/backend/test_native_lower.py`, and
minimal edge source/config/deck fixtures under `tests/integration/fixtures/native_xspice/`.

**Interfaces:** Consume IRModule, BridgeConfiguration, and Task 2 evidence;
produce `check_native_eligibility(module: IRModule, config: BridgeConfiguration, deck_bytes: bytes, evidence: CapabilityEvidence) -> NativeEligibility`
and `lower_native(module: IRModule, config: BridgeConfiguration, deck_bytes: bytes, evidence: CapabilityEvidence) -> NativeArtifacts`.
On refusal `lower_native` raises `NativeLoweringError(diagnostics)` defined here.
Initial-state setup is eligible only when its source execution semantics have
an evidenced native equivalent; a declaration default or DFF `ic` is not a
substitute for an observable `initial` assignment.

- [ ] Write `test_unsupported_delay_retains_source_span`,
  `test_unqualified_mapping_rejected`, `test_case_alias_binding_rejected`, and
  `test_reversed_source_polarity_preserved_or_rejected`. Assert refusal preserves
  span or config pointer and never changes native eligibility of normal backend.
- [ ] Add `test_native_graph_is_deterministic_and_preserves_origin_ids` for a
  synthetic complete evidence fixture. Assert same bytes twice, retained IR IDs,
  source spans/origins and bridges, and no accidental extra circuit loading.
  Synthetic evidence only unit-tests lowering; it cannot authorize physical runs.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_lower.py -q`;
  expect failures, then implement revalidation using `validate_ir`, existing
  mixed partition/config equality checks and testbench validation helpers.
- [ ] Implement only Task 2's evidenced parameter mappings. Reject nonbinary
  domains, NBA/delays/trigger lists, ambiguous ties, unsupported directions/maps,
  sampled-real inputs, unsafe nullable initialization, or unbounded feedback.
  Validate bridge endpoints and original source terminals before privately
  replacing exact EXTERNAL cards. Reuse analog lowering and stable names.
  If the gate failed, implement complete rejection and no speculative renderer.
- [ ] Run focused tests plus `tests/ir/test_mixed_ir.py` and
  `tests/runtime/test_extended_triggers.py`; expect no reference regressions.
- [ ] Commit with `feat: add explicit native eligibility and lowering boundary`.

### Task 4: Isolated native execution and evidence publication

**Files:** Create `native_run.py`, `tests/backend/test_native_run.py`, and
`tests/backend/native_run_worker.py`. Extend `shared.py` only for a demonstrated
available digital observation ABI; cover any change in `test_ngspice_shared.py`.

**Interfaces:** Consume Task 3 artifacts; produce
`run_native(artifacts: NativeArtifacts, *, library_path: Path, model_path: Path, horizon: Fraction, max_step_seconds: Fraction, output_dir: Path, timeout_seconds: float) -> ExecutionEvidence`.
Skip this task if no complete executable mapping survives.
Implement strict `serialize_execution(evidence: ExecutionEvidence) -> bytes`
and `parse_execution(data: bytes) -> ExecutionEvidence` in `native_evidence.py`,
including validation of exact times, nullable initialization, and artifact hashes.

- [ ] Write `test_native_timeout_terminates_descendants`,
  `test_destination_race_preserves_existing_directory`,
  `test_missing_digital_observations_prevents_success`, and
  `test_unknown_or_nonfinite_output_prevents_success` using controlled workers.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_run.py -q`;
  expect failures, then implement subprocess ownership, bounded deadlines,
  actual model/library revalidation, and private staging with
  `_publish_new_directory` for final publication.
- [ ] Load existing analog OSDI and explicit built-in models; capture native
  events using Task 2's proven observation method. Preserve double timestamps
  and initialization visibility. Never call EventSession to invent native
  assignments. Apply verified native same-time limits; fail if unenforceable.
  In normal native transient execution do not issue Python stops per digital event.
- [ ] Run focused tests plus changed shared-layer tests; expect passing cleanup,
  publication and observation cases. Perform a qualified physical fixture run;
  verify raw observations and saved capability/source-map hashes.
- [ ] Commit with `feat: execute qualified native decks with atomic evidence`.

### Task 5: Semantic comparison without hidden numeric policies

**Files:** Create `native_compare.py` and `tests/backend/test_native_compare.py`.

**Interfaces:** Produce `compare_execution(reference: ExecutionEvidence, native: ExecutionEvidence, policy: ComparisonPolicy) -> ComparisonResult`.
Consume raw execution observations and source mappings; compare only fields
with demonstrable cross-engine meaning, requiring all source obligations.

- [ ] Add `test_zero_tolerance_rejects_neighboring_double_time`,
  `test_repeated_assignment_multiplicity_mismatch_fails`,
  `test_missing_delta_observation_is_unqualified`,
  `test_null_initial_state_is_not_binary_zero`,
  `test_exact_tie_order_mismatch_fails`, and
  `test_absent_waveform_policy_cannot_pass`.
  Assert exact status and a named check explaining each failure/unavailable item.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_compare.py -q`;
  expect failures, then implement exact event comparison and matching-grid
  waveform error calculations without interpolation or guessed limits.
- [ ] Validate policy applicability/hash and distinct event versus waveform
  tolerances. Missing numeric/ordering policy or evidence is `unqualified`;
  known mismatches are `fail`. RC feedback reaction alone cannot make numerical
  qualification pass. Treat invalid records as input errors, not comparisons.
- [ ] Run focused tests; expect passing assertions including a fully qualified
  synthetic matching pair and raw physical mismatch fixtures when available.
- [ ] Commit with `feat: compare native evidence under explicit semantic policy`.

### Task 6: Phase timing, resource accounting, and density experiments

**Files:** Create `native_measure.py`, `tests/backend/test_native_measure.py`,
and `tests/backend/native_workloads.py`.

**Interfaces:** Produce `measure_worker(command: tuple[str, ...], *, engine: str, workload: str, density: int, repetition: int, timeout_seconds: float) -> RunMeasurement`,
`measurement_schedule() -> tuple[tuple[int, int, tuple[str, str]], ...]`, and
`summarize_measurements(rows: tuple[RunMeasurement, ...]) -> bytes`.
The schedule returns 3 densities times 5 measured pairs; warmups are separate.

- [ ] Write `test_schedule_has_five_pairs_per_density_and_alternates`, asserting
  densities `{1, 10, 100}`, 15 pairs and alternating order. Add
  `test_disappearing_thread_marks_accounting_incomplete`,
  `test_parent_switches_not_labeled_whole_job`,
  `test_unavailable_accepted_steps_not_inferred`, and
  `test_non_equivalent_rows_do_not_produce_qualified_speedup`.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_measure.py -q`;
  expect failures, then implement monotonic phase clocks, user/system CPU,
  process-group RSS and thread/child context-switch coverage with stable
  PID/start identities. Reuse supervisor accounting patterns without changing
  its production output contract.
  Workers emit a saved `phases.json` with `schema_version="1.0"` and finite
  nonnegative seconds for `generation`, `compile`, `setup`, `transient`, and
  `publication`; missing phases are unavailable evidence, never zero duration.
- [ ] Count logical boundaries, advance requests, native run/resume commands,
  shared API calls and callbacks through experiment-local wrappers. Keep native
  accepted-step counts separate and unavailable when unsupported. Do not add
  per-event observation stops merely to collect counters.
- [ ] Generate explicit paired edge workloads at fixed horizon/tick period and
  one common max step resolving the shortest pulse. Check native eligibility
  for every generated workload; prohibited source delays cannot be smuggled into
  the native subset. Stimuli belong to the shared deck. Preserve RC separately.
- [ ] Run focused tests and controlled live resource workers; expect accurate
  documented coverage and no qualified ratio for failed/unqualified inputs.
- [ ] Commit with `feat: measure native experiments with explicit accounting`.

### Task 7: Experimental harness and both-engine integration

**Files:** Create `native_experiment.py`, `scripts/m51-native-ngspice.py`,
`tests/backend/test_native_experiment.py`, and
`tests/integration/test_container_native_comparison.py`.

**Interfaces:** Produce `run_experiment(inputs: ExperimentInputs, *, engine: str, capability: CapabilityEvidence) -> ExecutionEvidence`
and `main(argv: list[str] | None = None) -> int` in the script. Require
`--engine external|native --source --bridges --testbench --until-tick
--library --capability --output-dir`. Capture inputs once; compile the analog
model once per paired runtime comparison. Reuse existing frontend/mixed builders,
CosimCoordinator and adapter directly for external execution so counters and
the same analog binary can be supplied without public CLI changes.

- [ ] Add `test_native_rejection_never_calls_external_runner`,
  `test_input_hashes_bind_original_bytes`,
  `test_paths_with_spaces_are_argument_safe`,
  `test_failed_comparison_publishes_failure_status`, and
  `test_invalid_or_failed_execution_never_publishes_success`.
  Assert engine selection, byte identities, return/status correspondence and
  existing-output preservation. CLI exit 0 is successful execution, 1 is native
  ineligibility/execution/comparison failure, 2 is invalid input/invocation.
- [ ] Run `PYTHONPATH=src:. python3 -m pytest tests/backend/test_native_experiment.py -q`;
  expect failures, then implement the thin CLI and captured-input orchestration.
  Report native rejection without fallback even on the all-blocked branch.
  Check eligibility before importing/calling optional native execution or
  measurement modules, so the no-go branch has no dependency on skipped tasks.
- [ ] Normalize external traces into Observation using their saved source
  identities; keep original trace bytes. Save raw native observations alongside
  comparison checks. Do not claim cross-backend byte equality for different
  internal execution traces.
- [ ] Run focused tests. Where qualified, run
  `AMSFORGE_REQUIRE_NATIVE_XSPICE=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_native_comparison.py -q`.
  Require two runs per Docker/Podman and deterministic semantic artifacts;
  exercise RC, edge sampling/constant writes, initialization, inclusive horizon,
  near ties/exact ties and same-time bounds. Unsupported cases must show the
  expected rejection, not a skip hiding a mismatch. No-go branches have an
  explicit expectation of rejection and cannot count as equivalence acceptance.
- [ ] Commit with `feat: expose explicit repository native experiment workflow`.

### Task 8: Qualification, performance evidence, and final decision

**Files:** Update `docs/acceptance/m51-native-mapping.md`; create
`docs/acceptance/m51-native-feasibility.md`; modify `docs/ROADMAP.md` and
`docs/ARCHITECTURE.md` only to describe established experimental status.

**Interfaces:** Consume all saved evidence and measurements. Produce a complete
go/no-go record naming passed obligations, unsupported constructs, unmatched
numerical policy, actual timing ratios/coverage and any unmet roadmap exit criteria.

- [ ] Verify each required matrix row links raw artifacts and exact build
  identity. If Task 2 blocked all candidates, reproduce decisive probes and
  native rejection once per required launcher; report no qualified runtime
  speedup, and do not run Tasks 4/6 merely to produce a favorable number.
- [ ] For semantically and numerically qualified workloads, run one warmup per
  engine and five measured alternating pairs at densities 1/10/100; run RC
  separately. Retain every measurement and compiled-binary identity outside Git.
  Report median/range, setup/compile/runtime/end-to-end costs, counters and
  unmatched observation overhead. Missing RC policy remains a blocker requiring
  a separate explicit policy decision, never an invented plan constant.
- [ ] Run focused new tests, affected backend/runtime tests, then
  `PYTHONPATH=src:. python3 -m pytest -q` as the broader regression. Record real
  skips and optional external benchmark availability; require applicable native
  container gates explicitly rather than relying on ordinary suite skips.
- [ ] Write the decision and update documentation. Go requires RC and edge
  semantic/numeric evidence and deterministic runs; production recommendation
  additionally requires measured benefit. No-go distinguishes investigation
  closure from unfulfilled full M5.1 equivalence/prototype requirements.
- [ ] Run `git diff --check` and `git status --short`; inspect tracked changes
  for generated models/logs and accidental PDF additions. Commit with
  `docs: record native ngspice feasibility decision and evidence`.

## Plan review and execution handoff

This plan is written for review, not implementation authorization. Native
execution in the current session is recommended because Tasks 1/2 determine
which later interfaces and mappings can be retained, and the no-go branch may
remove much of the implementation. A fresh branch reviewer should examine
semantic rejection, evidence validity and qualification claims after execution.
Use available agent tools for that review; if unavailable, report the independent
review limitation accurately. The user must review this plan and select the
execution method before implementation starts.
