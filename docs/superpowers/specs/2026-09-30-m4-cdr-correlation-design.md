# M4 CDR Correlation and Public Verification Design

## Purpose and agreed scope

The frozen six-source CDR has passed repeated 4096 UI physical execution.
The next checkpoint evaluates that execution against the independent frozen
reference and exposes deterministic public `verify` and `report` commands.
The user approved one architectural design covering correlation and both
commands, followed by the processing boundary, numerical and failure contract,
and provenance and testing sections.

Success means all six required metric families are measured and judged with
the existing frozen policy, with reviewable machine-readable and human-readable
results. An execution success is not a correlation success. Failed correlation
must remain visible and must not trigger reference regeneration, source
adaptation, tolerance widening, or an alternate oscillator model.

Relevant requirements are PRD Section 5.4 FR-17/18, the reporting and provenance
parts of FR-19 and Section 8, ROADMAP v0.4, and CDR_BENCHMARK Sections 6-8.
ADR-019 and ADR-020 remain in force. Clean Docker/Podman final system acceptance,
release readiness, noise equivalence, additional scenarios, and final MVP
acceptance are subsequent work. This checkpoint exercises the real qualified
CDR run through verification but does not itself claim every v0.4 criterion.

## Architecture and responsibilities

The pipeline is:

```text
Saved CDR run + frozen reference bundle
    -> input integrity and coverage validation
    -> deterministic CDR measurements
    -> six-family policy comparison
    -> versioned verification JSON
    -> Markdown or text report
```

Use focused modules in the installed `amsforge` package for input validation,
measurement, comparison, result validation/publication, and presentation.
CLI handlers connect those interfaces. These modules must not depend on
ngspice or OpenVAF startup, native callbacks, or a live simulation. A saved run
is the verification input; `report` never simulates or measures again.

The independent reference code and frozen `benchmarks/cdr/measure.py` remain
unchanged. Installed commands must work without importing the repository's
`benchmarks` or `tests` packages. The explicit reference directory supplies
the versioned data and policy. Product measurement behavior is tested against
the frozen independent measurement oracle without making the reference
generator depend on product code.

## Input contract and observation adaptation

The first supported verification profile is the frozen nominal CDR only.
Reject other profiles and unknown schemas explicitly. Read the completed run
manifest, validated schema 1.11 IR, origin map, `cdr-events.ndjson`, and
`cdr-vctrl.ndjson`, plus the run's copied source/configuration artifacts needed
to substantiate manifest hashes. Read the reference bundle's scenario, policy,
stimulus, nominal golden, convergence, and provenance records.

Verify frozen input and data hashes, source-tree identity, reference lock and
convergence evidence, and existing uncertainty/budget relationships using
product-side validation equivalent to the frozen verifier. Match run source
identities to the frozen six sources by explicit logical identity rather than
absolute checkout paths. Verify observation hashes and source origins against
the run IR/origin records. Check project, bridge, and deck evidence against
their run hashes and the supported CDR execution configuration. Do not silently
infer missing configuration provenance from the verifier's checkout.

Require the exact 4096 UI horizon, 1 ns UI, 4097-point Vctrl grid, finite
values, legal binary states, valid recovered-clock transitions, one recovered
data decision per rising edge, and the documented source-before-clock order.
Reject duplicate JSON keys, malformed records, incomplete grids, unknown
source origins, inconsistent schemas, and out-of-range or backward times.
Use rational arithmetic for time identities, windows, and edge pairing.
No resampling or event-time tolerance expansion is permitted.

The frozen measurement function expects an input record per UI and a phase
field on each waveform sample. Product observations instead record input
changes and actual Vctrl samples. Product measurement must validate the
observed input state against every frozen stimulus bit, carrying forward
only established state between recorded changes. It may not synthesize a
missing state or conceal missing required evidence. Initializer records
establish binary baselines and are not clock edges, pulses, or recovered-data
decisions. Repeated recovered-data decisions remain distinct even when their
values are equal.

VCO phase samples are not available and must not be fabricated. Phase-error
metrics use the frozen nearest-falling-clock-edge pairing rule. Compare
Vctrl on the actual fixed grid directly; unwrapped phase is not required for
any of the six accepted comparison families.

## Measurement definitions

Preserve the frozen measurement definitions: half-open 128 UI windows,
frequency from rising-edge intervals, phase error from data transitions to
nearest falling edges with earlier-edge tie breaking, four-window steady
tail, and four-window acquisition persistence. Acquisition is the beginning
of the final continuous locked suffix, at 128 UI resolution. Lock requires
the existing frequency and phase limits, including the pairing limit.

UP and DN pulse counts count rising transitions in each window. High-time
integration clips intervals to each window and includes a pulse that began
before the window. Recovered-data correctness uses the frozen integer
pipeline delay and stimulus indexing after the DUT's measured acquisition.
Record DUT and reference compared-bit counts separately; do not demand equal
counts when allowed acquisition-window differences explain them.

Measurements include per-window values, aggregate steady-state values,
Vctrl trajectory, and recovered-bit counts with units. Preserve signed
frequency and phase-bias measurements even though comparison uses absolute
differences. No global edge-by-edge equality gate is added: the independent
reference refinement checks are not additional DUT acceptance criteria.

## Comparison contract

All limits are read from the validated frozen policy; the values below
describe its current version. Boundary equality passes.

| Family | Conditions |
| --- | --- |
| Acquisition | DUT locks and absolute reference difference is at most 128 ns. |
| Frequency | Absolute difference in steady-state frequency error is at most 100 ppm. |
| Phase | Peak and signed-bias differences are each at most their separate 50 ps limits. |
| Vctrl | Every grid point satisfies both the absolute/relative comparison and absolute engineering cap below. |
| Activity | For each window and each of UP/DN, pulse-count difference is at most 10 and high-time difference is at most 1 ns. |
| Recovered data | DUT locks, compares at least 512 postlock bits, and has zero errors. |

At each Vctrl point, require
`abs(dut-reference) <= absolute + relative*abs(reference)` and
`abs(dut-reference) <= engineering_limits.control_volts`.
The frozen values are 1 mV absolute, 1% relative, and a 1 mV engineering cap.
Both conditions and effective limits are reported, even when the engineering
cap is the tighter condition. Solver controls, zero event-time tolerance,
reference uncertainty, lock thresholds, and comparison limits stay distinct.

Unmet numerical conditions produce a failed verification result. A valid
unlocked run is a numerical failure, not malformed input: acquisition fails,
and postlock recovery is marked unavailable with a reason. Other metrics
remain measurable when their required observations exist. A valid locked
run with fewer than the required postlock bits fails recovery explicitly.
Missing or malformed observation evidence is an input error, not a numerical
failure. Overall pass requires all six families to pass; unavailable metrics
cannot be treated as passing.

## Public commands and publication

```sh
amsforge verify RUN_DIR --reference benchmarks/cdr --output-dir VERIFY_DIR
amsforge report VERIFY_DIR --format markdown --output report.md
amsforge report VERIFY_DIR --format text
```

`verify` publishes a new directory containing canonical `verification.json`
only after input validation, measurement, comparison, and serialization finish.
Use private staging and atomic no-replace directory publication, following
existing project conventions. Publish a complete numerical failure report
as well as a pass report. Never overwrite a destination or mutate the run or
reference inputs. Partial output is removed on input/processing failure.

Exit codes are 0 for all-family pass, 1 for valid numerical failure, and 2
for invalid arguments, unsupported input, input-integrity failure, or other
verification/publication failure. Diagnostics identify the file, record or
field, and violated contract when available; do not invent source spans for
configuration errors.

`report` validates the saved result schema and internal consistency and renders
text or Markdown, defaulting to text on stdout. An explicit output file is
published atomically without overwriting an existing file. It returns 0 on
successful rendering, including rendering a failed verification; errors return
2. It requires no original run, reference directory, or simulator installation.

## Result schema, provenance, and determinism

Introduce verification schema 1.0 with a fixed profile identifier, overall
status, six named family results, detailed checks, DUT and reference
measurements, and provenance. Checks contain quantities, units, reference and
DUT values, differences, applied limits, status, and reasons. Use explicit
null values with reasons for unavailable values; never encode NaN or infinity.
Include per-window activity differences and all Vctrl comparison points so
failure localization does not require hidden recalculation.

Record hashes for every consumed run and reference artifact, including run
manifest, IR/origin mapping, observations, source/configuration artifacts,
stimulus, golden, convergence, frozen policy, and reference provenance.
Preserve source identity and available mappings, tool versions, container tag
and digest, native library/storage identity, integral strategy, solver and
event-time settings, and the execution revision. Record verifier package
version, algorithm identity, Python identity, and verifier revision separately.
Execution metadata must come from the saved run. Missing mandatory provenance
or an unavailable verifier revision makes verification impossible; do not
invent it or substitute a verifier environment value for execution evidence.

Hashes demonstrate content consistency, not signed authenticity. The result
does not claim attestation of container execution. Supported-profile checks
and source mappings prevent accidental comparison of incompatible models.

Canonical finite JSON and stable ordering produce byte-identical JSON and
reports for identical inputs and verifier identity. Do not add current time,
elapsed verification time, random IDs, or output-destination paths. Identify
artifacts by logical names and hashes rather than adding checkout-specific
paths to the canonical result. `report` checks required fields, unique checks,
measurement dimensions, and consistency of check/family/overall statuses.

## Validation and documentation

Before implementation, inspect existing measurement, frozen-reference,
observation, publication, CLI, and physical CDR tests. Add focused tests for:

- Golden-derived product observation fixtures yielding the frozen independent
  measurements, including initializer filtering and change-record expansion.
- Each family's equality boundary, immediately outside boundary, signed bias,
  per-window activity, spanning pulses, Vctrl relative rule/engineering cap,
  acquisition persistence, and recovered-data latency/count handling.
- Unlocked runs, insufficient postlock bits, missing or duplicate samples,
  illegal binary transitions, same-time order, nonfinite records, duplicate
  JSON keys, corrupt hashes/origins, unsupported schemas, and missing provenance.
- CLI exit codes, numerical-failure report publication, input-error cleanup,
  concurrent/pre-existing destination protection, result validation, standalone
  rendering, and repeated canonical bytes.
- The public verification command against an actual qualified full-horizon CDR
  execution with frozen hash checks before and after. Preserve a numerical
  failure report and investigate failures rather than rewriting the baseline.

Run focused tests and the practical broader regression. A physical run and
its correlation outcome must be recorded separately from synthetic tests and
optional host skips. Final clean Docker/Podman acceptance remains a later gate.

Update README CLI documentation, benchmark status prose, relevant PRD/ROADMAP
checkpoint descriptions, handoff, and a correlation acceptance record. Keep
frozen source, measurement, policy, stimulus, golden, convergence, and reference
provenance bytes unchanged. Remove obsolete execution-failure claims in
non-frozen documentation while preserving the separate raw native defect.

## Risks and handoff

The principal risks are a mismatch between change observations and frozen
measurement input, accidental use of initializer values as edges, per-window
activity errors hidden by aggregates, unverifiable configuration provenance,
and solver/backend differences that produce genuine correlation failure.
Explicit validation, independent-oracle tests, and retained failure evidence
address those risks. Qualification remains limited to the frozen finite,
noise-free scenario and ADR-020 strategy.

This specification does not authorize implementation by itself. After the
user reviews and approves this written specification, use `writing-plans`
to produce an implementation plan. Execution begins after plan review and
selection of its execution method.
