# M8.2 Step 0 — Boundary Measurement Gate Design

Date: 2026-12-19. Status: draft for owner approval.

## Intent

The owner wants native ngspice execution (a custom XSPICE code model, or a
deterministic composition of built-in models) only if it cuts the cost of the
boundary between ngspice and the AMSForge event runtime. No measurement
currently isolates that cost. `docs/PERFORMANCE.md` states that the `sync.*`
counters are logical counts and do not imply OS context switches, and
`docs/acceptance/m71-performance-baseline.md` states that native-call timings
include callbacks and other native work. M5.1 skipped all native-versus-external
timing after its semantic no-go.

This design is **step 0 of M8.2**: measure first, then decide. It designs no
code model. Its output is a measured attribution of wall time and a go/no-go
decision recorded against a threshold fixed before any result is seen.

## Goals

- Attribute simulation-loop wall time of the standalone Rust/ngspice worker
  into: solver time, halt/resume time, callback time and event-runtime time.
- Measure the fixed cost per event by sweeping event density on the existing
  M7.1 workloads.
- Apply the pre-declared gate (below) and record the outcome as an ADR and a
  roadmap status update.

## Non-goals and anti-goals

- No code model, no new mapping, no change to production semantics, event
  ordering, tolerances, golden or reference data.
- No claim of any speedup. The measurement bounds what a native path could
  save; it is not a speedup result.
- Anti-goal: timers that change what they measure. Instrumentation must be
  off by default, diagnostic-only, and proven low-overhead (see Validation).
- Anti-goal: moving the threshold after seeing data.

## Constraints

- Rust is the execution default (ADR-036). Instrumentation lives in
  `native/cosim-worker`; Python/hybrid backends are frozen and untouched.
- The worker drives ngspice in-process through its shared library
  (`ngSpice_Command` with `bg_halt` and resume; `SendData`/`SyncData`
  callbacks). The measured "boundary" is therefore halt/resume cycles and
  callbacks, not OS context switches.
- Heavy runs are sequential; native builds use two jobs (existing project
  policy). Toolchain identity must be recorded (ADR-038 patched OpenVAF and the
  nix or container environment in use).
- Documentation, comments and commit messages are in English (AGENTS.md).

## Approaches considered

- **A. Black-box differential** (full pipeline vs stubbed event runtime vs plain
  ngspice netlist). Cheap, but cannot separate halt/resume from callbacks and
  the stub changes circuit behavior. Kept only as an optional cross-check.
- **B. In-worker attribution plus event-density sweep.** Monotonic timers around
  each ngspice call and callback, plus the slope of wall time against event
  count. Answers the question directly and reuses the M7.1 harness.
  **Chosen by the owner.**
- **C. Ceiling prototype** (hand-built native model on a trivial fixture).
  Strongest ceiling evidence but builds model code before the gate says it is
  needed. Deferred until the gate passes.

## Design

### Instrumentation (diagnostic-only)

A worker diagnostic mode, disabled by default, records with `std::time::Instant`
(monotonic) the cumulative time and call count of each category:

| Category | Scope |
| --- | --- |
| `solver` | self-time inside the `resume` command, excluding callbacks; includes ngspice's fixed per-resume cost, which only the density sweep separates |
| `halt_resume` | the per-advance breakpoint, discontinuity-notification and command-history round trips around `resume` |
| `callback` | ngspice-invoked callbacks (`SendData`, `SyncData`, source value callbacks) |
| `event_runtime` | coordinator time outside `advance`, including output writing |
| `other` | `advance` self-time not attributed above (must be reported, not hidden); its span count is the number of `advance` calls |

The worker runs ngspice synchronously inside `ngSpice_Command("resume")`, with
callbacks firing inside that call; there is no `bg_halt` in the advance loop
(corrected 2026-12-19 during implementation).

Categories must not overlap; nested spans are attributed to the innermost
category. Counts and totals are emitted in the existing diagnostic output
alongside current counters. No change to ordinary output bytes.

### Workloads

Reuse the M7.1 fixed matrix and its harness: the RC feedback workload and the
edge-triggered event workloads at several event densities (existing scenarios
such as `event-delay-1`, `event-delay-100` and the horizon variants). The fixed
cost per event is the slope of simulation-loop wall time against event count
across densities, with the intercept reported separately. The exact scenario
subset is a builder call, recorded in the acceptance record, and must include
the RC feedback workload because the gate is evaluated on it.

### Gate (frozen before measurement)

Let `boundary = halt_resume + callback` and the denominator be the
simulation-loop wall time (excluding compilation, preparation and process
startup; end-to-end share is reported alongside, not gated).

- **Proceed** to a separate M8.2 code-model design only if `boundary` is at
  least **30%** of simulation-loop wall time on the RC feedback workload,
  as the median of the repeated trials.
- **Otherwise** record a measured no-go: native lowering cannot save more than
  `boundary` of loop time, and any speedup must come from elsewhere.
- `event_runtime` time is reported but not counted toward the 30%: a native
  model replaces only part of it, and which part is design work, not
  measurement.

### Validation of the measurement

- **Overhead check:** run each workload with diagnostics off and on; the
  wall-time difference must be within the observed run-to-run spread, else the
  attribution is rejected and the timers are redesigned.
- **Coverage check:** `other` must be small enough to leave the gate verdict
  unchanged under worst-case attribution of `other` to `boundary`; report both
  bounds.
- **Repeats and identity:** at least five repeated trials per cell, raw samples
  and quartiles retained, as in M7.1; ngspice, OpenVAF, library hash and image
  or nix identity recorded.
- No tolerance, golden file or reference data is modified.

### Outputs

- Diagnostic instrumentation with tests (timers off by default; category
  accounting sums to loop time within a stated bound; ordinary output
  byte-identical with diagnostics off).
- Acceptance record `docs/acceptance/m82-boundary-measurement.md` with raw
  data location, tables, both bounds and the verdict.
- ADR in `docs/DECISIONS.md` recording the outcome, and the roadmap v0.8 status
  updated. If proceeding, the next step is a separate design for the code model
  that addresses the M5.1 blockers (ADC threshold/hysteresis, UNKNOWN, DFF
  assignment identity, same-time and NBA ordering).

## Decided by the owner

- Speed is the goal (cut the boundary overhead); measure before designing.
- Approach B.
- Gate threshold of 30% of loop time on the RC feedback workload.

## Builder calls (marked as my assumptions)

- Denominator is simulation-loop time, not end-to-end; end-to-end is reported.
- `event_runtime` is excluded from the gated share.
- The overhead and coverage checks above are required to accept the data.
- Five trials minimum per cell and the M7.1 harness are reused.

## Left to the builder

- Exact timer placement and the diagnostic-output schema, within the category
  and non-overlap rules.
- Which M7.1 density scenarios beyond the RC feedback workload to include.
- Whether the cross-check A is worth running if B's attribution is unambiguous.
