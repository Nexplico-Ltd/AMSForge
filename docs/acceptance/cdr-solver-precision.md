# CDR Explicit Solver Precision: Failed Physical Qualification

## Outcome and preserved scope

The explicit solver profile, native option audit, original-byte evidence,
saved-run integrity checks, verification schema 1.1, and legacy report support
are implemented. Physical correlation qualification is **not achieved**.
The first complete nominal-profile run passes five frozen families and fails
Vctrl. The required second nominal and third refined full runs were not reached:
the approved design stops on a qualification failure. No repeat or full-CDR
refinement acceptance is claimed. Final Docker/Podman system, noise, release,
and MVP acceptance remain incomplete.

Frozen sources, project, bridges, original testbench, reference/golden data,
measurement code, and comparison policy were not changed. The 1 mV Vctrl
engineering cap, 1 ps maximum step, zero event-time tolerance, and 1800 s
simulation timeout remain intact. The earlier standard-precision failure
record in [cdr-correlation.md](cdr-correlation.md) remains historical evidence.

## Qualified short experiments

At source revision `b746949`, the unchanged pinned CI image ran required
compiled pump/filter, native RC feedback, and generic synchronization tests:
**15 passed in 5.44 s**. The pump/filter probe includes UP, DN, both high,
overlap, release, and repeated pause/resume, comparing all actual-time native
samples against an independent RC solution.

| Profile | RELTOL | ABSTOL (A) | VNTOL (V) | Samples | Maximum RC error (V) |
| --- | --- | --- | --- | --- | --- |
| Nominal | 1e-6 | 1e-12 | 1e-9 | 2616 | 9.15506732923621e-12 |
| Refined | 5e-7 | 5e-13 | 5e-10 | 2626 | 9.02289115818633e-12 |

Both are below the fixed 1e-6 V short-test budget. Native current-option
readback matches each requested tuple. On the final physical snapshot, these
four oracle/pulse tests were repeated: **4 passed in 2.49 s**. These short
experiments do not substitute for the full closed loop.

## Complete nominal physical attempt

- Execution and verifier revision: `90e82725b5eacc2822714a02ddea20b702fecad0`.
- Image: `localhost/amsforge-cdr:precision-90e8272`.
- Actual image ID: `sha256:967b90c81e7374be6d6ddfebfdc426f5ced1ec1f4e4d9720bdaa4c893193cf00`.
- Pinned base: `docker.io/hpretl/iic-osic-tools:2025.01`, digest
  `sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`.
- Native library SHA-256: `f33438a27e7688de961aa060cc24af885da2e1f57dc86cca9077ea2a2f9410aa`;
  capability `circuit-scoped-save-none-v2`.
- Tool versions: `openvaf 23.5.0`, `** ngspice-44.2 : Circuit level simulation program`; one OpenMP thread.
- Integral strategy: `zero-origin-integral-modulo-v1`, one source-mapped state.
- Source execution elapsed: 413.010917919 s;
  child peak RSS: 65820 KiB.
- Whole physical gate: 423.42 s; its failure is numerical, not a tool skip.
- Horizon: 4096 UI / 4.096 us; 4097 actual control samples.
- Profile, requested, and native observed tuple: 1e-6 / 1e-12 A / 1e-9 V.

| Family | Observed result | Frozen verdict |
| --- | --- | --- |
| Acquisition | Both lock at 128 ns | Passed |
| Frequency | DUT +21.6620525474 ppm; reference -67.9343524760 ppm; difference 89.5964050234 ppm <=100 ppm | Passed |
| Phase | Peak difference 12.5447998101 ps; bias difference 2.69310999275 ps <=50 ps | Passed |
| Vctrl | Maximum difference 45.3194173410 mV; 3800 failing samples; engineering cap 1 mV | Failed |
| Activity | Maximum per-window count difference 7 pulses and high-time difference 0.7 ns, within 10 pulses / 1 ns | Passed |
| Recovery | 3968 compared postlock bits, zero errors | Passed |

The first Vctrl failure is UI 226: DUT 0.0265571531876 V versus reference
0.0227052320612 V, difference 3.85192112640 mV. Maximum difference is UI 339:
DUT 0.0314196021498 V versus reference 0.0767390194908 V.
Public `simulate` returns 0 and publishes completed execution; two independent
saved-run `verify` calls return 1 and publish identical complete numerical
failure JSON. Repeated text and Markdown `report` calls return 0 and produce
identical bytes. No input/reference mutation is used to obtain these results.

## Identities and retained raw evidence

| Saved evidence | SHA-256 |
| --- | --- |
| Manifest | `4b7373a318fd4acca0b11baddbd51a1a28cc53cb41fb75a2019b0196a81d984e` |
| Verification result | `8267fbdba32328de8642931be61f607d1e8e1be552f4fbf3d8f30ee5b4fa9f41` |
| Original solver profile | `cdb7ac68201616fc59e6aa941a68700475c777b8173da3e66f1b9cb75cd656b5` |
| Exact loaded runtime deck | `a33947177ad585845374c9f59e0c9594a519d5a0eb988172ffa3fa3b68dd49a8` |
| Native option listing | `aa553e37ae64fb60f315f2072b1a3dc2a69226401b7fb802054bbc9ecfbac279` |
| CDR events | `3704a0e86cef4bb71939ef9fb253084df04d6c2d823f5c2f2fb3f79a3839603a` |
| CDR Vctrl grid | `19ea530441c550e64f12762f02549f8f90845f6bdf5068dfae6f64e13dc4ba83` |

The clean snapshot was exported with `sh docker/prepare-context.sh` and built
using unchanged `docker/Dockerfile.ci`, explicit full execution revision, and
`AMSFORGE_SOURCE_DIRTY_STATE=clean`. Qualification uses a read-only image,
writable `/tmp` tmpfs, UID/GID 1000:1000, ignored evidence mounted at
`/artifacts`, and committed source-package tests with
`PYTHONPATH=/opt/amsforge/source/src:/opt/amsforge/source`.

The mandatory commands inside that image were:

```sh
python3 -m pytest -q -p no:cacheprovider tests/backend/test_cdr_solver_precision.py --basetemp=/artifacts/pulse-final
python3 -m pytest -q -p no:cacheprovider tests/integration/test_cdr_physical.py --basetemp=/artifacts/physical
```

Set `AMSFORGE_REQUIRE_NGSPICE_COSIM=1` and disable bytecode writes. The source
simulation child runs public `python3 -m amsforge simulate` under
`/usr/bin/time -v`; exact argument arrays, stdout/stderr, time output, and
resource measurements are saved in `measurement-0/`.

Raw artifacts remain in the implementation worktree's ignored
`.superpowers/sdd/2026-09-30-cdr-solver-precision/`. The final attempt is under
`full-physical/physical/test_cdr_physical_correlates_t0/`; its completed
`cdr-physical-0/`, two verification directories, four reports, and
`physical-summary.json` are preserved. Build/qualification logs are under
`full-physical/`. Earlier collection, fixture syntax, and native-listing parser
failures remain in `native-short/`; none counts as physical qualification.

## Remaining numerical issue and next design boundary

RC integration driven by the complete DUT's own UP/DN trace differs from its
Vctrl by up to **0.00040109161378430735 V at UI 185**. At UI 2 the error is
already 7.05739945808 uV; the prescribed-stop short experiment did not expose
this coupled-loop behavior.

The first DN pulse begins at 1.4075000000000407 ns and lasts exactly 100 ps.
The first accepted sample afterward is at 1.4082099313488486 ns, an interval
of 0.7099313488079333 ps. Observed voltage is -7.09928828804214 uV; the exact
new-current RC response is -14.1985765760259 uV. The observed value matches
trapezoidal integration with old endpoint current zero and new current
-20 uA to 6.43745039913e-19 V.

This is evidence consistent with stale pre-update integration history when
an A2D stop causes a D2A change, unlike a predeclared forced stop. It is an
inference from retained samples, not qualification of a native-history fix.
A focused design revision must investigate the discontinuity notification /
right-limit derivative contract while preserving capacitor/integral state,
source semantics, and exact synchronization. No native notification API,
current-time breakpoint behavior, new profile, or native patch has been
qualified here. Do not tune tolerances or budgets to turn this failure green.

The next design should first reproduce an A2D-triggered D2A current change
in an isolated compiled pump/filter loop, with an equivalent predeclared-stop
control case. Retain the accepted time, first right-limit voltage sample,
capacitor/integral state, and subsequent RC response for both profiles. Then
evaluate a narrowly scoped native discontinuity notification against that
same-time/state-preservation contract. Only a demonstrated contract should
advance to an implementation plan and a new clean-image three-run full gate.
Restarting the transient, overwriting capacitor state, or weakening the
frozen reference comparison is not an admissible correction.

Detailed read-only diagnostics are `diagnostic-own-pulse-rc.json`,
`diagnostic-rc-checkpoints.json`, `diagnostic-first-pulses.json`, and
`diagnostic-first-pulse-samples.json` under `full-physical/`.

## Host regression and review status

Before final input/report review corrections, the practical broad host suite
passed **1587 tests with 50 optional skips in 1758.34 s** using:

```sh
PYTHONPATH=src:. python3 -m pytest -q --ignore=tests/backend/test_cdr_native_vco.py --ignore=tests/integration/test_cdr_physical.py
```

The raw native idtmod characterization and expensive full CDR physical test
are explicitly excluded from this host invocation. Optional host skips are
separate from the mandatory measured Docker failure above.

One independent whole-branch review covered `6ffc3d9..90e8272`. It found
four Important defects and no Critical or Minor findings: `.opt` ownership
bypass, a `#` comment interrupting option-continuation checks, uncaught deeply
nested JSON, and schema 1.0 reports using unvalidated solver metadata. Each
was reproduced by a failing regression test before the single fix pass:
**10 failed, 58 passed**, then **68 passed** after the fixes. Public CLI
coverage additionally checks rejection before compiler startup. The review
did not qualify a native integration fix, unknown repeat/refinement results,
signed authenticity, or these subsequent acceptance-document edits.

These corrections affect invalid inputs and legacy metadata presentation.
The profiled physical attempt retains its original execution and verifier
revision; it is not a run of the later parser/report correction. This record
does not turn the failed physical gate into acceptance.

The complete related regression after the fix pass passed **452 tests with
one optional skip in 157.97 s**, including saved-evidence/CLI validation and
installed-wheel smoke tests. A separate document/frozen-input check passed
**25 tests with one optional skip in 0.48 s**.

Completing the same comment-ownership finding also covered `//` and `;`
comment-only boundaries and a `$` without a separator. The extended tests
first produced **5 failures, 22 passes**; the final complete related suite
then passed **457 tests with one optional skip in 160.18 s**. Native runtime
deck generation, frozen inputs, valid precision values, and comparison
semantics remain unchanged.

The practical broad host run after the first review corrections completed
with **1601 passed, 50 optional skips in 1760.56 s**, using the same explicit
exclusions as above (`review-broad.log`). It started before the final comment
lexer extension. All affected suites were rerun after that extension in the
457-test result above; no second whole-host run of the final lexer revision
is claimed. The mandatory native physical failure remains a separate gate.

At verifier revision `bd320334bf1ffc3f122d28e609e45f24e7518cd1`, the public
CLI re-verified the retained physical run twice from its host evidence path:
both returned 1 with the same five passing families and failed Vctrl.
Their verification bytes match, SHA-256
`95b3c34cac7bd520ed224ee463b8c2078f68ac645fe873714f722d77eb226faf`.
Repeated text/Markdown reports returned 0 and matched bytes. Exact commands
and outputs are retained under `post-review-final/` in the ignored workspace.
This validates reuse of the original native evidence with the corrected
validators; it is not a second physical simulation.
