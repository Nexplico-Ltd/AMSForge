# Constant frequency conditioning after full-horizon diagnosis

The original crossing design correctly refines native trip brackets but full
execution found two additional numerical causes. The frozen independent
reference resets phase to the crossing target, discarding the remainder and
accumulating a systematic clock delay. A separately generated corrected
reference preserves phase and passes all three independent reference steps.
The user explicitly approved tracked reference correction and independent
regeneration on 2026-10-03, preserving old evidence and all source/policy controls.

Native unwrapped integral state also accumulates approximately 5.5 fs of phase
error before 2646 ns with fine crossing steps. Conditioning the unchanged
source integral through the exact identity integral(c + g(t)) = c*t +
integral(g(t)) reduces the state magnitude: integrate only feedback and add
time-invariant constant drift through generated $abstime. A full diagnostic
source overlay then passes all six metric families against the independently
corrected candidate, with maximum Vctrl discrepancy 2.641e-10 V.

Implement this algebraic backend rewrite for additive integrands where exactly
one operand is provably time invariant (finite source literal or model parameter,
or arithmetic built entirely from those). Other integrands retain their current
native zero-origin route. Preserve one native integral, modulo, initialization,
source spans/IDs and instance origins. The frontend supported subset and source
IR remain unchanged. No integral approximation or model-specific correction.

Record strategy constant-frequency-split-integral-modulo-v2 when conditioning
is used, with the original constant operand IR identity in generated-integral
metadata. Verify saved v2 records against deterministic lowering of captured IR.
Legacy v1 saved runs remain supported. Native/package precision, source/bridge
controls, event ordering, maximum step, tolerances and budgets stay unchanged.

Task 3 now also owns integral.py/model.py/render.py and semantic, provenance and
saved-run tests. Require independent algebraic equivalence tests, immutable IR,
backend-only abstime rejection from frontend IR, compiled variable-frequency
and pause gates, then full nominal repeat/refinement on both launchers with a
user-approved corrected reference. CP-PLL and wider regressions remain required.
