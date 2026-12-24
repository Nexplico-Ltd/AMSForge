# CDR External-Input Discontinuity Correction

## Intent and approval stage

The user requested correction of the Vctrl voltage error, approved the isolated
comparison experiment, and then requested implementation based on its findings.
The selected direction is a narrow native notification of a changed external
excitation while preserving accepted time and analog state. This specification
makes that direction reviewable. Written-spec approval precedes implementation
planning; plan review precedes product implementation.

Relevant requirements are PRD FR-17/18/19, the numerical integrity requirements,
CDR_BENCHMARK Sections 6-8, COSIM_PROTOCOL Sections 9 and 9.1, and ADR-020/021.
The correction belongs in the ngspice backend and dedicated native build.
Frontend language semantics, AMS-IR and the generic AnalogAdapter interface
remain unchanged.

Success requires a qualified local discontinuity correction and two repeated
nominal full CDR runs plus a refined run passing all six frozen families and
the previously approved refinement limits. Local correctness and full physical
qualification are separate outcomes. Failure of the full gate must remain
visible; this design does not assume that the local fix resolves every source
of closed-loop numerical divergence.

## Evidence and chosen approach

The 2026-10-01 throwaway experiment used the unchanged compiled pump/filter
and a constant-frequency compiled analog oscillator as the A2D trigger and
phase-continuity witness. Paired cases use identical rational switching times,
a 100 ps DN pulse, and the existing nominal and refined solver profiles.
Four cases were repeated in fresh processes with identical complete results.

| Profile | Stop | First-step voltage / analytic voltage | Maximum RC error |
| --- | --- | --- | --- |
| Nominal | A2D | 0.500000000002 | 7.09928828798 uV |
| Nominal | Predeclared | 0.999999929998 | 1.96008939767e-14 V |
| Refined | A2D | 0.500000000001 | 5.01996010914 uV |
| Refined | Predeclared | 0.999999964998 | 1.15957590752e-14 V |

The A2D first voltage matches the old-zero/new-current second-order trapezoidal
formula. The control matches first-order integration. In pinned upstream
revision `80d22fc802557f8068d83637be905e1536e1c2a4`, `dctran.c` drops integration
order after a predeclared breakpoint, while `cktsetbk.c` ignores a requested
breakpoint within three ULPs of the current time. Thus a current-time call to
the existing shared breakpoint API cannot implement this correction.

Choose a dedicated paused-transient notification with first-order startup on
the next step. A same-time nonlinear solve with refreshed derivative history
would require a broader state-consistency contract, including OSDI internals;
it is deferred. Globally changing integration method or shrinking the maximum
step does not address the demonstrated missing discontinuity boundary and is
outside this correction.

The experiment observed modulo phase continuity and unchanged adapter cached
voltage across updates. It did not directly inspect hidden native state.
The first same-process second-case option-readback failure remains retained;
fresh-process probes do not qualify library reuse by themselves.

## Native notification and lifecycle

Add downstream shared-library symbol:

```c
NG_BOOL ngSpice_NotifyExternalDiscontinuity(void);
```

It returns true only for a loaded transient paused at an accepted positive
time before its final horizon, with initialized integration history and no
active solve. Reject unloaded, uninitialized, operating-point-only, completed
or running analyses. Time zero is not an admissible notification point.
Native readiness must be established by explicit circuit-scoped pause state,
set only at the accepted-point pause return in DCtran; background-thread state
alone cannot prove a synchronous analysis is paused. Clear readiness on
analysis entry, restart, solving and completion.

Use a circuit-scoped pending flag, initialized explicitly at circuit creation
and cleared on transient initialization/restart. Repeated calls during one
pause are idempotent. Loading or destroying a circuit cannot transfer the flag
to another circuit. The call only sets this flag: it does not evaluate models,
advance time, modify solution vectors, charge/phase history, accepted output,
breakpoint tables or storage mode.

Consume the flag exactly once at the next DCtran resume, before state-history
rotation and the next solve. If the accepted point already activates existing
post-breakpoint handling, preserve that handling and avoid a second timestep
reduction. Otherwise select integration order one for the first post-update
step and set the proposed next timestep to
`min(delta, max(0.1*delta, 2*CKTdelmin))`, where delta is the current finite
positive proposal. Preserve subsequent maximum-step, breakpoint and
synchronization constraints. Validate finite positive step formation;
underflow or an impossible positive step is an explicit native failure.

Do not copy, zero or overwrite charge/current/phase history. The ordinary
solver may subsequently raise integration order under its existing error
control. A rejected first trial still follows normal retry behavior; it cannot
silently reintroduce second-order startup using the pre-change derivative.
The pending flag is not a request to restart the transient or perform a
zero-duration integration step.

## Python boundary and same-time batching

Expose `NgspiceSharedLibrary.notify_external_discontinuity() -> None`, binding
the new no-argument symbol with the native Boolean ABI. Reject closed/running
wrappers, absent symbols and native false results as NgspiceLibraryError.
Calls occur only after a synchronous resume worker has returned and joined.
This wrapper does not calculate or normalize physical time.

The analog adapter retains a snapshot of external-source values last used by
native integration. `apply_updates` validates the entire batch before changing
any source, and same-time reevaluation retains the existing capacitor-state
and ideal-source observation behavior. Defer notification until `advance`
will actually resume to a later time. Compare final source values against the
snapshot so that changed-then-restored values, empty batches and unchanged
assignments produce no notification. Multiple changed channels or same-time
delta iterations produce one notification before resume.

For a genuine change at positive time, notify before installing/resuming the
next advance. A failed notification makes the adapter terminal, closes its
library and raises a source/time-located CosimError; never resume with stale
history after a failed notification. After native advance, refresh the source
snapshot. Time-zero initialization continues through its existing native
first-order startup and needs no notification. Sampled runs retain their
existing requirement to match the deck operating-point inputs at time zero.

There is no model-name special case, opt-out flag, solver-profile dependency
or automatic fallback. Adapter runs with D2A bindings require verified native
discontinuity support before transient loading; runs without D2A do not require
the new symbol. Direct shared-library users may load ordinary ngspice, but an
attempt to invoke the notification without support fails clearly.

## Dedicated build and provenance

Keep the pinned upstream revision, base image and configure flags. Add
`docker/ngspice/external-discontinuity.patch` beside the existing storage patch.
Record and check its SHA-256 in source.json before applying both patches with
zero fuzz. Continue emitting the storage sidecar with its existing storage
contract; its library digest identifies the newly built binary.

Emit a separate `<resolved-library>.discontinuity.json` sidecar with exactly
schema_version 1, capability `external-discontinuity-v1`, upstream revision,
source archive SHA-256, storage patch SHA-256, discontinuity patch SHA-256,
configure argument list and native library SHA-256. The dedicated verifier
requires the packaged expected identities and recomputes the binary digest;
reject missing, duplicate, unknown or mismatched fields and invalid hashes.
Presence of the exported symbol alone is insufficient provenance.

Add adapter property `discontinuity_capability`, returning an independent copy
of verified metadata plus the sidecar digest, or None for a no-D2A run.
Record this evidence as `ngspice_discontinuity_capability` in new mixed run
manifests. Saved CDR evidence validation checks a recorded block's fields and
cross-checks its library digest against the recorded run library. Validation
is offline: never access the old live library path. Legacy runs without the
block remain verifiable and report no recorded discontinuity correction.
Neither a legacy run nor the presence of metadata proves physical success.

## Validation and acceptance gates

First promote the isolated experiment to a maintained physical regression,
with fresh-process cases and retained accepted native times and original
observations. Demonstrate failure against the old native binary before the
patch; capability rejection and the known numerical failure are distinct
results. Existing precision option readback must still match both profiles.

The corrected nominal/refined A2D and matched predeclared cases must each
remain within the previously accepted 1e-6 V analytic RC budget at every
observed time. Check the first voltage against first-order startup at its
actual step, and reject the old half-response. Exercise positive and negative
pulses, release, overlaps, repeated pauses and nonzero initial control voltage.
For charge/phase preservation, compare native output at the boundary before
and after notification and subsequent RC/constant-frequency phase trajectories
to independent analytic solutions. Modulo phase error must remain at most
1e-6 cycles, the existing ADR-020 probe budget. Use an explicit native test
observer for snapshots of solution/history arrays across notification and
pending-flag consumption; no production state-mutation or debug API is added.

Unit/contract coverage must include missing capability, running/closed native
wrapper rejection, native false result, invalid batch atomicity, same-time
update coalescing and restoration, zero-time handling, no-update resumes,
repeated notification, terminal errors, finite timestep constraints, and
pending-state isolation across circuit replacement and restart.

Run existing native storage lifecycle, ordinary/streamed/ordinary histories,
pure analog, compiled integral, RC feedback and synchronization tests on the
new binary in both pinned launchers. Include same-process circuit reuse with
precision readback so fresh-process probes do not hide lifecycle defects.
Run focused host tests and the practical broader regression after the patch.

Only after local gates pass, build a clean committed execution image and run
two nominal 4096 UI simulations and one refined simulation with retained
native identity, snapshots, observations and verification/report artifacts.
Reuse the exact six-family comparison policy and refinement limits from the
approved solver precision design. Retain 1 ps maximum step, 1 fs event tick,
zero event-time tolerance, the 1800 s simulation timeout and one OpenMP thread.

At the first nominal trial inspect DUT-own-pulse analytic RC error and the
225 ns data/falling-clock boundary where the previous run changed pulse
polarity. This is diagnostic evidence, not permission to change event order.
If a local gate or any full-run acceptance/refinement criterion fails, retain
the complete result and stop further expensive trials for a focused diagnosis.
Do not try alternative integration methods or adjust budgets under this design.

## Files and documentation

Expected native/build changes: the new patch, source.json, build.sh and native
build README. The patch affects circuit initialization/definitions, DCtran,
the shared export and its public header.

Expected Python changes: shared.py, cosim_adapter.py, a focused
`backends/ngspice/discontinuity.py` verifier, mixed/project run provenance,
saved-run validation and relevant environment reporting. Relevant tests cover
shared ABI, adapter synchronization, build identity, saved legacy/new evidence,
physical pump/filter probes and both container launchers.

Record the accepted backend decision in DECISIONS.md, update COSIM_PROTOCOL,
ARCHITECTURE, container/native build guidance and DEVELOPMENT_HANDOFF, and add
an acceptance record with exact tested revisions and measured outcomes. Keep
earlier physical failures as history. No generated binary or raw trace is
committed; ignored evidence remains available for review.

## Explicit limitations

The local root-cause experiment establishes a stop-path integration defect,
not complete causation of the 45.3 mV closed-loop reference difference.
Sample-based crossing quantization and bang-bang detector sensitivity remain
possible contributors. This design neither changes their accepted semantics
nor promises full qualification before measuring it. Native/OSDI state
preservation and practical CP-PLL compatibility must be verified, not inferred
from cached Python voltage equality. Noise, release readiness and final MVP
acceptance remain separate milestones.
