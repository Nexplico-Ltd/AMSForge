# CDR Clock Refinement and Phase-Consistency Repair

This record retains the repair chronology. The later [final MVP audit](v04-mvp.md)
establishes v0.4 acceptance; earlier pending statements here describe their
respective checkpoints.

## Scope and status

The requested Vctrl repair preserves source models, bridges, solver profiles,
1 ps maximum step, 1 fs event tick, zero grouping tolerance, budgets and comparison
limits. Native trip refinement and exact integral conditioning are implemented.
Complete installed correlation, CP-PLL compatibility, and broad regression now
pass for the fixed profiles. This qualifies the repaired CDR workflow on the
recorded pinned Docker and Podman builds; it does not claim unrestricted
long-duration numerical accuracy or complete v0.4/MVP acceptance.

## Native crossing evidence

Code `99d7850048f113e87074d718f76b39bb71f3e1e8` uses native pre-accept bisection
with a 0.1 fs bracket. Python registration/capability tests went RED (20 failures)
to GREEN (63 focused tests); adapter/offline/publication tests went RED (28
failures), with three additional standalone-inventory failures, then GREEN
(362 focused tests; task completion rerun 342). Compiled clock tests pass both
polarities, close data boundaries, multiple earliest trips, repeated pauses and
invalid/full-capacity native registration. Explicit old-route characterization
conflates trips 50 fs before data with that exact data boundary (7 tests passed).

Initially, retaining the tiny refined step broke two unchanged first-order RC
assertions. Restoring the pre-bracket next-step candidate after trip acceptance
made all six clock/discontinuity physical tests pass (one optional old binary
control skipped). No tolerance was widened. Rejected steps use the native event
backup/retry path and cannot update accepted monitor baselines.

Clean installed nominal-1 CDR runs completed under both launchers:

| Identity | Docker | Podman |
| --- | --- | --- |
| Image ID | `sha256:a0f386eabbb4865610a2deb02844c916dda61a1ba604c520e32341246be12884` | `8f2826fc83daf23bb7468c5c2ea5c6a6d95e2db522eb7ed807641f4179f1299b` |
| Native SHA-256 | `3324bd7cc16e1a0b9c1f553a120391521913e3aee82f7dc477b34a364591c45f` | `208152bc1c9a7736c8df6cf3a845f92339e33f2e73aeb3035f6d837f4a20f8a2` |
| Source wall seconds | 214.875875 | 217.779921 |

Both observations are byte identical:

- Events: `7f177aa168542ff31c24b0fbd9281c61e61d91c097a36fcd85525af603248221`.
- Vctrl: `18dd3989620275c7219e2aefd8fa1970185c79e85e257f22b9eb0fe8c8bd6de9`.
- Crossing patch: `7601841defae386f2a53f4a2a4b71e0c66be0feefe87e2b237e8ab45cbcb964e`.

The 227 ns wrong pulse is repaired, but frozen control has 3500 failed checks,
first at 373 ns, maximum 0.048596874333 V. Other five families pass. Nominal-2
and refined are not reached; these runs do not establish complete acceptance.

## Independently reproduced reference defect

The frozen reference's crossing solver replaces actual integrated phase with
the crossing target, discarding each positive bracket remainder. Independent
closed-form RC/VCO replay of its own pump events finds accumulated clock delay:
141.205 fs at 227 ns, 229.204 fs at 372 ns and 2544.995 fs at the horizon.
Before 372 ns, the native run agrees with independent phase within 0.111 fs.
At 372 ns native clock precedes data but reference clock follows it, reversing
the next detector pulse. Native root refinement cannot legitimately reproduce
this artificial reference phase loss.

A feedback-free 995 MHz constant-frequency reproduction accumulates 20.559 fs
of reference error after 80 crossings, despite a 1 fs bracket. Its phase
conservation test fails at the first edge. An ignored copy preserving actual
phase (snapping only roundoff just below target) passes all 80 edges. Independent
reference regeneration passes the unchanged 10/5/2.5 ps convergence gate:
maximum clock-step difference 0.811 fs, Vctrl difference 12.2 pV, identical pump
activity and zero recovery errors. At that diagnostic stage, no tracked reference/source/policy was modified;
the explicitly approved tracked replacement is recorded below.

## Exact native integral conditioning

Against that corrected candidate, the original refined native run still first
diverges at 2647 ns (748 failed checks, maximum 0.024603152385 V). Approximately
5.5 fs of native integration drift straddles the near-data clock at 2646 ns.
The exact backend identity `integral(c + g(t)) = c*t + integral(g(t))` avoids
integrating the large constant carrier into an unwrapped native state. Source
literals/model parameters and their arithmetic prove time invariance; other
expressions keep the previous integral route.

A separately hashed diagnostic source overlay completed full 4096 UI and passed
all six metrics against the independently corrected reference. Vctrl has zero
failed checks and maximum difference `2.6405229391901486e-10 V`. This overlay is
explicitly diagnostic and is not an installed production qualification.

Production conditioning retains one native integral, modulo, initialization and
source identity; source IR/schema are unchanged. It records
`constant-frequency-split-integral-modulo-v2` and the constant operand IR ID.
The saved-run loader verifies v2 by deterministic lowering of captured IR;
legacy v1 remains readable. Algebraic/source tests went RED (five failures) to
GREEN (20); focused backend/verifier/project tests pass 216. Current compiled
variable-frequency, full-horizon, pause, clock and RC probes pass 16 with three
optional legacy controls skipped.

## Retained evidence and limits

All commands, source overlays, binary/image identities, failures, pure replay,
reference candidates and successful diagnostics remain under the active worktree's
ignored `.superpowers/sdd/2026-10-03-cdr-clock-crossing/`. The old original
reference and earlier CP-PLL/CDR evidence are retained. The user explicitly authorized reference correction and regeneration on 2026-10-03.
The replacement must establish phase
conservation independently, never fit DUT measurements or widen limits.

Native brackets resolve detected trips, not pulses missed entirely between
trials. Registration requires untripped finite voltage baselines; unsupported
native states and nonrepresentable refinement fail clearly. Bracket accuracy and
integration accuracy are distinct. No unrestricted long-duration numerical
accuracy or final MVP acceptance is claimed by these diagnostics.


## Approved reference replacement

Explicit user approval on 2026-10-03 permits correcting the independently proven
reference defect while preserving the old bundle and source/policy limits.
`benchmarks/cdr/reference/history/phase-clamping-v1.tar.gz` contains all 26
original tracked benchmark files with exact original bytes. Archive SHA-256:
`7494a49f0fa8f7a797cc8677f347d5f021f6feb766b865b5fa9eedf83e662ede`.
Original golden SHA-256:
`160daf34a761519a59b9896321e0cf6e881348fd9734abbc813cb6ea54022e7d`.

The tracked repair is the independently tested phase-preservation correction.
Reference tests went RED (four failures: phase conservation, generation context
and product loading) to GREEN after the minimal algorithm/provenance change.
The replacement records approved repair after diagnosis and before fresh DUT
qualification. It never imports DUT data. Independent generation, frozen
integrity, byte regeneration and clean installed physical qualification remain
separate checks.


Approved regeneration uses recorded Python 3.12.3. The unchanged three-step
convergence gate passes: largest clock-step difference 0.811 fs and Vctrl
step difference 12.2 pV. Canonical regeneration and old/new loader checks pass
21 tests under that interpreter; the host targeted gate passes 29 tests with
one recorded-interpreter skip. Current golden SHA-256:
`6dd93a23fcba47ba0fbba130b579b975342573d0d15ec1ba2beceee6ef343356`;
provenance SHA-256:
`74dc0409f60dc63e677cb666bb264e1b0bf3bd5af833f2132e91df7a75cf0ce7`.
Archived source, scenario, stimulus, bridges, solver testbench, measurement and
policy bytes match the current controls exactly.

## Installed qualification after approved repair (2026-10-04)

Clean images built from code revision `8968b730d13c57953cf45122cd4dfaf2fc135eb2`
passed the complete physical CDR gate under both Docker and Podman. Each launcher
ran nominal-1, nominal-2, and refined profiles; all six metric families passed
on all six runs. The two nominal observations are byte-identical per launcher,
and matching roles are byte-identical across launchers for events, Vctrl, IR,
generated Verilog-A, circuit, and origin map. Both launcher precision gates
passed. Maximum absolute Vctrl difference was `2.6405229391901486e-10 V` in
nominal runs and `2.6148824772143087e-10 V` in refined runs, against the
unchanged 1 mV engineering cap and original comparison policy.

| Launcher | Image ID | Native library SHA-256 | Source wall seconds (nominal-1, nominal-2, refined) |
| --- | --- | --- | --- |
| Docker | `sha256:364a7a7d26867567e822b42f8e0f91464bb9ec505482cf73fde7255c2bf3967d` | `41d1cd89c6a8aa7c215cb260b5903f8af753397ac1ae03b81a9b8d737fa66369` | 208.878, 206.092, 212.615 |
| Podman | `62ee1369f8a69e85afd9329345ba9e0ed14164effa7481f4bce9cf29ac01b6d5` | `65fdfcf00256c457c87676376134c441c8901f535646bf5dfec75edc1485cb70` | 201.280, 206.920, 205.174 |

The complete Docker/Podman CP-PLL closed-loop compatibility test then passed
all six nominal-repeat/refinement runs at unchanged `N=200`, `40 us`, `10 ps`
nominal and `2 ps` refined settings. Both nominal repeats matched; all runs
locked and passed reference, resource, and refinement acceptance. The test
reported `7 passed` in `5654.44 s`; this was run sequentially after CDR to fit
the four-core host. The broad regression, with the two primary physical CDR and
CP-PLL tests excluded because their full gates had just run separately, first
reported `1823 passed, 24 skipped, 1 failed` in `1783.46 s`. Its sole failure was a
stale backend test asserting the pre-conditioning output substring
`(0.6 + idt(`. The test expectation was corrected to assert generated
`$abstime` and exactly one native `idt`; the focused repaired gate passed 18
tests.

The first rerun before committing that correction and these docs reported
`1792 passed, 24 skipped, 20 failed, 12 errors`: all container build gates
rejected the intentionally dirty worktree before building. No product failure
was reported by those gates. The correction and record are committed before the
required clean-checkout broad rerun. The final clean-checkout broad regression
passed: `1824 passed, 24 skipped` in `1782.71 s`. It used the same required
container environment, excluding only the two complete CDR and CP-PLL physical
gates already run separately.

The clean physical containers qualify code revision `8968b73`; subsequent
changes in this worktree are limited to documentation and this stale test
expectation. Raw commands, manifests, outputs, and failure history are retained
under the ignored worktree `.superpowers/sdd/2026-10-03-cdr-clock-crossing/`.

## Installed requalification after zero-hysteresis boundary fix (2026-10-04)

Final review found that a zero-hysteresis falling monitor could not be
registered when its accepted baseline equaled the threshold. The adapter also
used an inclusive stop at that same baseline. Revision `a0091cc8830534682444cba4827be33cf2ec24bf`
aligns these semantics: a falling crossing may start at equality, trips only
when the accepted destination is below threshold, and uses a strict stop for
zero hysteresis. Positive-hysteresis stop semantics are unchanged. The frozen
CDR reference, source models, bridge/stimulus, solver profiles, event budgets,
and comparison limits are unchanged.

Clean pinned images built from `a0091cc` passed the crossing/CDR prerequisite
probes (`17 passed, 3 skipped` per launcher) and the full CDR integration gate
(`1 passed` per launcher). Each full gate ran nominal-1, nominal-2, and refined
profiles; all six metric families passed for all six runs. Nominal repeated
event and Vctrl observations were byte-identical, and observations matched
across Docker and Podman by profile. All 4,230 checks in each launcher's
precision qualification passed. The maximum absolute control-voltage
difference was `2.6405229391901486e-10 V` for nominal and
`2.6148824772143087e-10 V` for refined, within the unchanged limits.

| Launcher | Image ID | Native library SHA-256 | Source wall seconds (nominal-1, nominal-2, refined) |
| --- | --- | --- | --- |
| Docker | `sha256:75ebca90020f8f40b37020432fd0bd50794724c9156b4f17e5be44f02e08d435` | `370f14762e976a7701c775bb1b0e3a8a340af9ab20b2b8aaa02a048b623fb024` | 217.404, 214.099, 218.551 |
| Podman | `496baceb38dba9eab2ba43f940022bf35c8a2f64df66dc3a02e315ea325d8045` | `370f14762e976a7701c775bb1b0e3a8a340af9ab20b2b8aaa02a048b623fb024` | 218.485, 209.173, 207.321 |

Crossing prerequisite probes took 33.23 seconds on Docker and 46.49 seconds on
Podman. The native crossing patch SHA-256 is
`34b34bb1f0c0b0bcc70a8c6e33de07beda688739b490f1964ca2e505fe17fc83`. Image
IDs, exact invocations, raw outputs, manifests and observations are retained
under `.superpowers/sdd/2026-10-03-cdr-clock-crossing/cdr-equality-fix-qualified/`.
The broad regression after this native boundary change is recorded separately
once its clean-checkout run completes; the earlier `1824 passed, 24 skipped`
result predates `a0091cc`.

The final clean-checkout broad regression on `a0091cc` then passed with
`1825 passed, 25 skipped` in `1938.24 s` (32:18), using the required container
environment and excluding only the complete CDR physical gate and complete
CP-PLL closed-loop gate. Those physical gates have separate passing results
recorded above and in the CP-PLL acceptance record. A scoped independent review
of `5be1240..a0091cc` found no Critical, Important, or Minor issues. The review
environment skipped the compiled physical regression because its local native
library was unavailable; the compiled equality/rearming regression was instead
executed in the pinned Docker and Podman images as part of the prerequisite
probes recorded above.
