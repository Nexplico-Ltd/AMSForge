# Independent CDR Baseline

This is the intended M4 behavioral CDR source and independent reference
scenario. The source hierarchy is frozen here before its product execution.
The source compiles through project schema 1.11 and has passed repeated 4096 UI
physical execution through the qualified ADR-020 integral lowering. Execution
and independent-reference correlation remain distinct acceptance claims.

The initial case uses a 1 Gb/s, 4096-bit, jitter-free PRBS7. The all-zero seed
is invalid. The right-shifting register outputs bit 0, then shifts right and
inserts old bit 0 XOR old bit 1 at bit 6, corresponding to x^7+x^6+1. Seed 1
has a period of 127 bits. Bit `n` occupies `[n UI, (n+1) UI)`. Data transitions
at a clock boundary are processed before recovered-clock samples. NRZ maps
0 to 0 V and 1 to 1.8 V; the unity channel and 0.9 V slicer preserve bits.

The intended loop starts at 0.995 GHz and 0.6 cycles (clock low), with a 1 GHz target.
Positive UP pump current raises Vctrl, and positive Vctrl raises oscillator
frequency. The single-pole filter satisfies `C dVctrl/dt = Icp - Vctrl/R`.
The phase satisfies `dphi/dt = f_initial + Kvco * Vctrl`. All quantities,
initial conditions, and source filenames are versioned in `scenario.json` and
`project.json`. These initial numeric choices must pass an independent lock
and convergence gate before being promoted as golden reference inputs.

The Alexander detector samples a center bit on each recovered-clock rising
edge and a boundary bit on each falling edge. Its decision at the next rising
edge uses `(previous_center, boundary, current_center)`: `001` and `110`
produce DN; `011` and `100` produce UP; `000`, `010`, `101`, and `111`
produce neither. UP accelerates the oscillator and DN slows it. The first
rising edge only initializes the center sample. The output pulse begins at the
decision edge and ends exactly 100 ps later. A second decision before that
reset is an error. The initial clock level is zero, and a data change at the
same time as a clock edge is applied before sampling.

`bridge_intent.json` freezes the five intended A2D/D2A links and their
voltage mappings. It is a semantic design input, not an executable bridge
configuration. The data D2A and slicer A2D share one observed node; the
qualified adapter admits the explicit `bridges.json` ideal-source and generated
model-output observation proofs used by this frozen circuit. No implicit
conversion is assumed.

The independent reference integrates the RC voltage and unwrapped oscillator
phase with RK4. Each step ends at a known discrete event or observation time;
an analog phase crossing stops the advance before the detector and pump update.
The VCO clock is high for phase modulo one below 0.5. Rising edges occur at
integer phase and falling edges at half-integer phase. A crossing is bracketed
and bisected to 1 fs; the timestamp is rounded upward to the first accepted
bracket endpoint. Integrated phase remainder at that endpoint is preserved;
only roundoff just below the target is snapped upward. A step that could
contain multiple crossings is rejected.
Vctrl and unwrapped phase are observed every 1 ns, including both endpoints.

`measure.py` accepts exact rational-time NDJSON stimulus, event, and waveform
records. It requires one stimulus bit and one voltage/phase sample per UI grid
point (including the final waveform endpoint), monotone finite values, binary
event levels, matching input events, and one recovered-data decision per
recovered rising edge. Any missing or malformed record fails explicitly.
Frequency comes from rising recovered-clock edges in half-open 128-UI windows.
For each data transition, phase error is the nearest falling recovered-clock
edge minus the transition time; positive error means the clock boundary is
late. A window is locked only when its frequency and peak absolute phase
error meet `policy.json` limits. Acquisition is the first window of the final
continuous locked suffix, with 128-UI resolution. Recovered bits are matched
to stimulus bits by the configured integer pipeline delay after acquisition.
UP/DN pulse counts and high times are measured within the same windows.
Vctrl comparison uses the fixed 1 ns observation grid. The comparison limits
are frozen after independent convergence, and they are separate from solver
controls and zero event-time tolerance.

Generate an independent candidate in a new directory before any product CDR
run:

```sh
PYTHONPATH=src:. python3 -m benchmarks.cdr.reference.generate --output /tmp/cdr-candidate
```

The generator runs nominal and two finer RK4 steps, stores strict traces and
measurements, compares all six metric families, and writes canonical stimulus,
golden, convergence, and provenance files. A failed lock or convergence gate
returns a nonzero command exit and leaves the candidate directory for
inspection. The generator never overwrites an existing output directory or
tracked golden data. The committed scenario was selected solely from
independent reference runs before any AMSForge CDR DUT trace. A prior
near-boundary scenario locked at 10/5 ps but diverged at 2.5 ps; it was
rejected. The frozen 0.6-cycle initial phase and loop parameters lock at all
three steps with equal clock edge counts and zero post-acquisition bit errors.
`reference/convergence.json` and `reference/provenance.json` record exact
refinement differences and the conservative uncertainty envelope.
`verify_frozen()` checks source, policy, stimulus, golden, and convergence
hashes before accepting the baseline.

## Source execution checkpoint

The six frozen source files compile through project schema 1.11. The explicit
`bridges.json` and `testbench.cir` prepare source-to-physical execution with
strict observation publication. The standalone raw native VCO fails its timing
gate in the pinned OpenVAF/ngspice environment. The qualified ADR-020 zero-origin
integral and algebraic modulo backend instead passes full physical source
execution; see `docs/acceptance/cdr-source-execution.md`. The native defect
remains separately characterized. Source inputs and numerical policy are unchanged. ADR-025 separately
authorizes the independently tested reference phase repair recorded below.

## Saved-run correlation

New CDR runs retain source/configuration snapshots under `inputs/`. Verify a
completed run with `amsforge verify RUN_DIR --reference benchmarks/cdr
--output-dir VERIFY_DIR`, then render `amsforge report VERIFY_DIR --format
markdown --output REPORT.md`. See the main README for exit codes, atomic
publication, supported profile, and verifier identity requirements. Legacy runs
without snapshots are rejected rather than supplemented from the current
checkout. The independent measurement code stays frozen. Reference algorithm repairs
require independently demonstrated defects, explicit authorization and preserved
old evidence.

The first measured physical correlation fails frequency, Vctrl, and activity;
acquisition, phase, and recovered data pass. See
`docs/acceptance/cdr-correlation.md` for values, immutable evidence identities,
and the next native discontinuity/precision investigation.


## Approved phase-consistency repair

On 2026-10-03 the user approved fixing reference phase loss at accepted clock
brackets. An analytic feedback-free 995 MHz test demonstrates cumulative delay
from target clamping. The correction preserves continuous phase and is verified
independently of DUT observations. The original complete bundle is archived at
`reference/history/phase-clamping-v1.tar.gz`. Source, stimulus, bridge, solver
and policy controls are unchanged.

Regenerate this approved repair before new qualification using:

```sh
PYTHONPATH=src:. python3 -m benchmarks.cdr.reference.generate \
  --generation-context approved_reference_repair --output /tmp/cdr-repaired-candidate
```

Provenance explicitly records generation after original DUT diagnosis and before
new qualification; it does not claim original pre-DUT chronology. Use the recorded
Python version for canonical regeneration. The unchanged three-step independent
convergence and six-family DUT comparison gates remain required. See ADR-025 and
`docs/acceptance/cdr-clock-crossing.md` for the authorization and measured status.
