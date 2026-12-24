# Analog CDR Reference Benchmark

## 1. Purpose

The analog CDR is the first end-to-end acceptance benchmark for
AMSForge. It is intentionally behavioral rather than transistor-level.

## 2. Reference Architecture

``` text
PRBS / NRZ Source
       |
       v
Optional Analog Channel
       |
       v
     Slicer ---------> Recovered Data
       |
       v
Alexander / Bang-Bang Phase Detector
       |
     UP / DN
       |
       v
   Charge Pump
       |
       v
    RC Loop Filter
       |
      Vctrl
       |
       v
       VCO
       |
       +-------------> Recovered Clock
                         |
                         +---- feedback to PD
```

## 3. Domain Mapping

  Block                  Initial Domain
  ---------------------- --------------------
  PRBS generator         Event
  NRZ output bridge      D2A
  Optional channel       Analog/ngspice
  Slicer                 A2D
  Alexander PD           Event
  Charge pump            Analog behavioral
  RC loop filter         Analog/SPICE
  VCO                    Analog behavioral
  VCO clock extraction   A2D/event boundary

## 4. Frozen Initial Scenario

The initial independent reference is a deterministic 1 Gb/s, 4096-bit PRBS7
NRZ case with no jitter and a unity analog channel. Its 1 UI = 1 ns. The
intended CDR source, complete model settings, stimulus, policy, golden data,
and provenance are committed under `benchmarks/cdr/`. The VCO starts at
995 MHz and 0.6 cycles. Pump, filter, VCO gain, edge ordering, and bit
sampling values are in `benchmarks/cdr/scenario.json` and its README.
`benchmarks/cdr/bridge_intent.json` freezes five intended A2D/D2A links.
The separate `bridges.json` is executable configuration: explicit ideal-source
and generated-model-output observation proofs qualify the data and clock nodes.

Test dimensions should eventually include: - initial frequency offset, -
phase offset, - deterministic/random input jitter, - charge-pump
current, - loop-filter values, - VCO gain, - transition times.

## 5. Required Observables

-   input data
-   recovered data
-   recovered clock
-   UP/DN event trace
-   Vctrl
-   VCO phase/frequency where available

## 6. Correlation Metrics

MVP metrics: - acquisition/lock time using a documented lock
criterion, - steady-state frequency error, - phase-error statistics, -
Vctrl trajectory error, - UP/DN activity statistics, - recovered-data
correctness after acquisition.

Later metrics: - recovered-clock jitter, - BER over longer runs, -
jitter tolerance/transfer behavior.

## 7. Golden Reference Policy

Golden data may originate from a commercial AMS simulator or another
independently validated model. Golden data must be versioned with: -
model revision, - stimulus revision, - simulator/tool version when
permitted, - analysis settings, - measurement scripts, - tolerance
rationale.

Golden data must never be regenerated solely because AMSForge fails a
test.

The first independent Python reference has no AMSForge compiler/runtime
imports. It integrates RC/VCO equations with nominal 10 ps and refined 5 ps
and 2.5 ps steps, detects analog phase crossings, and measures six CDR metric
families. Frozen source/data hashes, Python identity, measured uncertainty,
and numerical policy are in `benchmarks/cdr/reference/provenance.json` and
`benchmarks/cdr/policy.json`. A clean regeneration with the recorded generation context reproduces canonical
golden, stimulus, convergence, and provenance bytes. The nominal reference
acquires within the first 128 UI measurement window; the final 3968 compared
bits have zero errors. This is independent baseline evidence, not a DUT or
container acceptance result.

ADR-025 authorizes correction of independently demonstrated phase loss at
reference crossings. The accepted bracket endpoint preserves the integrated
phase remainder, avoiding cumulative delay from resetting phase to its target.
The original pre-DUT bundle is preserved under `reference/history/`; the repaired
bundle is generated after diagnosis and before new qualification, without DUT
traces. Provenance distinguishes this approved repair from original pre-DUT
selection. Source/stimulus/policy bytes and all comparison limits are unchanged.

## 8. Acceptance Role

The CDR benchmark is not merely a demo. It is the v0.4 system acceptance
test for parsing, AMS-IR, analog lowering, DES execution, bridge
behavior, synchronization, and correlation.

The frozen six-source CDR passes repeated complete 4096 UI execution with
project schema 1.11, explicit bridges, source origins, and the ADR-020 backend
integral lowering. Both runs publish identical event and 4097-point Vctrl
observations. The pinned raw native `idtmod` defect remains characterized
separately. See [the execution record](acceptance/cdr-source-execution.md).
At that source execution checkpoint, six-family correlation and clean
Docker/Podman system acceptance remained pending. The subsequent
[final MVP record](acceptance/v04-mvp.md) establishes all v0.4 exit criteria.

The implemented public verification workflow validates a saved run and its
original-byte input evidence before measuring six families against the frozen
reference. Its versioned JSON and standalone text/Markdown report retain
separate execution and verifier provenance. See the main README for commands,
exit codes, unchanged numerical limits, and legacy-run rejection. Public
command implementation and synthetic oracle tests are separate from a measured
physical correlation checkpoint. The first physical correlation fails frequency,
Vctrl, and activity; see [the measured record](acceptance/cdr-correlation.md).

### Explicit solver precision checkpoint

New non-reference execution profiles under `benchmarks/cdr/execution/` apply
and audit RELTOL/ABSTOL/VNTOL without changing the frozen bundle. Compiled short
RC tests pass for nominal and refined profiles. The first full nominal attempt
passes acquisition, frequency, phase, activity, and recovery, but Vctrl still
fails (maximum difference 45.319 mV against the 1 mV engineering cap).
The second nominal and refined full runs were not reached. See
[the failure and native-history diagnostic](acceptance/cdr-solver-precision.md).
These are historical failures. Subsequent [CDR qualification](acceptance/cdr-clock-crossing.md)
and [final MVP acceptance](acceptance/v04-mvp.md) pass the required repeat,
refinement, correlation and headless profile gates without widening limits.
