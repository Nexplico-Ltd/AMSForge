# Compatibility Policy

This document is the single compatibility policy of AMSForge. It names every versioned public
surface, gives each one a tier, and is enforced by the tests in `tests/compat/`.

## Tiers

| Tier | Promise |
| --- | --- |
| **stable** | The compatibility rules of this document hold within a major version. Changes follow the deprecation rule. |
| **provisional** | Works as documented today and may change in any minor release with a release note; never promised across versions. Promotion needs qualification evidence, an ADR and frozen fixtures. |
| **internal** | No promise: Python modules, log text, error message wording, helper scripts, file names not listed in the registry. |

## Version rules

- **Package.** `MAJOR.MINOR.PATCH`. A breaking change to any stable surface needs a new MAJOR.
  A new stable surface (a command, an option, an optional field, a new stable schema minor) is a
  MINOR change. Fixes that keep every stable surface are PATCH. Provisional and internal surfaces
  never force a MAJOR. The package version in the tree is 1.0.0, whose publication is pending;
  this policy defines what 1.0.0 promises.
- **Schemas.** `schema_version` is `"MAJOR.MINOR"`. Writers emit exactly the version their
  document names. `state.json` of the harness has no `schema_version` of its own and is covered by
  the `harness-output` row.
- **Stable CLI.** The command names, the option names and the `--format` choices listed in
  `tests/compat/cli_surface.json` for `analyze`, `compile` (`--emit-ir`, `--backend ngspice`),
  `simulate` (pure-analog, with `--testbench`), `check` and `skill list|install`, and the exit
  codes documented in [LOOP_CONTRACT.md](LOOP_CONTRACT.md) and [SPEC_CHECK.md](SPEC_CHECK.md).
  The documented inconsistencies between exit code 1 and exit code 2 across commands are frozen
  until the next major release. Mixed-signal, project and cosim options of the same commands
  (`--project`, `--bridges`, `--event-engine`, `--cosim-backend`, `--until-tick`, `--probe-plan`,
  `--recording-policy`, `--solver-profile`, `--numerical-policy`) are provisional. `verify`,
  `report`, `backend` and `probe` are provisional.
- **Diagnostic codes.** The registry in [LOOP_CONTRACT.md](LOOP_CONTRACT.md) and its stability
  policy apply; the supported-subset classification statuses are stable.

## Output and input formats

- **Output formats** (AMSForge writes, others read: analysis report, envelope, check result,
  run manifest, harness output, exports). Within a major version only additive changes are made:
  new optional fields, new enum values, new diagnostic codes. Consumers must ignore unknown
  fields. Removing, renaming or re-typing a field, or changing its meaning, is a new major.
  `tests/compat/test_output_formats.py` checks that the current output is a structural superset
  of the frozen baseline.
- **Input formats** (AMSForge reads: spec check file, probe configuration, AMS-IR read back, run
  directories). A stable major stays readable for every minor ever documented. AMSForge keeps
  rejecting unknown keys and unknown or future versions, because it must never silently translate
  an input it does not understand. A new minor may add optional keys, so an older AMSForge
  rejects a newer file; that forward incompatibility is by design. That the rejection happens is
  promised; its message wording is not (today the spec check file, the probe configuration and the
  IR reader name the unsupported version).
- **Saved artifacts.** A file or run directory written by any release of the same major stays
  readable by later releases of that major. The frozen fixtures prove it.

## Deprecation

A stable surface is first marked deprecated in the table below and in the release notes. It keeps
working for at least one full minor release, emits a `warning` diagnostic with a code in the
reserved range `AF9xxx` where the surface has a diagnostics channel, and is removed only in the next
major release. Nothing is deprecated at 1.0.

| Surface | Deprecated in | Removal not before | Replacement |
| --- | --- | --- | --- |

## Migration notes

Every new schema major, and every new AMS-IR minor, ships a migration note in the specification of
that format ([AMS_IR_SPEC.md](AMS_IR_SPEC.md) for AMS-IR). No migration tool is promised.

## Supported environment

A stable claim covers only this environment: Linux, Python 3.11 or newer, ngspice 44.2 and
OpenVAF 23.5.0 as pinned by the container runtime ([CONTAINER_RUNTIME.md](CONTAINER_RUNTIME.md)).
Other platforms, Python versions and tool versions are outside the promise.

## Registry

Each row is one format at one `schema_version`. The sources are paths under `src/amsforge/`
(a trailing `/` is a directory prefix). A test scans the source tree for version literals and
fails when a literal has no row here or a row has no matching literal in its sources.

| Format | Version | Tier | Sources |
| --- | --- | --- | --- |
| `ir` | `1.0` | stable | `backends/ngspice/lower.py`, `ir/validate.py` |
| `ir` | `1.1` | stable | `ir/build.py`, `ir/build_project.py`, `ir/codec.py`, `ir/cross.py`, `ir/partition.py`, `ir/validate.py` |
| `ir` | `1.2` | provisional | `backends/ngspice/lower.py`, `ir/codec.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/rust_core/lower.py` |
| `ir` | `1.3` | provisional | `ir/codec.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/rust_core/lower.py` |
| `ir` | `1.4` | provisional | `ir/codec.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/rust_core/lower.py` |
| `ir` | `1.5` | provisional | `ir/codec.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/rust_core/lower.py` |
| `ir` | `1.6` | provisional | `ir/codec.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/rust_core/lower.py` |
| `ir` | `1.7` | provisional | `ir/codec.py`, `ir/partition.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/cosim_contracts.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/rust_core/lower.py`, `runtime/rust_core/physical_lower.py` |
| `ir` | `1.8` | provisional | `backends/ngspice/mixed_simulate.py`, `ir/codec.py`, `ir/partition.py`, `ir/validate.py`, `probes/inspection/inputs.py` |
| `ir` | `1.9` | stable | `ir/build.py`, `ir/codec.py`, `ir/extended_validate.py`, `ir/validate.py`, `probes/inspection/inputs.py` |
| `ir` | `1.10` | provisional | `ir/codec.py`, `ir/partition.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/cosim_contracts.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/event_values.py`, `runtime/rust_core/lower.py`, `runtime/rust_core/physical_lower.py` |
| `ir` | `1.11` | provisional | `ir/build_project.py`, `ir/codec.py`, `ir/cross.py`, `ir/extended_validate.py`, `ir/partition.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `runtime/cosim_contracts.py`, `runtime/event_executor.py`, `runtime/event_session.py`, `runtime/event_values.py`, `runtime/rust_core/lower.py`, `runtime/rust_core/physical_lower.py`, `verification/inputs.py` |
| `ir` | `1.12` | provisional | `ir/build_project.py`, `ir/codec.py`, `ir/cross.py`, `ir/extended_codec.py`, `ir/partition.py`, `ir/validate.py`, `probes/inspection/inputs.py`, `project_job_publish.py`, `runtime/cosim_contracts.py`, `runtime/event_session.py`, `runtime/event_values.py`, `runtime/rust_core/lower.py`, `runtime/rust_core/physical_lower.py`, `verification/execution_evidence.py`, `verification/source_cross.py` |
| `analysis-report` | `1.0` | stable | `agent_skills/amsforge-diagnostics/scripts/analyze.py`, `frontend/report.py` |
| `bridge-config` | `1.0` | provisional | `bridges/config.py`, `bridges/model.py` |
| `bridge-config` | `1.1` | provisional | `bridges/config.py` |
| `check-result` | `1.0` | stable | `spec_check/evaluate.py` |
| `diagnostics-helper-output` | `1.0` | provisional | `agent_skills/amsforge-diagnostics/scripts/analyze.py` |
| `event-run-manifest` | `1.0` | provisional | `runtime/event_publish.py`, `runtime/event_session.py`, `runtime/mixed_publish.py` |
| `harness-output` | `1.0` | stable | `agent_skills/amsforge-harness/scripts/harness.py` |
| `loop-envelope` | `1.0` | stable | `loop_contract/envelope.py` |
| `native-core` | `1.0` | provisional | `runtime/rust_core/adapter.py`, `runtime/rust_core/provenance.py` |
| `native-core` | `2.0` | provisional | `runtime/rust_core/native_worker.py`, `runtime/rust_core/provenance.py` |
| `ngspice-evidence` | `1.0` | provisional | `backends/ngspice/cosim_adapter.py`, `backends/ngspice/crossing.py`, `backends/ngspice/inspection_evidence.py`, `backends/ngspice/inspection_identity.py`, `backends/ngspice/mixed_simulate.py`, `backends/ngspice/native_evidence.py`, `backends/ngspice/native_experiment.py`, `backends/ngspice/solver_evidence.py`, `backends/ngspice/solver_profile.py`, `backends/ngspice/source_cross.py`, `backends/ngspice/supervised_adapter.py` |
| `performance-record` | `1.0` | provisional | `performance/codec.py`, `performance/report.py`, `performance/worker.py` |
| `prepared-mixed` | `1.0` | provisional | `prepared_mixed/codec.py`, `prepared_mixed/identity.py`, `prepared_mixed/model.py`, `prepared_mixed/prepare.py` |
| `probe-config` | `1.0` | stable | `probes/config.py` |
| `probe-export` | `1.0` | provisional | `probes/recording/export.py`, `probes/recording/fst_export.py` |
| `probe-project-recording` | `1.0` | provisional | `probes/recording/project.py` |
| `probe-recording` | `1.0` | stable | `probes/recording/codec.py`, `probes/recording/model.py`, `probes/recording/policy.py` |
| `probe-selection-plan` | `1.0` | provisional | `probes/approval.py`, `probes/model.py`, `probes/resolve.py` |
| `project-config` | `1.0` | provisional | `project.py`, `project_commands.py`, `project_job_resources.py`, `project_job_worker.py` |
| `project-job-protocol` | `1.0` | provisional | `project_job_protocol.py`, `project_job_publish.py` |
| `project-job-protocol` | `1.1` | provisional | `project_job_protocol.py` |
| `project-job-protocol` | `1.2` | provisional | `project_job_protocol.py` |
| `project-job-protocol` | `1.3` | provisional | `project_job_protocol.py` |
| `simulate-manifest` | `1.0` | stable | `backends/ngspice/provenance.py`, `spec_check/run.py` |
| `spec-check-file` | `1.0` | stable | `spec_check/spec.py` |
| `verification-result` | `1.0` | provisional | `verification/execution_evidence.py`, `verification/inputs.py`, `verification/reference.py`, `verification/result.py`, `verification/source_cross.py`, `verification/source_cross_replay.py` |
| `verification-result` | `1.1` | provisional | `verification/report.py`, `verification/result.py` |
| `probe-inspection` | `1.0` | provisional | `probes/inspection/inputs.py` |
| `probe-inspection` | `1.1` | provisional | `probes/inspection/inputs.py` |

## Frozen fixtures

Every stable registry row owns `tests/compat/fixtures/<format>/<version>/` with a `SHA256SUMS`
file (origins are listed in the README of that directory). Output formats are compared by
structure, input formats must be accepted by the current reader. A fixture is never edited to make
a test pass: a new minor gets a new directory, and changing or deleting a fixture needs an ADR.
A provisional row is promoted to stable only with qualification evidence, an ADR and frozen
fixtures. The decision is recorded in ADR-046 in [DECISIONS.md](DECISIONS.md).
