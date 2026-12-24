# Native `idtmod` Vctrl Divergence in the Frozen CDR Gate

Date: 2026-12-19 (environment: nix). Status: investigation; no code, ADR or
tolerance changed. ADR-020 and the v2 phase conditioning stay in force.

## Question

After ADR-038 made raw native `idt`/`idtmod` correct, can the ADR-020 backend
lowering be retired? Trial: render the CDR oscillator's `idtmod` natively and run
the frozen `benchmarks/cdr` gate (nominal profile, 4096 UI).

## Result

Native execution completes, and five of six correlation families pass
(acquisition, activity, frequency, phase, recovered_data). The `control` family
fails 748 of 4097 Vctrl checks, with a maximum error of 24.6 mV against the
1 mV engineering limit. The frozen reference and tolerances were not touched.

## Findings

1. **Single-event divergence, not gradual drift.** Native and lowered Vctrl agree
   to about 1e-9 V until sample 2646, then differ by 4 mV in one step.
2. **Cause of the jump: a coincident-edge race.** At 2646.000000 ns an `input_data`
   edge and a falling `recovered_clock` edge coincide. The clock edge is at
   +4.2 fs (lowered) versus -1.2 fs (native); the phase detector therefore emits
   `up` in one run and `dn` in the other. The lowered run matches the frozen
   reference decision.
3. **Underlying cause: a systematic clock-phase error in native.** Relative to
   the lowered run, native rising-clock edges lag by about -0.8 fs x (t/us)^2:
   -0.12 fs at 0.4 us, -2.08 fs at 1.6 us, -5.3 fs at 2.6 us. The race above is
   where it first crosses a decision threshold.
4. **Not solver tolerance.** Native at reltol 1e-6, 1e-8 and 1e-9 gives the same
   error. The maximum step is pinned at 1 ps by the frozen profile, so
   truncation-error control never binds. The lowered run is converged
   (reltol 1e-6 versus 1e-8 differ by 5.7e-12 V).
5. **Not the OpenVAF patch or native `idtmod` handling.** Lowering with the
   constant-frequency split disabled (strategy v1: one large `idt` state, explicit
   wrap) gives the same error as native: -0.12, -0.49, -2.08, -4.58, -5.31 fs
   versus native -0.12, -0.55, -2.08, -4.52, -5.19 fs, and the same 2.46e-2 V
   maximum Vctrl difference. The split is what removes the error.
6. **Open-loop probe.** The CDR VCO expression driven by a linear Vctrl ramp with
   1 ps steps shows native about 1e-7 cycles from the analytic phase and the split
   lowering about 1e-9 cycles. Native is about 100x worse but about 100x smaller
   than the closed-loop error, so the open loop does not reproduce the size.

## Conclusion

The divergence follows the large accumulated phase state (about 2600 cycles at
2.6 us) in ngspice, not native `idtmod` semantics. The v2 phase-conditioning
split (`constant-frequency-split-integral-modulo-v2`) is what keeps the frozen
gate passing, so the ADR-020 lowering cannot be retired by emitting native
`idtmod`.

## Not established

The precise mechanism behind the t^2 phase error. It is tolerance-independent,
which rules out local truncation error. Floating-point resolution of the large
state is plausible but unproven; closed-loop discontinuity restarts may amplify
it, since the open-loop probe is 100x smaller. Distinguishing these needs
instrumented ngspice state history.

## Options

1. Keep ADR-020 and v2 conditioning (current). Native `idt`/`idtmod` stays
   correct for models outside this gate.
2. Move the conditioning into OpenVAF, for example by making the `idtmod`
   implicit unknown carry only the part not removable analytically. This needs
   its own design and the full CDR gate as acceptance.
