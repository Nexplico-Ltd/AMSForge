# M8.1 ngspice/XSPICE Capability and Model Management

Date: 2026-10-27
Status: Approved by the owner on 2026-10-27

## Intent and requirement

Implement the M8.1 deliverable in ROADMAP.md: inventory required APIs, model
libraries and downstream patches by actual binary identity, and validate loading,
compatibility, lifecycle and reproducible build inputs. Provide a shared internal
inspection core and a thin public CLI for users and CI. This is infrastructure
qualification, independent of M8.2 native execution feasibility and M8.3 adoption.

The owner selected M8.1 and accepted the recommended internal-core-plus-CLI
approach. The owner approved the design and selected native implementation on 2026-10-27.

## Current implementation and constraints

Production mixed execution uses the standalone Rust/ngspice worker under ADR-036.
Frontend and AMS-IR semantics remain backend-neutral. Python compilation, CLI and
independent verification remain active; Python/hybrid execution is archived.

Existing storage, discontinuity, crossing and source-cross validators bind
sidecars to the actual shared library. docker/toolchain.py binds installed files
to the toolchain lock and validates production capabilities. The M5.1
native_capability.py experiment hashes installed .cm files and probes ADC/DAC/DFF
in isolated children. Its identity capture checks the first three patch families,
but not source-cross. These are reusable components, not a complete public
management interface.

M5.1 found actual semantic mismatches in built-in models. Its capability evidence
schema 1.0 and no-go records remain unchanged. qualified_mappings() remains empty.
Model presence, exported symbols, lifecycle success and source-semantic
qualification must remain separate claims.

## Goals, non-goals and anti-goals

Goals:

- Identify the selected production library, installed code-model files, relevant
  header, four downstream patch families and reproducible build record.
- Describe an explicit inventory of required APIs and model probes, with evidence
  for availability and exercised behavior.
- Detect missing files, changed bytes, incompatible identities, native load
  failures, crashes, timeouts and lifecycle contamination deterministically.
- Expose human-readable and versioned JSON inspection results, reusing the same
  passive verification core used for execution preflight where applicable.
- Qualify the installed command on pinned Docker and Podman environments.

Non-goals:

- No simulator upgrade, new patch, custom code model, native source mapping,
  automatic installation, engine fallback or performance claim.
- No new source subset, IR schema, simulation manifest schema or waveform budget.
- No general plugin manager, arbitrary model-path search or remote registry.
- No rerunning physical probes on every simulation invocation.

Anti-goals include accepting self-consistent metadata without matching the
packaged build policy, treating a skipped check as success, and promoting
state-change histories into source assignment or scheduling evidence.

## Approaches

1. Internal verification only: smaller interface, but manual inspection and CI
   still depend on repository scripts.
2. Shared verification plus a thin inspection CLI: one result contract for users,
   CI and applicable passive preflight checks, with modest public-interface cost.
   Selected by the owner following the recommendation.

## Public interface

Proposed command:

```sh
amsforge backend inspect ngspice --library PATH --output-dir DIR
amsforge backend inspect ngspice --library PATH --output-dir DIR --format json
```

The library and new output directory are required, avoiding a second implicit
library-discovery policy. The selected supported installation supplies model,
header and build-record locations through its pinned layout; no host search-path
fallback is allowed. Model libraries are loaded explicitly from that layout.
The output format defaults to text. Both formats describe the same report.

The command performs passive checks and bounded native probes. Text/JSON stdout
contains the inspection result and artifact location; stderr is reserved for
usage or operational diagnostics. Exit 0 means every M8.1 required check passed;
exit 1 means a completed inspection found missing, incompatible or failed
capabilities; exit 2 means invalid arguments or failure to publish the inspection
bundle. Missing selected native files count as exit 1, not a usage error.

A completed failed inspection still publishes a report, logs and available
evidence. It is labeled failed throughout. Publication uses the existing atomic
no-replace directory helper. An existing output directory is never overwritten;
an interrupted inspection publishes no partial bundle. Crashed or timed-out
probe children produce failed checks, while remaining independent checks can
complete. Dependent checks are explicitly not run with prerequisite reasons.

## Internal architecture

Keep the new inventory, codec, verifier and probe orchestration inside
backends/ngspice. cli.py parses arguments and renders results. Do not import
docker/toolchain.py from an installed wheel: package the small supported ngspice
build-policy data and validate its consistency with repository build inputs.
Share existing sidecar validators instead of introducing weaker duplicates.

Use a declarative inventory of API names, patch capabilities, model files and
probe identifiers. Its policy version and digest are recorded in every report.
Extract required API names from actual production wrapper/worker call sites and
the pinned header during implementation. Each entry states its consumer and
whether it requires symbol presence, ABI exercise or behavioral evidence. APIs
seen only in newer manuals are not required capabilities. Historical unavailable
event APIs may be reported as optional observations without failing inspection.

Inventory all installed .cm files against the supported build record, then
exercise adc_bridge, dac_bridge and d_dff as the bounded M8.1 model set.
Other model files receive file-identity evidence only, clearly labeled untested
at model level. Reuse safe M5.1 probe decks where useful. Preserve its semantic
counterexamples as observations; expected ADC semantic mismatches do not fail
model-availability checks and never become qualified mappings.

Passive identity verification is callable separately from physical probing.
Production Python launch/preflight code may consume this shared passive routine
where the same checks already apply. Retain Rust worker checks and their
defense-in-depth boundary; do not replace independent worker validation with a
Python report. Full toolchain verification stays a separate build/CI gate;
inspection verifies the ngspice-relevant installed files against that record and
the packaged supported policy. It does not certify unrelated tools or the whole
worker installation.

## Evidence contract

Introduce a separate M8.1 report schema 1.0 rather than changing M5.1 evidence.
Use strict JSON validation: exact fields, duplicate-key rejection, finite values,
bounded input sizes, unique identifiers and valid lowercase SHA-256 digests.
The report contains:

- Schema and inspection-policy versions, overall status and empty qualified
  native-mapping inventory.
- Resolved selected library path and hash; relevant build-record, lock, header,
  source archive, revision, configure settings and patch identities.
- Sorted installed model identities and explicit loading provenance.
- Checks with stable IDs, required/optional classification, status, diagnostic
  code, prerequisite references and evidence-file hashes.
- An explicit distinction between verified metadata, symbol presence, exercised
  ABI, model loading and observed behavior. No source qualification is inferred.

Check statuses are pass, fail, unavailable and not-run. Every required check must
pass for overall success. Missing optional capabilities are visible but do not
fail the result. Unexpected probe crashes always fail their checks.

Store generated decks, controlled initialization files, stdout/stderr and parsed
observations with hashes in the bundle. Paths inside the bundle are relative
and validated against traversal. Report paths to installed files separately from
content identities. Do not include timestamps, random temporary paths or elapsed
time in canonical evidence. Diagnostics redact private temporary directory names.
Repeated runs over the same installation and observations produce identical
canonical report bytes. Launcher/image identity belongs in the qualification
record, not a fabricated claim from inside an ordinary installed command.

Capture relevant identities before and after native probing. Any change fails
inspection. Saved reports are observations, not authority for later execution:
execution rechecks installed identities through existing preflight boundaries.
Hashes establish provenance and consistency, not publisher authenticity or
bit-for-bit reproducibility across machines.

## Native isolation and lifecycle

Run native inspection in supervised child processes with fixed per-probe
deadlines and a whole-inspection deadline. Proposed defaults are 15 seconds per
probe and 120 seconds overall, exposed as positive finite command options for
slower CI hosts. Bound captured logs and observations; exceeding a limit is an
explicit failure. Children use controlled initialization and explicit model
paths, without inheriting user ngspice startup files. Parent processes never
load the library merely to inspect it.

Required lifecycle evidence covers initialization, loading, bounded transient
execution, stopped-state inspection, circuit destruction, and loading/running a
second circuit in the same child. The second circuit uses distinct names and
expected outputs to expose stale state. Also repeat the same workload in fresh
children to establish process isolation. Use supported existing wrapper cleanup
operations; do not assume unloading/reloading a native library in one process is
safe. Include representative OSDI-plus-XSPICE composition with a bundled existing
supported analog fixture, so isolated built-in-model success is not the only
compatibility evidence. Record its OpenVAF/OSDI input identities as dependencies,
without broadening the command into general OpenVAF management.

Do not reuse unsafe generic model readback or pre-init calls documented in M5.1.
Do not use event histories to infer nullable startup, assignment multiplicity,
active/NBA/delta phases or exact rational timing.

## Validation and acceptance

Before implementation, inspect existing native evidence, sidecar, toolchain,
worker preflight and CLI tests. Add focused tests for strict report parsing,
stable rendering, explicit prerequisites, missing models/APIs/sidecars, changed
library/header/model/build records, unsupported policy, and evidence traversal.
Use controlled child results for timeout, crash, malformed output, output limits
and publication failure tests. Ensure a failing inspection cannot report success
and an optional missing API cannot hide a required failure.

Physical gates run the installed wheel in explicitly selected pinned Docker and
Podman images. In each, inspect twice, verify report/artifact hashes and stable
results, exercise same-child lifecycle and composition, and check deliberate
model/sidecar corruption using private copied installations. Required gate
prerequisites fail explicitly rather than skip. Keep M5.1 no-go assertions and
existing source-cross qualification unchanged.

Run focused backend/CLI/toolchain tests, applicable Rust worker regression,
independent synchronization checks and the practical broad regression suite.
Respect ADR-028 CI exclusions. Document exact commands, source/package and image
identities, results and limitations in docs/acceptance/m81-capability-management.md.
Physical inspection acceptance is required; unit tests alone cannot close M8.1.

Update README.md, ROADMAP.md and relevant installation/backend documentation
when implementing the public command. Do not mark M8.2/M8.3 complete or adopt
native mappings. Record any implementation-time departure from this design.

## Expected implementation boundaries and builder choices

Likely changes: cli.py; new ngspice inspection/policy modules; narrow reuse of
existing native probe helpers and passive preflight; wheel package-data settings;
backend/CLI/container tests; qualification script and documentation. Existing
M5.1 public artifacts keep their contract.

The builder chooses internal module names, exact diagnostic wording and the
smallest suitable existing analog fixture. Freeze the API inventory, exact probe
matrix and resource limits in tests before physical qualification. Resolve
routine implementation choices within this scope; a new patch, simulator change,
execution semantic change or weakened acceptance criterion requires a separate
design decision.
