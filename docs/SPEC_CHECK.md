# Spec Check

`amsforge check` judges a saved pure-analog transient run against a spec check
file that a human wrote and approved. It is the deterministic harness for a
spec-to-Verilog-AMS workflow: whatever produced the model, the verdict comes from
tested code, never from a script supplied by the agent. See the
[design](superpowers/specs/2026-12-20-spec-check-design.md) and ADR-043.

```sh
amsforge simulate model.vams --testbench deck.cir --output-dir run
amsforge check --run run --spec check.json [--expect-spec-sha256 HEX] [--output result.json]
```

No option can change a limit, tolerance or window. `--expect-spec-sha256` pins the
exact spec bytes a human approved. `--output` publishes atomically to a new file
(existing destination or missing parent is refused); otherwise the result goes to
stdout. Output is canonical JSON, so identical inputs give identical bytes.

## Scope and limits

- Input is the output directory of a pure-analog `amsforge simulate SOURCE --testbench DECK`
  run (`manifest.json`, `testbench.cir`, `trace.dat`). Mixed-signal run directories are
  rejected with `CHK-RUN-UNSUPPORTED`; M6.2 recordings are a later input path.
- The deck must run a transient analysis and write the trace with `set wr_singlescale` and
  `set wr_vecnames` before `wrdata trace.dat ...`. Other traces (for example `op`) are
  rejected with `CHK-TRACE-INVALID`.
- Transient only. There is no AC analysis, and no time-shift tolerance for waveform
  comparison: the band is in value only.
- Accuracy is bounded by the digits `wrdata` prints and by the `tran` step density. Results
  report the number of trace points used. Linear interpolation over a coarse edge hides its
  shape, so edge measurements need at least `min_edge_points` (default 5) trace points
  between their thresholds.
- The manifest does not hash trace.dat, so the result records
  `"trace_binding": "unavailable: manifest does not hash trace.dat"` together with the
  computed `trace_sha256`. A manifest that carries `trace_sha256` is verified against it.

## Spec check file (schema 1.0, JSON)

Strict: unknown fields, duplicate keys, duplicate requirement ids and non-finite numbers
are rejected. Times are nonnegative decimal strings in seconds. `window` (`from`, `to`,
inclusive) is required. Signal names match `trace.dat` header names exactly.

| kind | fields | notes |
| --- | --- | --- |
| `rise_time`, `fall_time` | `signal`, `window`, `levels`, `thresholds`, `min`, `max`, `min_edge_points` | `levels` is `"auto"` (window min and max) or `{"low","high"}`; `thresholds` default `{"low":0.1,"high":0.9}`; at least one of `min`/`max` |
| `gain` | `output`, `input`, `window`, `unit`, `basis`, `min`, `max` | `unit` `"V/V"` (default) or `"dB"`; `basis` `"peak_to_peak"` (default) or `"mean"` |
| `final_value` | `signal`, `window`, `min`, `max` | time-weighted mean over the window |
| `min_value`, `max_value` | `signal`, `window`, `min`, `max` | extremes of the sampled points |
| `waveform_band` | `signal`, `window`, `reference {path, sha256}`, `band {abs, rel}` | `reference.path` is relative to the spec file; no symlinks |

Reference CSV: two columns (time in seconds, value), one optional non-numeric header
line, strictly increasing times, at least two rows.

## Definitions

- **Crossing** of a level going up is the first trace segment with `v[i] < level <= v[i+1]`
  (going down: `v[i] > level >= v[i+1]`); its time is linearly interpolated, and the segment
  start when two trace points share a time.
- **rise_time**: first low-threshold crossing, then the first high-threshold crossing at or
  after it; thresholds map to levels as `low + fraction * (high - low)`. **fall_time** crosses
  the high threshold first and the low threshold second, going down. A signal already past the
  first threshold at the window start has no edge (`CHK-NO-CROSSING`).
- **gain**: output divided by input over the window, by peak-to-peak or by time-weighted mean.
  Decibels are `20*log10(ratio)`.
- **waveform_band**: at every trace point in the window the reference is linearly interpolated
  and `|value - reference| <= abs + rel * |reference|` must hold. One violation fails the
  requirement. A trace point outside the reference time span is an error (`CHK-REF-SPAN`).

Insufficient data is an error, never a pass.

## Result (schema 1.0)

Top level: `schema_version`, `status` (`pass`, `fail`, `error`), `spec` (path, SHA-256),
`run` (path, manifest, trace, source and deck hashes, `trace_binding`), `tool`
(AMSForge and Python versions) and `requirements`. Each requirement has `id`, `kind`,
`status`, `measured`, `unit`, `limit`, `margin` (positive means headroom; for bands the
smallest per-point margin), `details` and `diagnostics`. `measured` is `null` for bands and
for errors; `unit` is `s` for edge times, the gain unit for gains and `trace units` otherwise.

## Exit codes

Exit 0: every requirement passed. Exit 1: at least one failed and none errored. Exit 2:
everything else, including invalid input, an unsupported run, an errored requirement and
operational failures. This follows `amsforge verify`. Input and operational problems are
told apart by diagnostic code. When the inputs are unusable no result is written and the
diagnostic goes to stderr as `amsforge check: CODE: message`; a requirement-level error still
produces a result.

## Diagnostic codes

| Code | Meaning |
| --- | --- |
| `CHK-SPEC-INVALID` | spec file violates schema 1.0 |
| `CHK-SPEC-HASH` | spec SHA-256 differs from `--expect-spec-sha256`, or the option is malformed |
| `CHK-RUN-INVALID` | manifest, deck hash or trace binding is missing or inconsistent |
| `CHK-RUN-UNSUPPORTED` | the run is not a pure-analog `simulate` run |
| `CHK-TRACE-INVALID` | `trace.dat` is not a complete transient wrdata trace |
| `CHK-SIGNAL-UNKNOWN` | signal not in the trace (message lists the available names) |
| `CHK-SIGNAL-AMBIGUOUS` | signal name appears more than once in the trace header |
| `CHK-WINDOW-EMPTY` | no usable trace points inside the window |
| `CHK-NO-CROSSING` | the requested edge is not completed inside the window |
| `CHK-EDGE-POINTS` | too few trace points inside the edge |
| `CHK-LEVELS` | `"auto"` levels on a flat signal |
| `CHK-GAIN-DOMAIN` | zero input swing or mean, or no decibel value for the ratio |
| `CHK-REF-INVALID` | reference CSV is malformed or was not loaded |
| `CHK-REF-HASH` | reference file differs from its declared SHA-256 |
| `CHK-REF-SPAN` | trace time outside the reference time span |
| `CHK-OUTPUT` | `--output` destination exists or its parent is missing |
| `CHK-IO` | unreadable, unsafe (symlink, absolute, `..`) or oversized input file |

The stability policy for these codes, and the `--format envelope` form of `check`, are
described in [Loop Contract](LOOP_CONTRACT.md).
