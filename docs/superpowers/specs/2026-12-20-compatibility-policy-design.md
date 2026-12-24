# Compatibility Policy: Stability Tiers, Version Rules and Enforcement

Date: 2026-12-20. Status: draft for owner approval.
Part 4 of 4 of the v1.0 "AI-driven spec-to-Verilog-AMS harness" work (spec check ADR-043, loop
contract ADR-044, agent skill ADR-045 are done).

## Intent

v1.0 is "Stable Engineering Workflow". The ROADMAP asks for published CLI, configuration and
artifact compatibility policies, documented schema evolution and migration, stable probe/export
formats, and "stable release claims limited to qualified scope". An AI agent (or any script) that
drives AMSForge as a harness must be able to rely on the loop's interfaces across versions.

Today there is no common policy: more than 40 schema-versioned formats exist (analysis report 1.0,
AMS-IR 1.0 to 1.12, mixed 1.8, protocol 1.3, envelope 1.0, check 1.0, manifests, performance
records, ...); two have local policies (AMS-IR spec, loop contract); most readers require an exact
version string; the package is 0.4.0 with no stated relation to schema versions; there is no
deprecation rule. Declaring everything stable would promise what is not qualified, so the owner
chose approach A: tiers.

## Goals

- `docs/COMPATIBILITY.md`: the policy and one registry of every public surface with its tier.
- Tests that enforce the policy: an automatic registry check, frozen reference artifacts that the
  current code must keep reading, and a snapshot of the stable CLI surface.
- A deprecation rule and a migration-note rule that a future change can follow.

## Non-goals

- A migration tool (`amsforge migrate`) or automatic upgrade of saved artifacts.
- Python API stability (the importable modules are internal; the CLI and the files are the surface).
- Any promise for mixed-signal, cosim, native/Rust, performance or prepared-protocol formats.
- Platforms other than Linux, Python below 3.11, tool versions other than the pinned ones.
- The 1.0.0 release itself: bumping `__version__`, publication gates and the release checklist stay
  with the M4.1 and release processes. This work defines what the version number will mean.
- Deprecation machinery in code (nothing is deprecated at 1.0; the rule is documented only).

## Anti-goals

- Promising behavior that has no qualification evidence behind it.
- A registry that can drift from the code without a test failing.
- Editing a frozen fixture to make a compatibility test pass (AGENTS.md: never modify golden
  data to pass a test).

## Constraints

- Docs, comments, commit messages in English; two-line license header on new `.py` files.
- The existing text CLI, exit codes, envelope 1.0, check result 1.0 and all existing schemas do
  not change in this work (it documents and freezes them).
- No new runtime dependency.

## Approaches considered

- **A. Tiers with a registry and tests (chosen by the owner).**
- B. Everything stable: too broad, unverifiable for mixed-signal formats.
- C. Only the agent loop: too narrow; the ROADMAP also names IR and probe/export formats.

## Design

### Tiers

| Tier | Promise |
| --- | --- |
| **stable** | Compatibility rules below hold within a major version. Changes follow the deprecation rule. |
| **provisional** | Works as documented today, may change in any minor release with a release note; never promised across versions. Promotion needs qualification evidence, an ADR and frozen fixtures. |
| **internal** | No promise: Python modules, log text, error message wording, helper scripts, file names not listed in the registry. |

### What is stable at v1.0 (my calls; the registry is the authority)

- CLI commands `analyze`, `compile` (`--emit-ir`, `--backend ngspice`), `simulate` (pure-analog
  with `--testbench`), `check`, `skill list|install`: command names, option names and meaning,
  exit codes as documented (including the documented 1-versus-2 inconsistencies, which stay
  until a major release), `--format` values.
- Formats: analysis report 1.0 (`analyze --format json`); loop envelope 1.0; spec check file 1.0;
  check result 1.0; `simulate` run directory (manifest 1.0, `trace.dat` layout, `testbench.cir`,
  `model.va`/`.osdi` names); AMS-IR versions the pure-analog path writes and accepts (1.0, 1.1 and
  the pure-analog `ddt` schema 1.9); harness helper output 1.0 and `lock.json`/`state.json` 1.0;
  probe selection configuration 1.0 and the probe recording schema 1.0 with its CSV export layout.
- Diagnostic codes (registry in `docs/LOOP_CONTRACT.md`) and the supported-subset classification
  statuses.

Provisional: event-only and mixed/project IR (1.2 to 1.8, 1.10 to 1.12), bridges and project
configurations, `verify`/`report` evidence formats, FST export, probe inspection output, solver
profile, cosim and prepared protocols, performance records, native/Rust artifacts. Internal: the
rest. The builder confirms each classification against the code and fixes the table; a format
the builder cannot qualify stays provisional.

### Version rules

- Package: MAJOR.MINOR.PATCH. A breaking change to any stable surface needs a new MAJOR; new
  stable surface (a command, option, optional field, new stable schema minor) is MINOR; fixes
  that keep every stable surface are PATCH. Provisional and internal surfaces never force a MAJOR.
- Schemas: `schema_version` is `"MAJOR.MINOR"`. Writers emit the exact version they document.
- Output formats (AMSForge writes, others read: report, envelope, check result, manifest,
  helper output, exports): within a major only additive changes: new optional fields, new enum
  values, new diagnostic codes. Consumers must ignore unknown fields. Removing, renaming or
  re-typing a field, or changing its meaning, is a new major.
- Input formats (AMSForge reads: spec check file, probe configuration, IR when read back): a
  stable major stays readable for every minor ever documented. AMSForge keeps rejecting unknown
  keys and unknown or future versions with a diagnostic that names the version, because it must
  never silently translate. A new minor may add optional keys; an older AMSForge therefore rejects
  a newer file clearly. That forward incompatibility is by design.
- Saved artifacts: a run directory or file written by any release of the same major must stay
  readable by later releases of that major (frozen fixtures prove it).
- Deprecation: a stable surface is first marked deprecated in `docs/COMPATIBILITY.md` (a
  deprecations table, empty at 1.0) and in the release notes, keeps working for at least one full
  minor release, emits a `warning` (reserved diagnostic code range `AF9xxx`) where the surface
  has a diagnostics channel, and is removed only in the next major.
- Migration: every new schema major or IR minor ships a migration note in its spec document (the
  existing AMS-IR practice, extended to all stable formats). Tooling is not promised.
- Supported environment: Linux, Python 3.11 or newer, the pinned ngspice (44.2) and OpenVAF
  versions of the container runtime (copied from `docs/CONTAINER_RUNTIME.md` by the builder). A
  stable claim covers only that environment.

### Enforcement tests (`tests/compat/`)

- **Registry test:** a scan of `src/` finds every `schema_version` value written or required
  (the method is the builder's, and must also see the version tuples in `runtime/`); each must
  appear in the registry table with a tier, and each registry row must exist in the code. A new
  unregistered schema version fails the test, as the `AF`/`CHK` registry test does.
- **Frozen fixtures:** `tests/compat/fixtures/<format>/<version>/` holds artifacts written by the
  current code at baseline (the builder generates them once from real runs or existing test
  helpers) and a `SHA256SUMS` file; one test verifies the hashes (so nobody edits a fixture
  silently), another loads each fixture with the current reader or validator and asserts
  acceptance. Adding a fixture for a new minor is allowed; changing or deleting one needs an ADR.
- **CLI snapshot:** for each stable command, the set of option strings, `--format` choices and
  documented exit codes, stored in a JSON file in `tests/compat/`; removing or renaming an entry
  fails the test, adding one requires updating the snapshot (a minor change, documented).
- **Policy/doc consistency:** `docs/COMPATIBILITY.md` contains the registry and deprecation tables
  the tests read, plus links from README, `docs/LOOP_CONTRACT.md` (whose envelope policy now defers
  to it) and `docs/AMS_IR_SPEC.md`.

### Documentation

`docs/COMPATIBILITY.md` (new), ADR-046 in `docs/DECISIONS.md`, README link, ROADMAP v1.0 status
(all four parts implemented; the 1.0.0 release gates remain), a line in `docs/AGENT_SKILL.md`
saying which surfaces the helper relies on.

## Risks and open items for the builder

- Some formats are produced in several places (IR minors, `1.0` blocks inside manifests); the
  registry needs a stable naming for each. The scan must not treat nested block versions as
  top-level formats unless they are saved artifacts.
- Hand-building a probe recording fixture may need a project run; if no clean fixture can be
  produced offline, that row is provisional until it can (do not fake a fixture).
- The 1-versus-2 exit-code inconsistencies are frozen, not fixed.
- Whether `verify`/`report`, `backend` and `probe list/inspect` need any stable promise is left
  provisional.

## Left to the builder

Scan implementation, fixture generation, the exact registry rows and names, the snapshot file
format and the wording of the document, within the constraints here.
