# Source Cross Events Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute the approved restricted `@(cross(V(node) - threshold, direction))` source subset through OSDI and AMSForge with deterministic state, timing and evidence.

**Architecture:** Preserve source analog context in schema 1.12 while projecting continuous equations into OpenVAF input and crossing bodies into runtime execution. Deliver crossing notifications independently of A2D state changes. Qualify native monitor lifecycle before enabling project simulation.

**Tech Stack:** Python 3.11+, Lark, pytest, OpenVAF, pinned ngspice-44.2 shared library, Docker and Podman. No new Python dependencies.

**Spec:** `docs/superpowers/specs/2026-10-13-source-cross-events-design.md` (approved 2026-10-13).

## Global Constraints

- Source form: `V(node) - threshold`; direction is a required constant integer -1, 0 or +1.
- Project IR schema 1.12; configuration schema 1.1; legacy schemas retain their contracts.
- Cross-owned scalar integer/real variables default to typed zero; ordinary event declarations keep their existing initialization rules.
- Crossing bodies contain blocking assignments, blocks, supported numeric expressions, `if` and `case` only; one source owner per writable state.
- Only proven `model_output` voltage observations are admitted initially.
- Event-time grouping tolerance must be zero; `settle_d2a_before_a2d=True` is rejected with source cross events.
- No cross event occurs at physical time zero. Exact-zero samples preserve the last nonzero side; dispatch requires the opposite strict side.
- Default backend crossing bracket target: 0.1 fs. Independent smooth-fixture timing error and smaller-step difference: at most 1 fs each.
- At most 64 distinct native monitors are active, counting existing A2D endpoints and the cross monitor inventory together.
- Exact rational time, inclusive horizon, active/NBA/delta rules, source spans/origins and atomic publication remain required.
- No arbitrary monitored expressions, analog probes inside bodies, direct OSDI reads of held state, extra cross arguments, silent fallback, golden changes or tolerance weakening.
- All documents, code comments and commit messages are English; user-facing communication is Japanese.
- Do not advertise source cross simulation until required Docker and Podman gates pass. Existing CDR CI exclusions remain unchanged.

## Review Focus

- Two elaborated instances with different parameter overrides must retain distinct monitor/body IDs and resolve the correct threshold (Task 2).
- A forged serialized IR must not bypass ownership, analog context or body restrictions (Task 1).
- A stale accepted-observation ID with a different payload must fail rather than silently suppress new work (Task 4).
- An exact-zero plateau across a forced digital boundary must preserve the previous side and eventually dispatch once on opposite-side departure (Tasks 3 and 5).
- A concurrent output-directory creation must preserve the existing destination and prevent success publication (Task 6).

## Preparation and file structure

At execution time use `superpowers:using-git-worktrees` to establish isolation.
Read AGENTS, README, PRD, ARCHITECTURE, DECISIONS and the approved spec; inspect
the existing tests listed in each task before changing behavior. Record the
base revision and available tool identities. Do not move or stage the owner's
untracked `docs/ngspice-47-manual.pdf`.

Keep new responsibilities in small modules:

| New file | Responsibility |
| --- | --- |
| `src/amsforge/ir/cross.py` | Typed source monitor/state ownership and validation |
| `src/amsforge/frontend/cross_check.py` | Recognition, type/placement checks and source diagnostics |
| `src/amsforge/runtime/cross_events.py` | Accepted sign history and notification validation |
| `src/amsforge/backends/ngspice/source_cross.py` | Concrete endpoint binding, native lifecycle and evidence |
| `tests/cross_helpers.py` | Shared deterministic project/config fixtures |
| `tests/integration/source_cross_containers.py` | Required launcher harness and retained evidence |

Integrate through existing modules instead of restructuring unrelated code.
Each task below ends in a reviewable commit. Use `git add` with exact paths,
then `git diff --cached --check` and the listed focused tests before committing.
New plan/spec files are ignored by repository policy; force-add only these
specific documents if they belong in a commit.

### Task 1: Define and validate schema 1.12 cross entities

**Files:** Create `src/amsforge/ir/cross.py`, `tests/ir/test_cross_ir.py`; modify `src/amsforge/ir/model.py`, `codec.py`, `validate.py`, `extended_codec.py`, `extended_validate.py`, and `partition.py`.

**Interfaces:**
- `IRCrossEvent(id: str, node: IRExpr, threshold: IRExpr, direction: int, body_id: str, span: SourceSpan, origin_id: str | None = None)`.
- `IRCrossState(symbol: str, owner_body_id: str, initial_value: int | float, span: SourceSpan, origin_id: str | None = None)` preserves source context and a compiled typed initial value.
- Add default-empty tuples `IRModule.cross_events` and `IRModule.cross_states`; `IREventProcess.kind == 'cross'` identifies a non-suspending body.
- `validate_cross_ir(module: IRModule, *, runtime_projection: bool = False) -> None`; extend `MixedPartitions` with `cross_events: tuple[IRCrossEvent, ...] = ()`.
- Runtime projections keep schema 1.12, descriptor source references/origins and cross state; their validated descriptor references are metadata and do not permit analog expression evaluation in a body. Analog projections strip cross entities and state, preserving existing analog schema selection.

- [ ] Write failing tests for schema 1.12 round trips, descriptor/body/origin references, typed zero/constant initialization, duplicate owners and forged forbidden statements. Assert legacy schemas reject every new payload, including empty unexpected keys. Assert analog projection contains neither cross state nor bodies; runtime projection preserves source context.
- [ ] Run `pytest -q tests/ir/test_cross_ir.py`; confirm failure is missing schema/entity support.
- [ ] Implement the interfaces above; recursively validate nested `if`/`case` bodies, declaration ownership and domain reads. Resolve initialization with existing checked numeric conversions; do not change legacy `initialize_state` defaults globally.
- [ ] Run `pytest -q tests/ir/test_cross_ir.py tests/ir/test_codec.py tests/ir/test_extended_ir.py tests/ir/test_mixed_partition.py`; require no failures.
- [ ] Commit as `feat: define validated source cross event IR`.

### Task 2: Compile restricted source and bind project endpoints

**Files:** Create `src/amsforge/frontend/cross_check.py`, `tests/cross_helpers.py`, `tests/frontend/test_cross_source.py`, `tests/bridges/test_cross_config.py`; modify `src/amsforge/frontend/grammar.lark`, `parser.py`, `syntax.py`, `semantic.py`, `analyzer.py`, `support.py`, `project_parser.py`, `src/amsforge/ir/build_project.py`, `src/amsforge/bridges/model.py`, `config.py`.

**Interfaces:**
- `classify_cross_statement(statement: SyntaxStatement) -> bool` recognizes analog event syntax; semantic construction retains a typed monitor and a typed body rather than the current classification-only children.
- `lower_cross_events(design: ElaboratedDesign) -> tuple[tuple[IRCrossEvent, ...], tuple[IREventProcess, ...], tuple[IRCrossState, ...]]` in `ir/cross.py`, consuming checked semantics and preserving elaborated source order.
- `CrossEndpoint(target: str, node: str, observation: str)` in `bridges/model.py`; add default-empty `BridgeConfiguration.cross_endpoints`.
- Configuration schema 1.1 accepts `backends.ngspice.cross`; schema 1.0 rejects the key. Resolve target aliases to canonical electrical references and enforce exact inventory coverage.
- Shared helper `cross_project(tmp_path: Path, *, source: str | None = None) -> tuple[Path, Path, Path]` writes project, schema 1.1 bridge config and deck. Default source has a model-output voltage waveform, cross counter and no ordinary digital process; it uses explicit empty A2D/D2A arrays.

- [ ] Write failing source/config tests using the spec example. Assert compile emits 1.12, count baseline is integer 0, cross source span is exact, and two hierarchical instances with overridden thresholds keep distinct IDs/origins. Parameterize every refused syntax/body/ownership case in the spec; assert source-located diagnostics and no output.
- [ ] Run `pytest -q tests/frontend/test_cross_source.py tests/bridges/test_cross_config.py`; confirm the new source/config contract is unavailable.
- [ ] Implement typed parsing/classification, elaboration and lowering; permit cross-state reads by digital consumers but reject all mixed writers and continuous analog reads. Validate threshold/direction using existing constant evaluation, including bool/nonfinite/out-of-range inputs. Allow analysis without concrete backend configuration; require valid bindings for executable compile.
- [ ] Run `pytest -q tests/frontend tests/bridges tests/ir/test_project_ir.py tests/ir/test_cross_ir.py`; require no failures. Confirm legacy single-source cross tests still defer/refuse execution.
- [ ] Commit as `feat: compile restricted analog cross source events`.

### Task 3: Implement backend-neutral sign history and arrival contracts

**Files:** Create `src/amsforge/runtime/cross_events.py`, `tests/runtime/test_cross_monitor.py`; modify `src/amsforge/runtime/cosim_contracts.py`, `tests/runtime/test_cosim_contracts.py`.

**Interfaces:**
- `CrossBinding(id: str, body_id: str, direction: int, span: SourceSpan)` is immutable and derived from Task 1 descriptors.
- `CrossNotification(monitor_id: str, direction: int, observation_id: int)` uses positive run-local monotonic accepted-observation IDs; notification time is the enclosing arrival's exact time.
- Add `AnalogArrival.cross_notifications: tuple[CrossNotification, ...] = ()` after existing fields, preserving positional legacy callers.
- `CrossSignState(direction: int)` with `initialize(value: float) -> None` and `accept(value: float) -> int | None`; input is the finite monitored expression. Only adapter accepted points call `accept`.
- `validate_cross_batch(arrival: AnalogArrival, bindings: tuple[CrossBinding, ...]) -> tuple[CrossNotification, ...]` validates all payloads before state mutation and returns elaborated binding order.
- Optional adapter capability `configure_cross_events(bindings: tuple[CrossBinding, ...]) -> None` is required only for nonempty bindings.

- [ ] Write the failing lifecycle tests, including this exact sequence:

```python
state = CrossSignState(0)
state.initialize(-1.0)
assert [state.accept(v) for v in (0.0, 0.0, 1.0, 0.0, -1.0)] == [None, None, 1, None, -1]
```

  Also assert no event for initial zero departing either way, zero touch returning to the same side, or a disabled direction; disabled transitions must still update history. Assert nonfinite values, bool directions/IDs, unknown/duplicate IDs and direction mismatches fail. Legacy two-argument arrivals keep empty cross batches.
- [ ] Run `pytest -q tests/runtime/test_cross_monitor.py tests/runtime/test_cosim_contracts.py`; confirm missing cross interfaces fail.
- [ ] Implement the state machine and immutable contracts; retain the last strict sign through zero and filter direction after updating that history.
- [ ] Run the same command; require no failures.
- [ ] Commit as `feat: add accepted cross monitor arrival contracts`.

### Task 4: Dispatch bodies and synchronize cross-only arrivals

**Files:** Create `tests/runtime/test_cross_session.py`, `tests/runtime/test_cross_cosim.py`; modify `src/amsforge/runtime/event_session.py`, `event_values.py`, `cosim.py`, `cosim_contracts.py`, and `tests/runtime/cosim_helpers.py`.

**Interfaces:**
- `EventSession.activate_cross(body_id: str, *, time: Fraction, monitor_id: str, observation_id: int) -> None` queues one immediate body in the active phase; cross processes are excluded from startup scheduling and ordinary edge rearming.
- `CosimCoordinator(..., cross: tuple[CrossBinding, ...] = (), ...)` configures adapters before initialization and validates schema, grouping and tie policy.
- Coordinator records consumed `(monitor_id, observation_id)` payloads: replaying an identical payload does not dispatch; replay with different time/direction fails. Duplicates within one batch fail before mutation. Maintain a per-monitor high-water observation ID and reject unseen older IDs.
- State initialization consumes `IRCrossState.initial_value`, leaves legacy nullable declarations unchanged and preserves assignment trace/source identities.

- [ ] Write failing scripted-runtime tests asserting: cross count starts at 0 with no time-zero activation; three notifications assigning the same value produce three assignment records; two source bodies sharing a physical endpoint execute in source order. Assert scheduled work already queued at a tie precedes newly enqueued bodies and NBA remains after active work.
- [ ] Add tests for cross-only early arrivals, exact horizon drain, sampled-real snapshot before bodies, final D2A batching, same-time bounds and source diagnostics. Exercise stale ID/different-payload refusal, duplicate batch atomicity and exact-zero plateau across a forced digital boundary. Reject nonzero grouping and source-before-clock policy.
- [ ] Run `pytest -q tests/runtime/test_cross_session.py tests/runtime/test_cross_cosim.py`; confirm no cross dispatch exists.
- [ ] Implement the interfaces and extend progress checks to unconsumed cross notifications; preserve existing scheduler insertion ordering. Do not turn monitors into binary state toggles or deduplicate equal-value assignments.
- [ ] Run `pytest -q tests/runtime`; require no failures, including legacy A2D/DES/D2A, trigger and delayed-update tests.
- [ ] Commit as `feat: synchronize source cross bodies with analog arrivals`.

### Task 5: Qualify ngspice monitor lifecycle before enabling simulation

**Files:** Create `src/amsforge/backends/ngspice/source_cross.py`, `tests/backend/test_ngspice_source_cross.py`, `tests/backend/test_ngspice_source_cross_physical.py`; modify `cosim_config.py`, `cosim_adapter.py`, `shared.py`, `crossing.py` in the same backend package. If required by failed physical tests, create `docker/ngspice/source-cross.patch` and modify `docker/ngspice/source.json`, `build.sh`, `README.md`, `NOTICE.md`, `docker/toolchain.py`, `docker/toolchain.lock.json`, `tests/container/test_toolchain_lock.py`, `tests/backend/test_native_capability.py`.

**Interfaces:**
- `NgspiceCrossConfig(monitor_id: str, node: str, threshold: float, direction: int, body_id: str, span: SourceSpan)`; add default-empty `NgspiceCosimConfig.cross`.
- `resolve_source_cross(module: IRModule, config: BridgeConfiguration) -> tuple[NgspiceCrossConfig, ...]` validates concrete model-output proof and unique native inventory before loading tools.
- `SourceCrossMonitorSet(configs: tuple[NgspiceCrossConfig, ...])` owns sign histories and accepted-observation IDs; `initialize(voltages: dict[str, float]) -> None`, `accept(time: Fraction, voltages: dict[str, float], *, observation_id: int) -> tuple[CrossNotification, ...]`.
- `verify_source_cross_capability(library_path: Path) -> dict` and `validate_source_cross_evidence(block: object, *, library_sha256: str, inventory: list[dict]) -> dict` own the separately versioned `source-cross-events-v1` qualification record. Existing crossing identity remains independently required.

- [ ] Write unit failures for endpoint proof, history initialization/rearming, unknown node, missing capability, no sample fallback, duplicate endpoint fan-out, 64/65 inventory boundaries and exact forced-time retention. Require counters to advance only for accepted native observations.
- [ ] Write physical failures using independently known smooth OSDI waveform roots and exact-zero touch/plateau fixtures. Verify both directions, zero initial state, crossing at/near a forced digital boundary, history after a rejected trial, multiple registrations, no duplicate same-time callbacks and D2A discontinuity coexistence. Compare timing to roots with `Fraction(1, 10**15)` and repeat at half the maximum step.
- [ ] Run `pytest -q tests/backend/test_ngspice_source_cross.py`; then run the physical file inside the selected pinned image with `AMSFORGE_REQUIRE_NGSPICE_COSIM=1`. Inspect actual failures; a missing required runtime is failure, not qualification by skip.
- [ ] Implement the adapter integration while keeping ordinary A2D monitors unchanged. Establish from physical evidence whether existing native refinement suffices; sampled callbacks alone do not qualify cross lifecycle.
- [ ] If existing refinement cannot satisfy strict-side/zero lifecycle, add a separate native registration API `ngSpice_AddSourceCrossing(char *node, double threshold, int direction, double resolution)` plus `ngSpice_ClearSourceCrossings(void)`, both returning bool. It must accept direction 0, preserve accepted strict-side state through zero, reject unaccepted trials before device acceptance, share the 64-slot bound, clear on restart and leave existing A2D ABI/inequalities unchanged. Update locked patch digests/build manifests and expose matching ctypes signatures; require its binary-bound sidecar instead of assuming export presence qualifies behavior.
- [ ] Emit a `source-cross-events-v1` sidecar only from the qualified reproducible build/qualification route, binding library hash, toolchain inputs, lifecycle mode and physical probe signatures. Never fabricate qualification for an arbitrary host library. Run unit/physical tests and existing `test_ngspice_crossing_refinement.py`, `test_ngspice_crossing_physical.py` and discontinuity/storage tests; require no failures and record image/library/patch identities.
- [ ] Commit as `feat: qualify ngspice source cross monitor lifecycle`. If physical qualification fails, commit accurate findings and keep simulation explicitly unavailable; report the unmet acceptance instead of treating the feature as finished.

### Task 6: Connect project CLI, evidence and offline verification

**Files:** Create `tests/integration/test_source_cross_cli.py`, `tests/verification/test_source_cross_evidence.py`; modify `src/amsforge/project_commands.py`, `project_job_worker.py`, `project_job_protocol.py`, `project_job_publish.py`, `src/amsforge/backends/ngspice/model.py`, `render.py`, `src/amsforge/verification/inputs.py`, `execution_evidence.py`, `identity.py`, `result.py`.

**Interfaces:**
- Project compile/simulate uses `module.cross_events` to recognize cross-only mixed execution and passes Task 2 endpoints, Task 5 concrete configs and Task 4 runtime bindings.
- `source_cross_evidence(module: IRModule, configs: tuple[NgspiceCrossConfig, ...], capability: dict) -> dict` in `source_cross.py` produces inventory and identity consumed by `validate_source_cross_evidence`.
- Manifest block `source_cross_events` contains schema version `1.0`, capability, ordered inventory and captured baseline/notification trace hashes. Inventory rows contain monitor/body IDs, source origin, node, threshold and direction. Baselines and notifications are captured synchronization records; include their artifact hash in the block.

- [ ] Write failing CLI tests for project-only cross compile, empty A2D/D2A arrays, parameter/origin retention, state=0 before crossings, constant-repeat assignment multiplicity and no `cross(` or crossing body in `model.va`. Assert legacy routes clearly refuse execution and no unknown new schema is accepted by older verification paths.
- [ ] Add worker/parent evidence tests for modified inventory, source bytes, baseline, notification direction/time/identity, capabilities and trace hashes. Mock native startup as forbidden during saved verification. Test concurrent destination creation preserves its sentinel; missing capability and timeout publish no success directory.
- [ ] Run `pytest -q tests/integration/test_source_cross_cli.py tests/verification/test_source_cross_evidence.py`; confirm missing routing/evidence is the failure.
- [ ] Implement source-cross routing, normalized artifacts, snapshot capture and parent/offline validation. Bind monitor IDs/origins to captured IR/source, compare capability to the actual library digest and reconstruct expected inventory from captured configuration. Include new verifier modules in identity hashing.
- [ ] Run the new tests plus `tests/integration/test_project_cli.py`, `tests/integration/test_project_supervised_route.py`, `tests/backend/test_project_job_publish.py`, `tests/backend/test_project_job_worker.py`, `tests/verification`; require no failures.
- [ ] Commit as `feat: publish and verify source cross project execution`.

### Task 7: Required Docker/Podman acceptance and documentation

**Files:** Create `tests/integration/source_cross_containers.py`, `tests/integration/test_container_source_cross.py`, `docs/acceptance/source-cross-events.md`; modify `README.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/VERILOG_AMS_SUBSET.md`, `docs/AMS_IR_SPEC.md`, `docs/MIXED_SIGNAL_CONFIGURATION.md`, `docs/COSIM_PROTOCOL.md`.

**Interfaces:**
- Required launcher harness uses `AMSFORGE_SOURCE_CROSS_IMAGE`, `AMSFORGE_REQUIRE_SOURCE_CROSS=1` and `AMSFORGE_SOURCE_CROSS_ARTIFACTS` to select an explicit image, refuse missing required prerequisites and retain raw evidence outside Git.
- Physical gates execute Task 5 probes and Task 6 CLI workloads twice per launcher; identify actual source revision, image ID, library hash and capability sidecar. Reuse existing container build/execution utilities without changing their default gates.

- [ ] Write failing launcher tests for required-image refusal and repeated cross-only/cross-feedback projects. Assert identical source assignment identities/state, root error <=1 fs, half-step difference <=1 fs, horizon completion and deterministic refused inputs in both launchers.
- [ ] Run `pytest -q tests/integration/test_container_source_cross.py` with the explicit required image and artifact directory; do not count optional skips as evidence.
- [ ] Implement the harness and record raw decks, source/config captures, logs, timing probes and manifests. Run required Docker and Podman gates on a clean committed code snapshot. Inspect terminal outputs and hashes; investigate failures without changing reference data or numeric budgets.
- [ ] Update public docs to distinguish source cross support from full analog event semantics, describe schema/configuration, zero initialization and sign rules, numeric limits, explicit D2A feedback and legacy-route restrictions. Record accepted architecture and the actual physical result; do not change unrelated M5.1 no-go conclusions.
- [ ] Run focused source-cross tests and `pytest -q tests/frontend tests/ir tests/bridges tests/runtime tests/backend tests/verification tests/docs tests/container tests/integration/test_project_cli.py tests/integration/test_source_cross_cli.py`. Then run the practical full local `pytest -q` regression once; record all skips and external dependency failures accurately. CI remains subject to ADR-028 selection, while local tests may run CDR.
- [ ] Commit as `docs: record source cross support and physical acceptance`; keep generated build/probe artifacts untracked.

## Plan self-review and execution handoff

Coverage: Task 1 owns IR/ownership/projection; Task 2 source/configuration; Task 3
sign and notification contracts; Task 4 event/synchronization rules; Task 5 native
qualification and numerical evidence; Task 6 CLI/artifacts/offline failure checks;
Task 7 cross-launcher acceptance and public documentation. Each Review Focus input
has named tests in its owning task. New types/signatures are defined above before
use. Native implementation has an evidence-based decision point and explicit
failure boundary; CLI promotion depends on its successful gate.

This is one coupled feature, implemented sequentially because schema, monitor,
dispatch and evidence interfaces depend on one another. Independent reviews may
inspect completed commits, but parallel mutations to these interfaces are not
recommended. The preserved user preference is native execution in this session;
after the owner reviews this plan, use `superpowers:executing-plans`. At completion,
request an independent whole-branch review if a suitable reviewer tool is available,
address findings, report evidence and limitations, and use the branch-finishing
workflow without assuming authorization to merge or push this new feature.
