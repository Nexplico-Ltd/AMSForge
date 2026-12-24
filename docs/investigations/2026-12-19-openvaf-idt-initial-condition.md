# OpenVAF 23.5.0 `idt`/`idtmod` Initial Condition and Modulus Wrap

Date: 2026-12-19. Status: adopted by ADR-038 as
`docker/toolchain/openvaf-idt-initial-condition.patch` (verified under nix; the
container image has not been rebuilt, see ADR-037).

## Symptom

`tests/backend/test_cdr_native_vco.py` fails with 500 transitions instead of 4. The
documented raw native limitation (`docs/acceptance/cdr-source-execution.md`,
ADR-020) is identical in the pinned Docker profile and in the nix toolchain: the
first transient point is 0.0000199 instead of 0.6000199, and `idtmod` diverges to
+/-1.0005322e12 near 1.008 ns. ngspice 43, 44.2 and 45 behave identically with the
same OSDI file, so ngspice and the downstream ngspice patches are not the cause.

## Root causes (OpenVAF `openvaf/hir_lower/src/expr.rs`, `lower_integral`)

`idt(x, ic)` is lowered to an implicit unknown `val` with a resistive and a
reactive residual. `EnableIntegration` is
`CALC_REACT_JACOBIAN && !ANALYSIS_IC` (`openvaf/osdi/src/eval.rs`).

1. **Lost initial condition.** ngspice evaluates the first transient point with
   `ANALYSIS_IC | ANALYSIS_STATIC` (`src/osdi/osdiload.c`, `is_init_tran`) and stores
   the reactive residual as the charge history (`state0`/`state1`). In the
   non-integrating branch OpenVAF returns `[val - ic, 0]`, so the stored charge is 0
   and the first real step integrates from 0 instead of from `ic`. Changing the
   reactive residual to `val` fixes plain `idt`: the trace starts at 0.6.
2. **Modulus wrap cannot converge.** For `idtmod` the equation is chosen by
   comparing the *current Newton iterate* of `val` with the modulus bounds
   (`too_large`: `val - min = 0`, otherwise integrate). At the converged reset value
   the integrate equation is selected again, but its charge history still holds the
   pre-wrap value, so the two equations alternate and the solution runs away to
   +/-1e12. The offset form also reads `args[2]` (the modulus) where `args[3]` is
   the offset.

## Evidence

Same deck, baseline ngspice, `tran 2p 2n`, `idtmod(995 MHz, 0.6, 1.0)` driving a
0.9 V +/- 0.9 V square output:

| OpenVAF | transitions | first edges (s) |
| --- | --- | --- |
| pinned 23.5.0 (both defects) | 500 | 2e-14, 5.0256e-10, 1.0080e-09, ... chatter |
| reactive residual = `val` only | 800 | 4.0398e-10, 4.0528e-10, ... chatter at each wrap |
| both changes (patch below) | 4 | 4.0256e-10, 9.0456e-10, 1.4086e-09, 1.9106e-09 |

Expected edges (phase / 995 MHz for phases 0.4, 0.9, 1.4, 1.9) agree within
1.52 ps; the test tolerance is 4 ps. With the patched compiler
`tests/backend/test_cdr_native_vco.py` passes (1 passed). The `call_equality`
optimizer tests and the rest of the suite were not rerun against it.

## Patch (adopted, ADR-038)

The unknown stays a continuous, unbounded integral; `idtmod` wraps only the value
returned to the model, `val - modulus*floor((val - offset)/modulus)`. Cost: the
integral grows without bound, the same finite-horizon caveat as the backend
workaround (ADR-020), and `ddx` of the wrapped value treats `floor` as constant.

```diff
--- a/openvaf/hir_lower/src/expr.rs	2026-12-19 14:39:58.189417947 +0800
+++ b2/openvaf/hir_lower/src/expr.rs	2026-12-19 14:41:58.602481923 +0800
@@ -715,39 +715,18 @@
                 )
             }
 
+            // The unknown is a continuous, unbounded integral (no branch switching on its
+            // iterate); `idtmod` wraps only the value returned to the model below. While the
+            // integral is disabled (DC or the initial transient point) the unknown is pinned
+            // to `ic`, and the charge state stays equal to the unknown so the first
+            // transient step integrates from `ic` rather than from zero.
             self.lower_multi_select(enable_integral, |mut ctx, branch| {
                 if branch {
-                    if kind.has_modulus() {
-                        let modulus = ctx.lower_expr(args[2]);
-                        let (min, max) = if kind.has_offset() {
-                            let offset = ctx.lower_expr(args[2]);
-                            (offset, ctx.ctx.ins().fadd(offset, modulus))
-                        } else {
-                            (F_ZERO, modulus)
-                        };
-                        let too_large = ctx.ctx.ins().fgt(val, max);
-                        ctx.lower_multi_select(too_large, |mut ctx, too_large| {
-                            if too_large {
-                                [ctx.ctx.ins().fsub(val, min), F_ZERO]
-                            } else {
-                                let too_small = ctx.ctx.ins().flt(val, min);
-                                ctx.lower_multi_select(too_small, |mut ctx, too_small| {
-                                    if too_small {
-                                        [ctx.ctx.ins().fsub(val, min), F_ZERO]
-                                    } else {
-                                        let arg = ctx.lower_expr(args[0]);
-                                        [ctx.ctx.ins().fneg(arg), val]
-                                    }
-                                })
-                            }
-                        })
-                    } else {
-                        let arg = ctx.lower_expr(args[0]);
-                        [ctx.ctx.ins().fneg(arg), val]
-                    }
+                    let arg = ctx.lower_expr(args[0]);
+                    [ctx.ctx.ins().fneg(arg), val]
                 } else {
                     let ic = ctx.lower_expr(args[1]);
-                    [ctx.ctx.ins().fsub(val, ic), F_ZERO]
+                    [ctx.ctx.ins().fsub(val, ic), val]
                 }
             })
         } else {
@@ -758,6 +737,16 @@
         self.ctx.def_resist_residual(residual[0], equation);
         self.ctx.def_react_residual(residual[1], equation);
 
+        if kind.has_modulus() {
+            let modulus = self.lower_expr(args[2]);
+            let min = if kind.has_offset() { self.lower_expr(args[3]) } else { F_ZERO };
+            let shifted = self.ctx.ins().fsub(val, min);
+            let cycles = self.ctx.ins().fdiv(shifted, modulus);
+            let cycles = self.ctx.ins().floor(cycles);
+            let wrapped = self.ctx.ins().fmul(cycles, modulus);
+            return self.ctx.ins().fsub(val, wrapped);
+        }
+
         val
     }
 
```

## Remaining observation

With the initial-condition fix ngspice still holds the first transient point at
`ic` (the `MODEINITTRAN` iteration pins the unknown), so the phase lags by one
first-step (about 20 fs here, 2e-5 cycles). It is far inside the test tolerance and
looks like an ngspice first-point convention, not an OpenVAF defect.
