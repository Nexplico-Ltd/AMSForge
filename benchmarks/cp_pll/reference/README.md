# Independent Noise-Free CP-PLL References

block_checks.py contains independent analytic equations, not compiler semantics.
The paired original CP and LPF contributions satisfy
`pump + v/rout - (v-w)/R1 - C2*dv/dt = 0` and
`(v-w)/R1 - C1*dw/dt = 0`.
Thus UP positive current increases control voltage. The paired sign convention
also makes the original positive rout term act as negative leakage conductance
in the equivalent passive reference. It is preserved explicitly; this is not
a claim that the upstream LPF is passive. A sign change requires a separately
recorded adaptation, never a compiler correction.

closed_loop_policy.json freezes block solver/comparison budgets before physical
adapted models are implemented. Loop golden data and lock/correlation thresholds
remain a separate ordered reference-validation task before loop composition.
The Decimal VCO helper clamps control to 0..1.8 V, derives frequency in Hz,
and independently ceilings half-periods to 1 fs ticks at precision 80.
No helper here imports AMSForge compiler or runtime code.

The independent loop reference is `loop.py`: classical RK4 integrates the signed
nodal equations, while a separate event queue implements PFD reset, divider delay,
and sampled VCO timing. The continuous comparison adds phase integration and
half-cycle bisection on a 0.25 fs grid. All events and 1 ns voltage observations
are exact integration boundaries; current discontinuities restart integration.

Generate evidence before observing the product loop:

```sh
PYTHONPATH=src:. python3 -m benchmarks.cp_pll.reference.generate --output /tmp/cp-pll-reference
```

The output directory must be new. The generator writes private evidence, and
produces golden candidates only when all 40 us references lock and converge.
It never changes the repository policy or existing golden data. Frozen sources,
settings, hashes, measured refinement errors, and uncertainty envelopes are in
`provenance.json`; the complete refinement report is `convergence.json`.

All sampled and continuous 20/10/5 ps runs lock from the 16 us window onward.
The maximum observed refinement control difference is approximately 2.01e-13 V;
divided-edge, frequency, activity and acquisition differences are zero on these
refinements. Conservative uncertainty envelopes are 10 uV, 2 ps, 2 ppm, 0.1 ns
activity per window, and 20 ns acquisition. Every frozen correlation budget is
at least ten times its envelope. These are numerical uncertainty estimates,
not a formal interval proof. Acquisition denotes the earliest persistent 1 us
window; its reporting resolution must not be mistaken for a precise analog
lock crossing time.

The sampled-versus-continuous discrepancy is separate: maximum control change
3.988511872923151 mV, corresponding divided-edge change 12.26725 ps, mean-frequency
change 7.724164543088136 ppm, and UP/DN activity change 0.6052895 ns per window.
The continuous trace has one extra final divided falling edge inside the horizon;
the discrepancy report counts that unmatched terminal edge explicitly. Strict
within-model refinement still requires equal edge counts. This adapted checkpoint
compares the product to the sampled reference and makes no claim of equivalence
to the upstream continuous/noisy VCO.
