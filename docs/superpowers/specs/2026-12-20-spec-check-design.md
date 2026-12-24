# Spec Check: `amsforge check` for Pure-Analog Transient Runs

Date: 2026-12-20. Status: draft for owner approval.
Part 1 of 4 of the v1.0 "AI-driven spec-to-Verilog-AMS harness" work (order:
spec check, loop contract and schema policy, agent skill, compatibility policy).

## Intent

Humans write a design spec with numeric requirements (rise time, gain) and
reference waveforms. An AI agent converts the design to a Verilog-AMS model
outside AMSForge. AMSForge is the deterministic harness that decides whether the
model meets the spec. Today nothing in AMSForge can say that: the existing
`verification/` measurements and comparison are CDR-specific, and M6.3
inspection performs no interpolation, tolerance or two-run comparison
(`docs/PROBES.md`). Measurement semantics must live in tested, deterministic
code, never in agent-written scripts (AGENTS.md: Mission, Hard Rules).

## Goals

- A new command `amsforge check` that evaluates a human-written spec check
  file against the saved result of a pure-analog `amsforge simulate` run and
  returns a machine-readable verdict per requirement and overall.
- Scalar requirements: rise time, fall time, gain, final value, minimum and
  maximum amplitude.
- Waveform requirement: the DUT waveform stays inside a value tolerance band
  around a reference waveform.
- Every verdict is reproducible: same run, same spec file, same tool version,
  same verdict, with the spec file hash and input hashes recorded.

## Non-goals

- AC analysis (gain here is measured in transient analysis only).
- Mixed-signal projects and M6.2 recordings. They are a second input path added
  later behind the same measurement core; this design must not preclude it.
- A time-shift tolerance for waveform comparison (value band only).
- Plots, HTML, GUI, a public Python API, converting prose specs into check
  files, or running simulations from `check`.
- Any change to `simulate`, the frontend, the IR or existing schemas.

## Anti-goals

- The agent that writes the model must not be able to weaken the pass criteria
  through the CLI. No flag overrides a limit or tolerance. The spec file hash is
  in every result, and an optional `--expect-spec-sha256` lets a caller pin the
  file a human approved.
- Never report a pass on insufficient data (no crossing, too few points,
  reference span too short). Those are errors.
- Never silently choose among ambiguous signals or levels.

## Constraints

- Input is the output directory of `amsforge simulate SOURCE --testbench DECK`:
  `manifest.json`, `trace.dat` (ngspice `wrdata` text with `set wr_singlescale`
  and `set wr_vecnames`: header `time v(in) v(out)`, then whitespace-separated
  rows) and the copied deck. The deck is user-supplied and must write the
  signals the spec names. `check` does not edit the run.
- ngspice `wrdata` prints a limited number of digits. Measurement uncertainty is
  therefore bounded by trace precision and by transient step density. The
  result reports point counts so a caller can judge this (see Risks).
- Time values are exact decimal strings in the spec; trace values are IEEE
  float64. Arithmetic is plain float64 with a fixed evaluation order and no
  platform-dependent math beyond `+ - * /` and comparisons, so results are
  deterministic on the supported builds.
- Python only, in a new package `src/amsforge/spec_check/`, independent of
  ngspice backend internals. It reads saved artifacts only.
- Docs, comments and commit messages in English (AGENTS.md).

## Approaches considered

- **A. Declarative spec check file plus deterministic `amsforge check`.**
  Measurement semantics are in tested code. Costs one implementation per
  measurement kind. **Chosen by the owner.**
- B. Stabilize only the existing waveform comparison and let the agent compute
  scalars. Rejected: the definition of rise time would vary with each
  agent-written script, which moves semantics outside tested code.
- C. Run user-defined measurement scripts. Rejected: not reproducible, and it
  trusts AI-generated judging logic.

The owner also chose a value-only tolerance band (no time shift) and
pure-analog input first.

## Design

### Command

```sh
amsforge check --run RUN_DIR --spec check.json \
  [--expect-spec-sha256 HEX] [--output result.json]
```

Result JSON goes to stdout, or atomically to a new `--output` file (same
publishing rules as other commands: new destination, existing parent, no
replacement). Exit codes:

- 0: every requirement passed.
- 1: at least one requirement failed and none errored.
- 2: the verdict cannot be trusted: invalid input, unsupported request,
  unreadable or inconsistent run, any requirement in `error`, or an operational
  failure.

This follows the existing `verify` convention (pass 0, failed verification 1,
unverifiable input or processing failure 2; `docs/PRD.md`), not the M6.3
probe convention where 1 means operational failure. Operational failures are
distinguished from input errors by a diagnostic code, not by the exit number.

### Spec check file (schema 1.0, JSON)

Strict: unknown fields, duplicate keys, duplicate requirement ids and
non-finite numbers are rejected.

```json
{
  "schema_version": "1.0",
  "requirements": [
    {"id": "rise", "kind": "rise_time", "signal": "v(out)",
     "window": {"from": "0", "to": "1e-6"},
     "levels": {"low": 0.0, "high": 1.0},
     "thresholds": {"low": 0.1, "high": 0.9},
     "max": 2.2e-9},
    {"id": "gain", "kind": "gain", "output": "v(out)", "input": "v(in)",
     "window": {"from": "5e-6", "to": "1e-5"},
     "unit": "dB", "min": 19.5, "max": 20.5},
    {"id": "wave", "kind": "waveform_band", "signal": "v(out)",
     "reference": {"path": "ref/out.csv", "sha256": "..."},
     "window": {"from": "0", "to": "1e-5"},
     "band": {"abs": 0.01, "rel": 0.0}}
  ]
}
```

- `signal` names match `trace.dat` header names exactly; unknown or ambiguous
  names are errors.
- Times are decimal strings in seconds; `window` is inclusive and required.
- Scalar limits are `min`, `max` or both (at least one). Units are explicit.
- `reference` paths resolve relative to the spec file and must be regular files
  (no symlinks); the declared `sha256` must match.

### Measurement definitions

All measurements use only trace points inside the window, plus linear
interpolation between adjacent trace points where a crossing needs it.

- `rise_time`: the first time `v` crosses `low + lt*(high-low)` going up, then
  the first later time it crosses `low + ht*(high-low)` going up; result is the
  difference. Defaults `lt=0.1`, `ht=0.9`. `levels` are explicit numbers, or
  the string `"auto"` meaning window minimum and maximum. `fall_time` is the
  mirror (falling crossings of the high then low thresholds).
- `gain`: output peak-to-peak divided by input peak-to-peak over the window.
  Option `"basis": "mean"` uses the time-weighted (trapezoidal) means instead,
  for DC-style steps. `unit` is `"V/V"` or `"dB"` (`20*log10`). A zero input
  span or mean is an error.
- `final_value`: time-weighted mean over the window.
- `min_value` / `max_value`: extremes over the window (sampled points only).
- `waveform_band`: for each trace point in the window, linearly interpolate the
  reference at that time and require
  `|dut - ref| <= abs + rel*|ref|`. Result carries evaluated count, violation
  count, worst violation (value, time, margin) and the minimum margin. Any
  violation fails. Any trace point in the window outside the reference time span
  makes the requirement an error.

Edge-density safeguard (my call): a crossing measurement is an error unless at
least `min_edge_points` (default 5, overridable per requirement, minimum 2)
trace points lie between the two thresholds, because linear interpolation over
too few points hides the real edge shape.

### Result JSON (schema 1.0)

Top level: `schema_version`, `status` (`pass`/`fail`/`error`), `spec` (path,
SHA-256), `run` (path, manifest SHA-256, trace SHA-256, source and deck hashes
from the manifest), `tool` (AMSForge version, Python version), `requirements`.
Each requirement: `id`, `kind`, `status`, `measured`, `unit`, `limit`
(`min`/`max`/band), `margin` (signed, positive means headroom; for bands the
smallest per-point margin), `details` (crossing times, point counts, worst
point) and `diagnostics` (stable codes with a message and the offending
requirement id). Diagnostic codes use a `CHK-` prefix and are documented as a
list; the loop-contract design (part 2) governs their long-term stability.
Output is canonical JSON (sorted keys, fixed number formatting) so identical
verdicts are byte-identical.

### Run validation

`check` requires the run's `manifest.json` to describe a successful
pure-analog `simulate` run, and verifies the recorded trace hash if the
manifest provides one (the builder confirms what the manifest currently
records; if it lacks a trace hash, `check` records the computed hash and notes
that binding is unavailable rather than failing). Mixed-signal run directories
are rejected with a clear unsupported-input diagnostic.

## Tests (construct-level, independent expected behavior)

- Rise/fall time against analytic waveforms (RC step: 10-90% rise time
  `2.197*R*C`; ideal ramp), with the interpolation error bound stated.
- Gain: sine and step cases with known amplitude ratios, dB and V/V, zero-input
  error.
- Band: pass, fail by one point, boundary equality, `rel` term, reference span
  too short, unsorted or duplicate reference times, bad CSV.
- Error-not-pass cases: no crossing, too few edge points, ambiguous signal,
  window outside the trace.
- Determinism: repeated runs and a golden canonical result.
- CLI: exit codes 0/1/2, `--output` publishing rules, `--expect-spec-sha256`
  mismatch, strict spec parsing, symlink and hash-mismatch refusals.
- End to end on the existing `gain.vams` fixture and a new RC rise-time fixture,
  both through the real `amsforge simulate` then `amsforge check`.

## Documentation

New `docs/SPEC_CHECK.md` (usage, schemas, definitions, limits), an ADR in
`docs/DECISIONS.md`, README command entry, and the v1.0 status line in
`docs/ROADMAP.md`. The agent skill and its packaging are part 3, not here.

## Risks and open items for the builder

- `wrdata` precision and step density bound accuracy; document how a deck
  author controls them (`set numdgt`, `tran` max step) and report point counts.
- Whether `manifest.json` hashes `trace.dat` today (see Run validation).
- Float64 determinism across the pinned build environments should be confirmed
  by running the golden test in the Docker and Podman profiles.

## Left to the builder

Module layout inside `spec_check/`, CSV parsing details beyond the rules above,
canonical number formatting, and the diagnostic code list, within the
constraints here.
