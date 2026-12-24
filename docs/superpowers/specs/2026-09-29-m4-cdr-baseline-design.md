# M4 CDR Independent Baseline Design

## Purpose and boundary

M4 needs a behavioral Alexander/bang-bang CDR whose measurements can be
compared with a reference that is independent of AMSForge execution. This
checkpoint freezes the intended CDR source project, stimulus, reference equations and events,
measurement definitions, golden data, numerical policy, and provenance before
running an AMSForge CDR DUT. It is the first part of M4, not v0.4 acceptance.
Subsequent work enables any missing supported constructs, executes the frozen
source project, implements public `verify`/`report`, and runs the pinned physical
acceptance. The adapted, noise-free CP-PLL is a precedent for reference
discipline, not a CDR golden dataset.

The initial acceptance scenario is one deterministic, jitter-free 1 Gb/s NRZ
PRBS stream with a documented nonzero initial VCO frequency offset and phase
offset. The architecture follows `docs/CDR_BENCHMARK.md`: event PRBS, D2A NRZ,
analog input/slicer, event Alexander PD, analog charge pump and RC filter,
analog VCO, and A2D recovered-clock extraction. The optional analog channel
is a unity path for this first scenario. No claim of jitter tolerance or BER
over long stochastic runs follows from this baseline.

## Selected approach

An independent Python hybrid reference is the measurement authority. A small
event model generates PRBS symbols and implements the Alexander PD's sampling
and UP/DN rules. A separate continuous model integrates the charge-pump/RC
state and VCO phase. Root finding determines threshold crossings and recovered
clock events; their order is resolved by an explicit same-time policy. The
reference imports no `amsforge` compiler, IR, runtime, bridge, backend, or DUT
trace code. Shared physical constants are recorded as benchmark inputs, not
imported from the product implementation.

A fixed-grid whole-system model was rejected because grid quantization would
dominate phase and crossing measurements. A purely event-timed ideal loop was
rejected because it would not produce an independently integrated Vctrl
trajectory or analog VCO phase. An external AMS golden run remains possible
for later cross-checking but is not required for this checkpoint.

## Components and interfaces

`benchmarks/cdr/` owns the baseline. The implementation plan will define
focused modules with these interfaces:

- A stimulus generator accepts a versioned seed, polynomial, bit period,
  initial bit phase, voltage levels, and horizon. It emits ordered exact-time
  bit transitions and the expected bit sequence. The polynomial bit order,
  seed validity, sequence wrap, and boundary convention are explicit. A
  7-bit maximal-length PRBS is the initial case.
- A reference loop accepts immutable stimulus and physical settings. It emits
  ordered clock, data, slicer, and UP/DN events, plus time-stamped Vctrl and
  VCO phase observations. It owns its own PD state and analog integration.
  The PD's early/center/late samples, tie handling, charge-pump current
  polarity, VCO phase wrap, threshold polarity, initial states, and event
  priority are specified in the versioned model definition before goldens are
  generated.
- A strict measurement function consumes the reference outputs and policy.
  It validates complete time coverage, monotone finite samples, legal binary
  transitions, expected PRBS alignment, and required observation density. It
  produces named values with units and window boundaries. It has no access to
  DUT internals.
- A generator writes a new candidate output directory. It never overwrites
  committed golden data or policy. Promotion of a candidate into the
  repository is an explicit review action.

The scenario configuration fixes every numeric constant, initial state,
integration setting, observation grid, and clock/data sampling rule. These
values are selected and validated against the independent reference before
the DUT CDR run. The reference scenario must acquire lock without relaxing
the declared lock definition. If it does not, the scenario is revised and
revalidated as a baseline-design change; no product trace is used to tune it.

## Measurements and numerical policy

The versioned policy defines one finite horizon, UI, nonoverlapping
measurement windows, a fixed steady-state tail, acquisition persistence, and
explicit comparison budgets. Acquisition is the start of the earliest window
after which all required lock windows remain locked. The report gives this
window resolution and never presents it as an exact analog crossing time.

The required measurements are:

1. Acquisition time and per-window lock state, using frozen frequency and
   phase conditions.
2. Mean recovered-clock frequency and error relative to 1 GHz in ppm over
   the steady-state windows.
3. Phase-error distribution in seconds and UI, including a specified peak or
   percentile and signed bias. The reference edge pairing rule and treatment
   of missing or extra edges are fixed in the policy.
4. Vctrl samples on a fixed physical-time grid, with trajectory comparison
   using separate absolute and relative voltage budgets.
5. UP/DN rising counts, pulse counts, and accumulated high time in each
   measurement window.
6. Recovered-data decisions after acquisition, compared with the committed
   PRBS after a fixed documented pipeline delay. Bit errors, total compared
   bits, and correctness fraction are all reported; the initial clean
   scenario requires zero errors.

The reference generator runs at a nominal analog step and at least two finer
steps. It records the largest observed changes in each required measurement,
including event crossings and Vctrl samples, as an uncertainty envelope. A
separate engineering bound limits each allowed product-to-reference error;
the committed comparison budget must exceed the documented uncertainty by a
stated margin and remain within that engineering bound. Solver controls,
same-time event tolerance, and waveform comparison budgets are distinct
fields. Exact numeric budgets and their rationale are committed before any
product CDR result is inspected. Changing the policy later requires a new
version and a written justification, never a golden rewrite to make a failing
run pass.

## Artifacts and provenance

The committed baseline contains the intended CDR source project, scenario configuration, deterministic
stimulus, independent reference source, strict measurement code, policy,
golden event and waveform data, measured golden summary, convergence evidence,
generation instructions, and provenance. Provenance records schema versions,
model/stimulus revisions, generation command, Python/tool identity, settings,
hashes of all frozen source and data inputs, and the relationship between
uncertainty and comparison budgets. Canonical, finite, unit-labeled data
formats are used so later `verify` and `report` can read the same frozen inputs.
Candidate generation is allowed in a new directory; committed reference files
are not modified by a test run.

## Failure behavior and validation

Candidate generation fails on an invalid PRBS seed/polynomial, nonfinite or
backward time, ambiguous same-time ordering, invalid crossing bracket,
incomplete horizon, missing observation, reference nonconvergence, failure to
lock, or insufficient post-acquisition bits. Measurement rejects missing,
duplicate, malformed, or out-of-range records and PRBS phase mismatch rather
than imputing data.

Focused checks cover PRBS period and bit order, Alexander PD truth and timing
cases, charge-pump polarity, analytic RC subcases, VCO phase/crossing cases,
simultaneous event ordering, corrupt trace rejection, measurement window
boundaries, bit latency, and budget enforcement. Refinement checks compare the
nominal and finer independent runs. Hash checks pin the committed policy,
reference source, stimulus, golden data, and convergence evidence. A clean
regeneration must reproduce canonical golden bytes in the recorded Python
environment. The broader repository regression remains part of the eventual
implementation workflow.

## Dependencies and remaining M4 work

The analog VCO and A2D recovered-clock boundary are part of the intended DUT,
even though the existing CP-PLL checkpoint used a sampled-real bridge and an
event VCO. The implementation plan must inspect the supported subset and
introduce only the constructs and bridge behavior needed for this CDR. Source
locations, deterministic IR, explicit rejection, construct tests, and
cross-domain synchronization tests remain mandatory. This baseline does not
silently replace the analog VCO with the sampled event VCO or assert that
OpenVAF already supports the needed oscillator expression.

After this baseline is committed, the next M4 cycles are source-project
compilation and physical CDR execution, public `verify`/`report`, and clean Docker/Podman
acceptance against the frozen reference and every PRD Section 8 criterion.
