# M8.1 ngspice Capability Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Ship an installed environment-inspection command with reproducible ngspice identity, bounded API/model/lifecycle probes and explicit failed-inspection evidence.

**Architecture:** A backend-local policy and strict report codec feed passive verification and supervised native probes. A thin CLI publishes canonical evidence atomically; existing runtime and historical M5.1 checks retain their independent contracts.

**Tech Stack:** Python, argparse, dataclasses, pytest, existing ctypes ngspice wrapper, existing atomic directory publication, pinned ngspice 44.2/OpenVAF 23.5.0, Docker and Podman.

**Spec:** `docs/superpowers/specs/2026-10-27-m81-ngspice-capability-management-design.md` (owner approved 2026-10-27).

## Global Constraints

- "No simulator upgrade, new patch, custom code model, native source mapping, automatic installation, engine fallback or performance claim."
- "No new source subset, IR schema, simulation manifest schema or waveform budget."
- "No rerunning physical probes on every simulation invocation."
- "Parent processes never load the library merely to inspect it."
- Required library and new output directory; text default, JSON optional; exit codes 0 success, 1 completed failed inspection, 2 usage/publication failure.
- Separate M8.1 schema 1.0; required checks must pass; statuses pass/fail/unavailable/not-run; qualified native mappings remain empty.
- Default per-probe deadline 15 seconds, overall deadline 120 seconds; positive finite overrides.
- Existing production worker remains the ADR-036 baseline; all project content is English; unsupported inputs fail explicitly.
- Inspect in the Python CLI/development image against production native files; do not add Python to the standalone runtime image.
- Work in an isolated checkout at execution time; retain unrelated owner files and do not commit generated artifacts.

## Review Focus

- Symlinked libraries and paths with spaces must resolve to the selected installation without native command injection (Tasks 2 and 4).
- A missing library/header/build record must produce a completed failed report instead of an uncaught exception (Tasks 2 and 5).
- A crashing child, oversized output or exhausted whole-job deadline must not hang inspection or yield success (Tasks 3 and 5).
- Destination races and broken destination symlinks must preserve existing data and never publish partial evidence (Task 5).
- Self-consistent altered metadata and changed files during probing must fail against the packaged policy and captured identities (Tasks 2 and 5).

## File map and shared contracts

Create backend modules under `src/amsforge/backends/ngspice/`:

- `inspection_policy.json`: versioned supported build/layout, API inventory, required model/probe matrix and resource limits.
- `inspection_evidence.py`: immutable report records, strict schema parser and canonical serializer.
- `inspection_identity.py`: installed-layout resolution and passive checks using existing validators.
- `inspection_process.py`: bounded child supervision and deterministic child-result validation.
- `inspection_worker.py`: private child entry point for API, model, lifecycle and OSDI-composition exercises.
- `inspection.py`: orchestration, evidence hashing, before/after identity comparison and publication.
- `inspection_commands.py`: command registration, rendering and exit mapping.
- `inspection_fixtures/gain.vams`: bundled existing supported gain model, copied with provenance from the integration fixture; generated probe decks remain code-owned constants.

Modify `src/amsforge/cli.py` only for registration/dispatch, and `pyproject.toml` for policy/fixture package data. Add focused tests named below and `tests/integration/backend_inspection_containers.py`. Add a qualification entry point `scripts/qualify-m81-inspection.py` and acceptance documentation. Reuse storage/discontinuity/crossing/source-cross validators and `_publish_new_directory`; preserve native evidence schema 1.0 and the M5.1 experiment API.

Shared records in `inspection_evidence.py`:

- `InspectionCheck(id: str, required: bool, status: str, code: str, prerequisites: tuple[str, ...], evidence: tuple[tuple[str, str], ...])`.
- `InspectionReport(schema_version: str, policy_version: str, policy_sha256: str, status: str, identity: dict, checks: tuple[InspectionCheck, ...], qualified_mappings: tuple[str, ...])`.
- `IdentitySnapshot(identity: dict, checks: tuple[InspectionCheck, ...], content_hashes: tuple[tuple[str, str], ...])`. Identity dictionaries have exact typed fields in the codec, not arbitrary JSON extensions; absence is represented explicitly, never by an invented hash.
- `ProbeOutcome(probe_id: str, status: str, code: str, files: tuple[str, ...])`; files are validated paths relative to private work space.

## Task 1: Policy inventory and strict evidence contract

**Files:** Create policy JSON, `inspection_evidence.py`, `tests/backend/test_inspection_evidence.py`, `tests/backend/test_inspection_policy.py`; modify `pyproject.toml`.

**Interfaces:** Produces records above; `load_inspection_policy() -> dict`, `parse_inspection_report(data: bytes) -> InspectionReport`, `serialize_inspection_report(report: InspectionReport) -> bytes`.

- [x] **Step 1: Add failing codec and policy tests.** `test_report_roundtrip_is_canonical` asserts schema `1.0`, stable newline-terminated bytes and empty mappings. Parameterize duplicate keys/IDs, extra nested fields, booleans in numeric fields, nonfinite values, unsupported versions, invalid hashes and unsafe evidence paths; each must raise `ValueError`. `test_required_check_controls_overall_status` rejects contradictory success records.
- [x] **Step 2: Run** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection_evidence.py tests/backend/test_inspection_policy.py -q`; expect missing-module failures.
- [x] **Step 3: Implement the codec and packaged policy.** Freeze exact nested identity fields for selected path/hash, header, relevant toolchain-record/lock inputs, source/archive/configuration, four patch manifests, installed models and composition inputs. Use 8 MiB maximum report/metadata input, 1 MiB per child log stream, 8 MiB child-result limit and 100,000 observations per probe. Reject counts above limits explicitly.
- [x] **Step 4: Freeze APIs from** `shared.py`, `native/cosim-worker/src/ngspice/{library,capability,abi}.rs` and the installed pinned header. Required base symbols are `ngSpice_Init`, `ngSpice_Init_Sync`, `ngSpice_Command`, `ngSpice_Circ`, `ngSpice_running`; add current production breakpoint, discontinuity and monitor functions from their actual call sites. Record consumer and evidence level per entry. Treat the five historically inspected event symbols as observations, requiring only those actually used by selected model probes. Freeze the six installed `.cm` filenames from the pinned build record; require load probes for ADC/DAC/DFF only. Add `test_policy_matches_pinned_source_and_consumers` comparing revision/archive/configuration/patches with `docker/ngspice/source.json`, lock and relevant call sites, without depending on workstation binary hashes.
- [x] **Step 5: Rerun Step 2**; expect all tests pass. Verify packaged policy and fixture inclusion when Task 6 builds the wheel.
- [x] **Step 6: Commit** only Task 1 files with `feat: define ngspice inspection policy and evidence`.

## Task 2: Passive installed identity and compatibility verification

**Files:** Create `inspection_identity.py`, `tests/backend/test_inspection_identity.py`; read existing sidecar validators and `docker/toolchain.py`.

**Interfaces:** Consumes Task 1 policy/records. Produces `inspect_identity(library: Path) -> IdentitySnapshot`, performing no native loading.

- [x] **Step 1: Add failing identity tests.** `test_missing_selected_library_returns_failed_snapshot` expects an unavailable required check and no exception. Parameterize missing/changed header, model, lock/build record and four sidecars; assert stable diagnostic codes and blocked dependent checks. Test a legitimate library symlink and spaces in installation paths. Test altered self-consistent revision/configuration/patch metadata is refused by policy. Test missing or extra model files differ from the build-record inventory.
- [x] **Step 2: Run** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection_identity.py -q`; expect missing-module failure.
- [x] **Step 3: Implement identity inspection.** Resolve the selected library strictly, derive root from the supported `tools/ngspice-storage/lib` layout, and accept the existing record location at root `toolchain-record.json`. Validate only relevant installed ngspice/header/model entries and lock/source identity, preserving complete record digest as provenance. If supporting the standalone image's `identity/toolchain-record.json`, require the same pinned layout rules and report absent lock/header explicitly; do not claim it is a complete CLI environment. Do not import Docker scripts or validate unrelated Python/FST files. Reuse all four sidecar validators and preserve their physical qualification data. Catch expected missing/malformed inputs as checks; do not fabricate identity fields. Produce sorted content hashes for before/after comparison.
- [x] **Step 4: Rerun Task 2 tests plus** `tests/backend/test_native_capability.py tests/backend/test_ngspice_storage.py tests/container/test_toolchain_lock.py`; expect pass with only documented optional prerequisites.
- [x] **Step 5: Commit** with `feat: verify installed ngspice inspection identities`.

## Task 3: Bounded isolated native inspection process

**Files:** Create `inspection_process.py`, private `inspection_worker.py` entry point, `tests/backend/test_inspection_process.py`.

**Interfaces:** `run_inspection_probe(probe_id: str, library: Path, work: Path, *, timeout_seconds: float, deadline: float) -> ProbeOutcome`. Uses monotonic absolute whole-job deadline; worker invocation is `python -m amsforge.backends.ngspice.inspection_worker --probe ID --library PATH --work DIR`.

- [x] **Step 1: Add failing supervisor tests.** `test_timeout_terminates_process_group`, `test_crash_retains_diagnostic_evidence`, `test_log_limit_is_a_failure`, `test_result_limit_is_a_failure`, `test_invalid_child_json_is_a_failure`, `test_exhausted_deadline_does_not_launch_child` and `test_parent_never_loads_native_library` pin fail/not-run codes, complete cleanup and bounded captures. Include a child whose descendant keeps a pipe open.
- [x] **Step 2: Run** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection_process.py -q`; expect import failure.
- [x] **Step 3: Implement supervision.** Drain streams incrementally with byte limits rather than unlimited `communicate()` buffering; kill/reap the process group on timeout/overflow/interruption. Validate result structure and observation count before orchestration consumes it. Write bounded logs and an explicit terminal result for failed children. Pass arguments as argv, control initialization paths and native environment, and normalize private work paths in saved evidence. Resource/deadline settings are orchestration options, not canonical elapsed-time observations.
- [x] **Step 4: Rerun Step 2**; expect pass and no surviving subprocesses.
- [x] **Step 5: Commit** with `feat: supervise bounded native inspection probes`.

## Task 4: API, model, lifecycle and OSDI composition probes

**Files:** Extend `inspection_worker.py`; create bundled gain fixture and `tests/backend/test_inspection_worker.py`.

**Interfaces:** Worker consumes policy probe IDs `api`, `adc`, `dac`, `dff`, `lifecycle`, `osdi-composition`, emits Task 3 child result and evidence files; no public executable API beyond its private module entry point.

- [x] **Step 1: Add failing worker tests using native wrapper doubles.** `test_explicit_models_and_controlled_initialization`, `test_model_success_requires_observation`, `test_expected_adc_semantic_mismatch_does_not_qualify_mapping`, `test_same_child_second_circuit_has_distinct_state`, `test_missing_composition_prerequisite_is_unavailable`, `test_paths_with_spaces_use_safe_native_aliases` and `test_probe_cleanup_waits_for_stop`. Assert model/hash provenance and bounded evidence, without treating event history as source assignments.
- [x] **Step 2: Run** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection_worker.py -q`; expect failing tests.
- [x] **Step 3: Implement probes with existing supported wrapper operations.** Inspect symbols inside the child and label symbol-only evidence. Exercise ADC 0.899/0.901 V endpoints, DAC constant -1.8 V, and DFF clock/output availability using corrected M5.1 decks; retain equality mismatch as an observation. Use controlled safe aliases for model paths. Lifecycle runs two circuits with distinct node/model names and distinguishable expected voltages through one initialized handle, observing stopped state before destruction/reload. Composition compiles the bundled gain fixture with installed OpenVAF and combines OSDI output with explicitly loaded XSPICE models in a bounded deck; verify expected gain and ADC output with fixed probe assertions, not relaxed tolerances. Capture compiler binary/version, fixture and generated OSDI hashes. Do not change M5.1 behavior or add an unsafe library reload/readback call.
- [x] **Step 4: Rerun worker tests and** `tests/backend/test_native_capability.py tests/backend/test_native_characterization.py`; expect pass. Real native results are mandatory in Task 6.
- [x] **Step 5: Commit** with `feat: exercise ngspice model compatibility and lifecycle`.

## Task 5: Inspection orchestration, atomic publication and CLI

**Files:** Create `inspection.py`, `inspection_commands.py`, `tests/backend/test_inspection.py`, `tests/backend/test_inspection_cli.py`; modify `cli.py`.

**Interfaces:** `inspect_ngspice(library: Path, output_dir: Path, *, probe_timeout: float = 15.0, timeout: float = 120.0) -> InspectionReport`; `register_backend_commands(commands) -> None`; `run_backend_command(args) -> int`.

- [x] **Step 1: Add failing orchestration tests.** Canonical repeated reports must match; changed before/after hashes must fail; unavailable prerequisites must cause explicit dependent not-run checks; independent probes continue after failure; fresh-child repeated ADC observations agree. Existing/symlinked/concurrently created destinations must be preserved; publication failure/interruption must leave no partial bundle. A failed native check must publish a failed report with artifact hashes.
- [x] **Step 2: Add failing CLI tests.** Exact interface `backend inspect ngspice --library PATH --output-dir DIR [--format text|json] [--probe-timeout SECONDS] [--timeout SECONDS]`; missing arguments/zero/negative/NaN/infinite limits return 2, missing library returns 1 with a failed bundle, all required passes return 0, failed publish returns 2. JSON stdout is `{report: <canonical report object>, output_dir: <requested destination>}`; output location is excluded from saved canonical `report.json`. Assert new dispatch occurs before source/project argument handling.
- [x] **Step 3: Run** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection.py tests/backend/test_inspection_cli.py -q`; expect failing imports/tests.
- [x] **Step 4: Implement orchestration and CLI.** Create staging under output parent, inspect passive identities, execute required probes with prerequisite graph and shared deadline, compare identities again, hash relative evidence and publish with `_publish_new_directory`. Record repeated fresh-child check separately from same-child lifecycle. Render concise English text and deterministic JSON; reserve stderr for usage/publication diagnostics. Keep runtime preflight and worker checks unchanged: the shared passive API is available for callers, but do not impose new XSPICE requirements on existing simulation paths.
- [x] **Step 5: Rerun Step 3 plus** `tests/backend/test_cli.py tests/frontend/test_cli.py tests/backend/test_native_worker_route.py`; expect pass.
- [x] **Step 6: Commit** with `feat: expose ngspice backend inspection CLI`.

## Task 6: Installed Docker/Podman qualification and evidence audit

**Files:** Create `tests/integration/backend_inspection_containers.py`, `tests/integration/test_container_backend_inspection.py`, `scripts/qualify-m81-inspection.py`, `tests/backend/test_inspection_qualification.py`; reuse existing container runner and packaging checks.

**Interfaces:** Explicit environment selectors `AMSFORGE_INSPECTION_DOCKER_IMAGE`, `AMSFORGE_INSPECTION_PODMAN_IMAGE`, `AMSFORGE_REQUIRE_INSPECTION=1`; qualification script takes both immutable image IDs, expected source revision and output directory. It emits a strict hash-indexed `acceptance.json` tying all raw evidence to revision, wheel hash and image identities.

- [x] **Step 1: Add failing gate tests.** Required mode without image/launcher fails, not skips. Tampering with acceptance evidence fails audit. Installed-wheel test rejects checkout/PYTHONPATH shadowing and missing packaged policy/fixture. Deliberate copied-installation model/sidecar corruption must produce exit 1 and failed evidence without changing pristine installed files.
- [x] **Step 2: Run** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection_qualification.py -q`; expect failure until audit/helper code exists.
- [x] **Step 3: Implement gate/audit helpers.** Build a clean wheel and install it in a pinned Python-capable CI environment using existing build tooling; record actual imported package path and digest. Run CLI from a neutral directory with network disabled, controlled writable artifacts/tmp, no source mount on Python import paths. Use a private copied root for corruption cases, preserving internal relative symlinks and build-record identity semantics. Independently run existing full toolchain verification before physical inspection. Do not modify `Dockerfile.native-cosim-worker` or existing release-required test selections.
- [x] **Step 4: Run both physical gates** with explicit immutable selected images and `AMSFORGE_REQUIRE_INSPECTION=1 PYTHONPATH=src:. .venv/bin/python -m pytest tests/integration/test_container_backend_inspection.py -q`. Expect no prerequisite skips, two successful inspections per launcher, matching canonical bytes per installation, all API/model/lifecycle/composition checks passing and both corruption cases failing as intended. Compare cross-launcher observations and content identities, recording any path-specific difference explicitly.
- [x] **Step 5: Audit acceptance index** with `PYTHONPATH=src:. .venv/bin/python scripts/qualify-m81-inspection.py --verify ARTIFACT_DIR`; expect exit 0 after recomputing every referenced artifact hash and required gate result. Unit-test and physical failures must be resolved without lowering criteria.
- [x] **Step 6: Commit** with `test: qualify installed ngspice inspection on both launchers`; bulk artifacts remain untracked.

## Task 7: Documentation, regression and acceptance decision

**Files:** Modify `README.md`, `docs/ROADMAP.md`, `docs/INSTALLATION.md`; create `docs/acceptance/m81-capability-management.md` and `tests/docs/test_m81_inspection_contract.py`.

**Interfaces:** Documents the Task 5 command and Task 6 evidence. No new source/IR/runtime contract.

- [x] **Step 1: Add failing documentation-contract test** asserting command syntax, separation from native source qualification and M8.2/M8.3 planned status; run `PYTHONPATH=src:. .venv/bin/python -m pytest tests/docs/test_m81_inspection_contract.py -q` and confirm failure.
- [x] **Step 2: Write installed usage, required layout/dependencies, exit codes, failed-bundle behavior, canonical JSON schema and lifecycle limits.** Acceptance document records exact source/wheel/images, commands, required passes, optional skip reasons and artifact-index hash. Mark M8.1 accepted only after physical and regression evidence exists; leave M5.1 no-go and later milestones intact. If gates fail, record incomplete/no-go honestly.
- [x] **Step 3: Run focused suite** `PYTHONPATH=src:. .venv/bin/python -m pytest tests/backend/test_inspection* tests/docs tests/container/test_toolchain_lock.py tests/backend/test_native_capability.py tests/backend/test_native_characterization.py tests/backend/test_native_worker_route.py -q`; expect no failures.
- [x] **Step 4: Run applicable worker regression** `cargo test --locked --manifest-path native/cosim-worker/Cargo.toml`; expect pass. Run existing independent RC/source-cross synchronization gates with explicitly selected required pinned images as documented by their current acceptance records; do not count optional skips as physical evidence.
- [x] **Step 5: Run broad regression** `PYTHONPATH=src:. .venv/bin/python -m pytest tests -q --ignore=tests/verification -k 'not cdr'`; expect no failures, document dependency/prerequisite skips separately. This respects ADR-028; unrelated frozen numeric budgets and golden data remain unchanged.
- [x] **Step 6: Self-audit spec coverage and request independent whole-branch code review.** Verify failed reports, identity mutations, native cleanup, installed-wheel import provenance and all raw qualification hashes. Resolve findings and rerun affected checks, then update acceptance with final code/package identity if code changes invalidate earlier evidence.
- [x] **Step 7: Commit** with `docs: record M8.1 capability management qualification`; report implementation, tests/results, limitations, documentation and suggested next task in Japanese. Do not push, merge or publish without session authorization.

## Self-review and execution recommendation

Coverage: Task 1 owns policy/schema; Task 2 reproducible passive identities and all patch families; Task 3 bounded isolation; Task 4 API/model/lifecycle/composition; Task 5 CLI, deterministic diagnostics and publication; Task 6 installed repeated physical gates; Task 7 documentation/regression/acceptance. Each Review Focus condition has an explicit test owner. Shared types and signatures above are the only cross-task interfaces.

Recommend native execution in this session with one fresh whole-branch reviewer.
The seven tasks share a narrow evidence contract and execute mostly in sequence;
keeping implementation context reduces handoff cost while preserving independent
review before acceptance. The owner approved native execution on 2026-10-27. All seven tasks are complete;
qualification results, environment rulings and limits are recorded in
`docs/acceptance/m81-capability-management.md`. Fresh container rebuild gates
remain outside the qualified practical regression scope after measured timeouts.
