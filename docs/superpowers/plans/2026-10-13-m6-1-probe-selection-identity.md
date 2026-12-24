# M6.1 Probe Selection and Identity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver inspectable signal inventory and deterministic, capability-validated probe plans through Python, YAML/JSON, and CLI.

**Architecture:** Add an isolated `amsforge.probes` package over existing elaboration and validated project IR. Adapter-owned static capability providers keep native bindings private. Immutable plans, semantic fingerprints, and separate approval records support revalidation without changing simulation.

**Tech Stack:** Python >=3.11, dataclasses, hashlib SHA-256, standard-library JSON/argparse, PyYAML 6.0.2, pytest 8.4.2.

**Spec:** `docs/superpowers/specs/2026-10-13-m6-1-probe-selection-identity-design.md`

## Global Constraints

- M6.1 performs no capture, solver interaction, sampling, state mutation, or source triggering.
- Source/hierarchy mapping and frontend subset validation remain deterministic; no inferred endpoints or LLM semantics.
- Inventory, config, result, plan, pending proposal, and approval schemas start at `1.0`; normalization starts at `1`.
- IDs use `sig_` plus full SHA-256 hexadecimal; hashes use domain-separated typed canonical representations.
- `*` matches one complete segment; `**` matches zero or more complete segments.
- Validated results are `valid`, `invalid`, or `approval_required`; CLI codes are 0, 2, and 3 respectively, with 1 for execution/internal errors.
- Unknown config fields/versions, duplicate keys, and empty probe arrays fail; inventory readers tolerate compatible optional additions.
- All specialized parameters are fingerprinted unless a deterministic dependency proof supports exclusion.
- CI continues ADR-028: exclude CDR tests and `tests/verification` from broad regression.
- Project docs, comments, and commits are English. Do not alter golden data, tolerances, or existing native capability requirements.

## Review Focus

- Port aliases with different directions must retain each original direction after flattening (Task 1).
- Bridge IDs colliding with source signal names must be diagnosed rather than selecting the wrong entity (Task 2).
- YAML alias cycles and duplicate JSON/YAML keys must fail without unbounded recursion or silent overriding (Task 4).
- A structurally valid stored plan whose bound IDs/capabilities were edited must be reconstructed and checked, never trusted as executable (Task 8).
- An output symlink or destination created concurrently must not be overwritten or treated as published success (Task 9).

## File map and shared contracts

Create `src/amsforge/probes/` modules:
`model.py` (immutable records), `canonical.py` (typed hash encoding),
`selectors.py` (path grammar), `inventory.py` (lazy context and inventory),
`config.py` (strict input), `operations.py` (frozen descriptors),
`capability.py` (provider protocol/role resolution), `resolve.py` (selection),
`fingerprints.py` (semantic extraction), `codec.py` (artifact schemas),
`validate.py` (result construction), `revalidate.py` (comparison),
`approval.py` (acceptance), `commands.py` (CLI orchestration/publication),
and `__init__.py` (public exports).

Modify elaboration only to preserve missing metadata. Add adapter providers in
`src/amsforge/backends/ngspice/probe_capability.py` and
`src/amsforge/runtime/probe_capability.py`; avoid enlarging live adapter/session
classes. Modify `src/amsforge/cli.py` only to register/dispatch probe commands.

Shared immutable records in `model.py`:
`SignalEntry`, `PortRef`, `SignalInventory`, `ProbeRequest`, `ProbeConfig`,
`SelectionSource`, `ResolvedProbe`, `ProbeDiagnostic`, `CapabilityResult`,
`BackendBinding`, `ProbeEnvironment`, `ValidatedProbePlan`, `PendingProbePlan`,
`ChangeClassification`, `ApprovalRecord`, `ValidationResult`, and `ConfigResult`.
Tuples represent ordered immutable collections; no mutable dict is exposed from
frozen public records. Source locations use existing `SourceSpan` where present.
`ProbeRequest` has selector, operation, and optional config span;
`ValidationResult` has status, diagnostics, optional probe_plan/pending_plan.
Plans bind semantic fingerprint and canonical entity keys as well as public IDs.

Run focused commands using the documented project virtual environment when
available. All `PYTHONPATH=src` examples below mean `PYTHONPATH=src:.` when a
test imports repository-level `scripts`; keep both paths in the final regression
commands. Do not install product dependencies until execution has been selected.

Tests live under `tests/probes/`; common project/config fixtures belong in
`tests/probes/conftest.py`. Follow `tests/frontend/test_elaboration.py`'s
captured-project helper, and existing `tests/integration/test_project_cli.py`
for CLI invocation/publication patterns.

## Task 1: Preserve source-level port and representative metadata

**Files:** Modify `src/amsforge/elaboration.py`; test `tests/frontend/test_elaboration.py`.

**Interfaces:** Extend `SymbolAlias` with defaulted original `port_direction`
and `declaration_span` fields. Preserve existing `symbol`, `instance_path`, and
`original_symbol`. Append a defaulted `canonical_symbols` field to
`ElaboratedDesign`: tuples mapping internal symbol to representative path/name.
Populate from the existing union-find representative, not lexicographic aliases.

- [ ] Write `test_connected_aliases_preserve_port_views` and
  `test_canonical_representatives_ignore_flattened_indices`: assert input/output
  directions and declaration spans survive aliasing, and unrelated earlier
  declarations change `af_sN` without changing the source representative.
- [ ] Run `PYTHONPATH=src pytest -q tests/frontend/test_elaboration.py`; new
  assertions must fail because metadata is absent.
- [ ] Add defaulted metadata and populate it where aliases are emitted; preserve
  existing constructors and compiler behavior. Add frozen-record mutation coverage.
- [ ] Run the same tests plus `tests/ir/test_project_ir.py`; expect passing.
- [ ] Commit: `feat: preserve probe identity metadata during elaboration`.

## Task 2: Typed selectors, canonical hashes, and lazy inventory

**Files:** Create `probes/model.py`, `canonical.py`, `selectors.py`, `inventory.py`,
`__init__.py`, and `tests/probes/{conftest,test_selectors,test_inventory,test_canonical}.py`.

**Interfaces:** `parse_selector(text: str) -> HierarchicalSelector`;
`render_selector(selector: HierarchicalSelector) -> str`;
`selector_matches(selector: HierarchicalSelector, path: tuple[str, ...]) -> bool`.
Define frozen segment records and `HierarchicalSelector(segments: tuple)` in
`selectors.py`. `canonical_bytes(value: object) -> bytes` and
`semantic_digest(domain: str, value: object) -> str` live in `canonical.py`.
`ProbeContext(design: ElaboratedDesign, module: IRModule, bridges: BridgeConfiguration | None)`
owns fixed inputs. `get_signal_inventory(context: ProbeContext) -> SignalInventory`
is lazy; inventory contains entries and canonical entity keys.

- [ ] Write parser tests asserting `top.**.lock` matches `('top','lock')`, `*`
  cannot cross two segments, and escaped dot/asterisk contents are literal.
  Reject partial wildcards, unterminated escapes, and trailing separators.
- [ ] Write inventory tests asserting shared electrical/event aliases have one
  ID, module-port views keep per-alias spans/directions, parameters and analog
  locals are excluded, and repeated context access returns the identical object.
  Re-elaboration creates a separate object with equal semantic IDs.
- [ ] Add explicit bridge paths `top.<bridge-id>` as typed literal segments;
  reject any path collision with a source signal. Bridge records and endpoint
  entities remain distinct. For no bridge config, expose no inferred bridges.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes`; expect missing API failures.
- [ ] Implement parser, domain-separated typed JSON hashes, and inventory using
  Task 1 representatives and IR declarations. Test key collision via injected
  digest function; test negative-zero normalization and nonfinite rejection.
- [ ] Run new tests and `tests/frontend/test_elaboration.py`; expect passing.
- [ ] Commit: `feat: add typed probe selectors and signal inventory`.

## Task 3: Operation registry and deterministic probe resolution

**Files:** Create `probes/operations.py`, `resolve.py`,
`tests/probes/test_operations.py`, and `test_resolution.py`.

**Interfaces:** `OperationDescriptor(name, kinds, required_roles, parameters)`;
`OperationRegistry.register(descriptor) -> None`; `freeze() -> FrozenOperationRegistry`;
`standard_operations() -> FrozenOperationRegistry`.
`resolve_probes(inventory: SignalInventory, config: ProbeConfig, registry: FrozenOperationRegistry)`
returns `(tuple[ResolvedProbe, ...], tuple[ProbeDiagnostic, ...])`.

- [ ] Write tests asserting voltage/event_value/bridge_value kind restrictions,
  duplicate registration errors, frozen mutation rejection, and equal registry
  hashes regardless of registration order. Unknown operations fail explicitly.
- [ ] Write tests selecting an alias by exact path and glob: assert one probe per
  `(id, operation)`, all matched aliases and sources retained, and reversed input
  order produces equal semantic probes. Different operations stay distinct.
- [ ] Assert unknown exact and zero-match glob diagnostics are respectively
  `PROBE_NOT_FOUND` and `PROBE_NO_MATCH`, with all independent errors returned.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_operations.py tests/probes/test_resolution.py`; expect failures.
- [ ] Implement frozen registry and path resolution; keep operation semantics
  independent of adapters and preserve provenance outside semantic equality.
- [ ] Rerun both files; expect passing. Commit `feat: resolve probe requests with frozen operation semantics`.

## Task 4: Strict configuration with source locations

**Files:** Create `probes/config.py`, `tests/probes/test_config.py`;
modify `pyproject.toml` to add `PyYAML>=6.0.2,<7` (existing locks already pin 6.0.2).

**Interfaces:** `parse_probe_config(content: bytes, *, format: str, source_path: str) -> ConfigResult`.
`ConfigResult` carries optional `ProbeConfig` and diagnostics. File reading is
performed by commands; parser failures are ordinary structured diagnostics.

- [ ] Write tests for YAML/JSON equivalence at schema 1.0; assert unknown fields,
  versions, wrong types, missing fields, duplicate mapping keys, empty probes,
  unsafe YAML constructors, and cyclic aliases all fail. Config source errors
  retain line/column; invalid UTF-8 is a structured input failure.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_config.py`; expect failures.
- [ ] Implement JSON duplicate-key checking and a safe YAML loader with marks,
  duplicate-key rejection, and cycle/depth limits (maximum 128 nested containers).
  JSON locations may use a deterministic token-position pass; do not approximate
  line positions by searching repeated strings. Share typed schema validation.
- [ ] Rerun tests; expect passing. Commit `feat: parse strict YAML and JSON probe configuration`.

## Task 5: Adapter capability providers and explicit environment binding

**Files:** Create `probes/capability.py`, `backends/ngspice/probe_capability.py`,
`runtime/probe_capability.py`, `tests/probes/test_capability.py`.

**Interfaces:** Protocol `ProbeCapabilityProvider` exposes `backend: str`,
`fingerprint: str`, and `check_probe_capability(signal: SignalEntry, operation: OperationDescriptor, binding: BackendBinding) -> CapabilityResult`.
`resolve_capabilities(context: ProbeContext, probes: tuple[ResolvedProbe, ...], registry: FrozenOperationRegistry, environment: ProbeEnvironment)`
returns bindings, capabilities, and diagnostics as immutable tuples.
`build_probe_environment(context: ProbeContext, *, deck_bytes: bytes | None) -> ProbeEnvironment`
constructs static providers; environment includes logical bindings and digest.

- [ ] Write tests for executable scalar event slots, validated electrical endpoint
  voltages, unavailable internal nodes, absent deck evidence, branch-current
  rejection, missing providers, and incomplete bridge mappings. A bridge requires
  its declared event and ngspice roles; unrelated providers are not required.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_capability.py`; expect failures.
- [ ] Reuse `bound_capacitor_state_nodes` and `bound_model_observation_nodes` plus
  validated endpoint configuration to construct private ngspice mappings. Accept
  voltage capability only where current adapter observation configuration proves
  access. Event provider verifies actual IR state eligibility without creating an
  EventSession. Represent native names privately, return logical binding keys.
- [ ] Assert providers never instantiate `NgspiceAnalogAdapter`, load a library,
  run OpenVAF, or commit runtime state. Hash supported configuration and provider
  contract version, excluding incidental file paths.
- [ ] Run new tests plus `tests/backend/test_ngspice_cosim_config.py` and
  `tests/bridges`; expect passing. Commit `feat: declare static adapter probe capabilities`.

## Task 6: Fingerprints, artifact codecs, and structured validation

**Files:** Create `probes/fingerprints.py`, `codec.py`, `validate.py`,
`tests/probes/test_fingerprints.py`, `test_codec.py`, `test_validation.py`.

**Interfaces:** `elaboration_fingerprint(context: ProbeContext) -> str`;
`validate_probes(context: ProbeContext, config: ProbeConfig, *, registry: FrozenOperationRegistry, environment: ProbeEnvironment) -> ValidationResult`.
`render_probe_artifact(artifact: object) -> str` and
`read_probe_artifact(content: bytes, *, artifact_kind: str) -> object` support
inventory/result/validated-plan/pending-plan/approval-record tagged schemas.
Reader schema errors become `ProbeArtifactError`, caught as validation errors by commands.

- [ ] Write tests for identical semantic hashes under process/source-location/
  ordering changes; assert kind, connectivity, port direction, bridge bindings,
  specialized parameters, registry, and environment changes affect their proper
  hashes. Test serialization round trips and incompatible versions/types.
- [ ] Write aggregate validation tests asserting no plan on any error, sorted
  complete diagnostics, and a valid immutable plan only after required checks.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_fingerprints.py tests/probes/test_codec.py tests/probes/test_validation.py`; expect failures.
- [ ] Implement explicit extraction and all versioned artifact schemas. Include
  every specialized parameter; omit general behavior only under the spec's
  explicit probe-binding boundary. Inventory readers permit same-major optional
  metadata; other schemas accept only implemented versions. Reject nonfinite
  numbers, duplicate keys, dangling IDs, malformed digests, and contradictory status fields.
- [ ] Rerun tests; expect passing. Commit `feat: serialize validated probe plans and semantic fingerprints`.

## Task 7: Deterministic revalidation and change classification

**Files:** Create `probes/revalidate.py`, `tests/probes/test_revalidation.py`.

**Interfaces:** `revalidate_probe_plan(context: ProbeContext, previous: ValidatedProbePlan, *, config: ProbeConfig | None, registry: FrozenOperationRegistry, environment: ProbeEnvironment) -> ValidationResult`.
If config is absent, rebuild from persisted canonical requests. `classify_changes(previous: ValidatedProbePlan, candidate: ValidatedProbePlan) -> tuple[ChangeClassification, ...]`.
Pending records include prior/candidate semantic payloads and sorted changes.

- [ ] Write tests asserting parameter/environment mismatches trigger actual checks,
  no-effect changes return fresh valid plans, glob expansion or exact/glob policy
  changes require approval, and removed paths/unsupported capabilities return invalid.
  Test operation/binding changes and equivalent duplicate/reordering changes.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_revalidation.py`; expect failures.
- [ ] Implement fresh resolution on mismatch and fixed semantic comparison rules.
  Compare entity keys, selectors, operations, and logical bindings; normalization
  mismatch revalidates only readable schemas. Never overwrite input plans.
- [ ] Rerun tests; expect passing. Commit `feat: classify changes during probe plan revalidation`.

## Task 8: Content-bound approval and safe stored-plan application

**Files:** Create `probes/approval.py`, `tests/probes/test_approval.py`;
extend `codec.py`, `revalidate.py`, and public exports.

**Interfaces:** `approval_token(pending: PendingProbePlan) -> str`;
`accept_probe_change(pending: PendingProbePlan, *, token: str) -> ApprovalRecord`;
`apply_probe_approval(pending: PendingProbePlan, record: ApprovalRecord) -> ValidationResult`;
`check_probe_plan(context: ProbeContext, plan: ValidatedProbePlan, *, registry: FrozenOperationRegistry, environment: ProbeEnvironment, approvals: tuple[ApprovalRecord, ...] = ()) -> ValidationResult`.

- [ ] Write tests for explicit matching token acceptance, whole-plan scope,
  repeat-process reuse, stale fingerprints/token, edited digest, missing acceptance,
  and changed diff rejection. Identical content yields identical tokens.
- [ ] Write stored-plan tests editing resolved IDs/capabilities and recomputing
  hashes: assert fresh reconstruction refuses the edited bindings even with
  apparently matching fingerprints. Pending and invalid plans cannot pass check.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_approval.py`; expect failures.
- [ ] Implement token/record digest excluding digest field; freeze records and
  bind both plans/diff/current environment. Application reconstructs current
  selection/capabilities before approval checks; serialized success is not trusted.
- [ ] Rerun tests; expect passing. Commit `feat: bind probe plan approvals to verified content`.

## Task 9: CLI orchestration and atomic artifacts

**Files:** Create `probes/commands.py`, `tests/probes/test_commands.py`;
modify `src/amsforge/cli.py`.

**Interfaces:** `register_probe_commands(commands: argparse._SubParsersAction) -> None`;
`run_probe_command(args: argparse.Namespace) -> int`;
`publish_probe_artifact(path: Path, content: str) -> None`.
Dispatch probe before existing generic source/project checks.

- [ ] Write CLI tests for `probe list/validate --project PROJECT [--bridges JSON]
  [--testbench DECK] --format text|json`; validate also uses `--config FILE`,
  optional `--previous-plan FILE`, repeated `--approval FILE`, and `--output FILE`.
  Approve uses `--plan FILE --token TOKEN --output FILE`. Require project mode
  initially: existing single-source flow stays unchanged, and this limitation is
  documented rather than adding a second capture path.
- [ ] Assert 0/1/2/3 mappings, structured JSON stdout, errors on unreadable files,
  correct pending output, YAML/JSON parity, and no native simulation calls.
  Malformed readable plan/config is code 2; file I/O failure is code 1.
- [ ] Test output symlinks, absent parent, concurrent destinations, and injected
  write/publication failures. Existing destination bytes must remain unchanged.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_commands.py`; expect failures.
- [ ] Implement capture via `load_project`, elaboration and `build_project_ir`;
  use analysis-only validation for listing unbound mixed designs, but refuse
  incomplete bindings during probe validation. Capture deck/config once. Use a
  private sibling temp file and atomic no-replace publication via hard link;
  refuse existing files/symlinks and remove only the invocation's temp file.
- [ ] Run all probe tests and `tests/frontend/test_cli.py tests/integration/test_project_cli.py -k 'not cdr'`;
  expect passing. Commit `feat: expose probe inventory validation and approval commands`.

## Task 10: Public documentation and regression evidence

**Files:** Create `docs/PROBES.md`; modify `README.md`, `docs/ARCHITECTURE.md`,
`docs/ROADMAP.md`; finalize `probes/__init__.py` exports and add
`tests/probes/test_public_api.py`.

- [ ] Add a public API test constructing project context and validating equivalent
  typed/string selections, JSON round-tripping, and checking an approved plan.
  Assert event snapshot/traces are unchanged when inventory/validation is performed
  between construction and execution; no recording is claimed.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes/test_public_api.py`; expect failure
  for any missing exported contract, then export only reviewed interfaces.
- [ ] Document schemas, escaped selectors, bridge paths/collisions, supported
  observation limitations, project-only CLI, statuses/codes, approval workflow,
  forward compatibility, and M6.2 boundary. Mark ROADMAP progress from evidence,
  without claiming all v0.6 export criteria are complete.
- [ ] Run `PYTHONPATH=src pytest -q tests/probes tests/frontend tests/ir tests/bridges tests/runtime tests/integration -k 'not cdr'`.
  Inspect native/container skips; do not equate skipped gates with passing qualification.
- [ ] Run broad regression with existing pinned container workflow selection:
  `PYTHONPATH=src:. python -m pytest tests -q --ignore=tests/verification -k 'not cdr'` inside the repository's
  documented test environment. Do not add CDR CI jobs or change native builds.
  For release-grade container evidence retain the four flags from
  `scripts/release/gates.json`: `AMSFORGE_REQUIRE_CONTAINER=1`,
  `AMSFORGE_REQUIRE_COSIM_CONTAINERS=1`,
  `AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1`, and
  `AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1`. Missing environments are reported as
  unexecuted qualification, not substituted by mock tests.
- [ ] Run `git diff --check`; inspect status and package contents for accidental
  artifacts. Record exact passing counts, skips, and any environment limitations.
- [ ] Commit `docs: document M6.1 probe contracts and qualification` after checks pass.

## Execution handoff

The approved design requires plan review and execution-method selection before
implementation. Prefer native execution for these tightly coupled interfaces;
there is no subagent dispatch tool in the current session. At execution time,
use an isolated worktree and `superpowers:executing-plans`, preserve the approved
spec/plan, perform each red/green cycle, and record task progress and evidence.
If independent review tooling is unavailable, report that limitation explicitly
rather than claiming a fresh reviewer checked the branch.
