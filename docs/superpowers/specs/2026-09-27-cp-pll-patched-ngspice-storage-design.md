# CP-PLL Patched ngspice Storage Design

**Status:** Lifecycle amendment approved by the user on 2026-09-27
**Direction:** User approved investigating and correcting native teardown reliability
**Baseline:** `bc3b50127cb8f56f548646d6837e688fd21d1598` on `feature/cp-pll-closed-loop`
**Revision:** Extends the approved circuit-load reset design after intermittent process-exit failure

## Goal and Binding Contracts

Complete the approved adapted CP-PLL compatibility checkpoint using bounded
native output storage while preserving later default-history API runs in the
same process. This replaces the lifecycle strategy in the approved bounded
native storage specification and its blocked Task 1 gate. The existing CP-PLL
model, reference, numerical policy, loop acceptance, and publication contracts
remain binding. ADR-012 still defines M3 synchronization as complete; this
checkpoint does not complete M4 CDR acceptance.

The nominal loop horizon is 40 us with no UIC, maximum step 10 ps, tick 1 fs,
event grouping tolerance zero, timeout 1800 s per run, dispatch ceiling 10000
per boundary, and parent-process RSS ceiling 512 MiB. Require two nominal
runs and one 2 ps maximum-step convergence run under each pinned Docker and
Podman launcher. Preserve all correlation budgets and golden/reference hashes.

## Demonstrated Blocker

Both pinned launchers, with shared-library SHA-256
`0b4faf30b8627d345e91fb46062ad05e4283dfe0b7b2a112de80c38d58507ac0`,
reported native time-vector lengths 1008, 1, and 1 for ordinary storage at
10 us, `save none` at 20 us, and ordinary storage after `save none` at 30 us.
Callbacks continued in all three analyses. This demonstrates bounded native
storage and cross-analysis leakage of its setting. It does not attribute all
full-loop RSS growth or establish the origin of earlier callbacks.

In upstream ngspice 44.2, `outitf.c` initializes static `savenone` to false,
sets it true when processing `save none`, and does not reset it for a later
analysis. Existing Python close sends `quit` without unloading the library.
Temporary diagnostic tests were removed after capturing this failed gate.

## Minimal Native Patch

Build a dedicated shared ngspice library from upstream revision
`80d22fc802557f8068d83637be905e1536e1c2a4`, the resolved `ngspice-44.2` tag.
Track a small patch, upstream identity, source verification hashes, build
recipe, and third-party license evidence in the repository.

The first patch reset `savenone` in the new-plot branch of `beginPlot`.
Its native gate failed: configured latest-value runs retained 1008, 2011,
and 3014 native time points after successive pauses, while the unpatched
library retained one point at every pause. Later ordinary runs recovered
history under that patch. Thus the reset removed leakage but did not preserve
bounded storage during the adapter's pause/resume lifecycle. These results
are diagnostic evidence, not clean-revision acceptance of the modified build.
The precise internal path that loses the save setting still needs tracing;
initial vector length one alone does not prove that the setting was enabled.

Replace the plot reset with a reset when `ngSpice_Circ()` loads a new circuit.
Define an internal `OUTresetSaveNone(void)` helper in `outitf.c`, declare it
in the internal `frontend/outitf.h`, and call it in the normal circuit-load
path before the first deck card is processed. Guard the shared-library
storage state and helper with `SHARED_MODULE`. No public shared-library API
or Python ctypes entry point is added. Do not reset from `beginPlot`.
The new circuit's save declarations select its mode; every pause/resume in
that circuit preserves it even if ngspice recreates an output plot.

This contract is circuit-scoped: sequential adapter instances load separate
circuits, so an ordinary circuit after a latest-value circuit must recover
ordinary history. Switching storage modes between unrelated analyses within
one loaded circuit is outside this change's supported contract. Concurrent
analyses in one loaded shared-library instance remain unsupported. Do not
alter integrator code, equations, convergence algorithms, timestep selection,
threshold comparisons, callback order, forced breakpoints, or output values.

Primary source:
https://github.com/imr/ngspice/blob/80d22fc802557f8068d83637be905e1536e1c2a4/src/frontend/outitf.c
https://github.com/imr/ngspice/blob/80d22fc802557f8068d83637be905e1536e1c2a4/src/sharedspice.c

## Native Lifecycle Reliability Amendment

The circuit-load reset passed the required native storage test under both
launchers from clean commit `bc3b501` (two tests passed). It retained one native
time point at successive latest-value pauses, recovered ordinary history after
circuit replacement, and matched fresh ordinary time and voltage arrays exactly.
The immediate task-completion rerun passed Docker but failed Podman: the stock
sequence printed its complete result after all adapter closes, then terminated
with `corrupted double-linked list`. Task 1 remains incomplete. Storage behavior
has supporting evidence; stable teardown and process exit do not.

The detached-background-worker explanation is an unconfirmed hypothesis.
The adapter calls synchronous `ngSpice_Command("resume")` from a Python worker
thread. Upstream `runc()` selects its background simulation worker for `bg_`
commands, so a join of that worker is not an established fix for this path.
Allocator detection at process exit does not locate the original invalid write
or free. Earlier no-quit diagnostics reused callback ownership inconsistently;
they do not establish that upstream circuit replacement is unsupported.

Before changing lifecycle behavior, trace the actual initialization, circuit
load, synchronous resume, callbacks, close, and process-exit paths. Establish
native allocation ownership and any active control or output threads. Preserve
reproduction logs and use allocator instrumentation or an instrumented native
build when needed. Diagnostic builds and generated evidence remain outside Git.
A fix requires evidence connecting the reproduced failure to the changed path;
do not add speculative thread joins, sleeps, retries, or exit-code suppression.

The permitted repair is the smallest demonstrated lifecycle correction in the
ngspice backend or its dedicated native patch. Preserve callback lifetime until
native use ends, complete any proven active native work before freeing owned
state, and make sequential adapter close and reinitialization reliable in one
process with the same loaded library. No new public native API, process boundary,
or change to simulation equations, accepted points, timestep selection, callback
values, or numerical budgets is permitted. A repair requiring those changes
needs a revised design before implementation.

Run candidate ordinary/latest-value/ordinary, reverse-order, and fresh-history
scenarios independently of the stock control so a stock crash does not prevent
collection of candidate evidence. Record every control failure explicitly as a
failed diagnostic; it is never successful control evidence. Obtain a successful
stock leakage reproduction, and require every candidate invocation to exit zero.
For each launcher, require 20 consecutive lifecycle-probe invocations from one
clean committed revision, with no retry of a failed invocation. Each invocation
exercises sequential adapters within one subprocess and one loaded library;
retain callback owners through native use and verify final ordinary arrays
against the fresh baseline. Also retain the existing pause-storage and callback
checks. Any candidate crash, hang, or mismatch fails this gate and requires
further diagnosis. This finite stress gate supplies evidence, not a proof that
all possible native races are absent.

If the repair modifies the dedicated native library, advance the manifest
capability to `circuit-scoped-save-none-v2`, pin the combined patch digest, and
reject v1 for the new streamed execution contract. If diagnosis establishes an
adapter-only correction, retain v1 and its unchanged library identity. The
implementation plan must distinguish these cases; no new manifest identity may
be claimed before the corresponding lifecycle gate passes.

## Build and Runtime Identity

Keep the pinned base image and OpenVAF. Build and install the dedicated shared
library into a separate AMSForge tool directory in the CI image; keep its
source, patch and build provenance explicit. Resolve it through the existing
`AMSFORGE_NGSPICE_SHARED_LIBRARY` environment setting. Do not overwrite the
base image's ngspice executable or library. Retain XSPICE and OSDI support
required by the existing backend acceptance.

The implementation plan must pin the source artifact and its digest, exact
configure/build arguments, and installation paths before the build is run.
Verify source and patch identities before compilation and fail clearly if the
patch cannot apply exactly. Runtime simulations remain network-free. Preserve
upstream redistribution notices and document the modified build.

Install a backend storage capability manifest alongside the dedicated library.
It records a versioned identity, upstream revision, patch digest, build
arguments, library digest, and capability `circuit-scoped-save-none-v1`: new
circuit loads reset native storage while resumes preserve it. The lifecycle
amendment determines whether the repaired contract requires v2; runtime
verification must accept only the identity selected by that amendment. Reject the
superseded `analysis-scoped-save-none-v1` identity. Runtime must verify the
library digest and supported manifest identity before automatically selecting bounded native
storage. A filename, environment variable, or unmodified `44.2` version banner
alone does not prove this capability. Missing or mismatched capability evidence
fails explicitly for the bounded streamed path; ordinary history API behavior
continues to use its existing storage contract.

Record both the unchanged base-image identity and the actual patched library
identity in run evidence. Existing historical acceptance hashes remain
historical. The new library must pass relevant legacy analog, mixed RC, and
OSDI acceptance before being used for CP-PLL completion. Update ADR-011 and
ADR-013's shared-library build choice through a new accepted decision during
implementation; preserve their synchronization and OSDI API decisions.

## Python Adapter and Observations

After native lifecycle tests pass, generate `.save none` for streamed project
execution using the verified dedicated library. Keep selected Python
observation filtering, bounded message tails, drained callback queues, arrival
snapshot semantics, and atomic publication. Ordinary in-memory API runs retain
their existing save declarations and histories.

`save none` collects all eligible native vectors but stores only the latest
value. Document native storage bounded by circuit size and Python observations
restricted to configured state, sampling, and A2D nodes. Additional unrequested
vectors must not change configured-observation semantics. Missing or nonfinite
configured observations remain errors. No frontend construct, IR schema, new
bridge setting, process boundary, or public CLI option is introduced.

Audit regressing callbacks separately. A timestamp alone does not demonstrate
that a callback came from a rejected trial. Use pinned native accepted-point
and stop paths to establish its origin before changing callback filtering.
Do not broaden endpoint normalization or event grouping tolerance.

## Verification Gates

1. Load ordinary-storage, latest-value-storage, then ordinary-storage circuits
   in the same process on unpatched and patched libraries. The unpatched
   library must reproduce leakage into the final ordinary circuit; the patched
   final circuit must retain multiple points and match a fresh-process ordinary
   baseline under unchanged numeric tolerances. Also test the reverse order. Repeated circuit loads without `quit` are
   diagnostic exploration and are not an acceptance requirement for the
   sequential-adapter initialization/close contract. Independent
   diagnostic scenarios may use separate subprocesses, but each lifecycle
   sequence must exercise one process and one loaded library.
2. Exercise several pauses within one `save none` analysis. Native vector
   length remains one as callback count and streamed observation count grow;
   resumes must not switch storage modes. Inspect vector length using the
   documented `ngGet_Vec_Info` `vector_info` ABI, not callback `vecinfo`.
   Diagnose the observed intermittent native heap corruption during repeated
   adapter teardown. Do not hide it by retries, relaxing exit-code checks, or
   splitting a required same-process sequence into separate processes. The lifecycle amendment
   above defines the repeated candidate acceptance gate. Clean committed-checkout
   runs without concurrent source edits must pass under both launchers before
   streamed adapter integration begins.
3. Verify capability-manifest absence, malformed data, incorrect capability,
   wrong library digest, and wrong patch/source identity fail explicitly.
   Verify ordinary API save behavior remains unchanged.
4. Require physical RC A2D rising/falling stops, D2A updates, immutable sampled
   snapshots, exact rational DES boundaries with opposite binary64 rounding
   signs, and repeated resume under both launchers. Preserve existing numeric
   budgets and true-overrun errors.
5. Run existing pure analog/OSDI, mixed CLI, sampled-voltage, CP, LPF, and VCO
   acceptance under both launchers and focused backend/runtime regressions.
6. Complete all six frozen 40 us loop runs and inspect lock, correlation,
   deterministic nominal traces, canonical artifacts, convergence, resource
   bounds, immutable hashes, and atomic publication contracts.
7. Run full regression from a clean committed checkout, perform final branch
   review, and publish accurate acceptance documentation. No completion claim
   is permitted from the storage probe or resource success alone.

Diagnostics sample allocations and native vector lengths at bounded intervals
and keep generated artifacts outside Git. Measure the streamed product path
separately from diagnostic API histories and profiling overhead. Report process
RSS separately from container page-cache accounting. A new physical or numeric
failure requires diagnosis under the original policy.

## Review and Planning Gate

The user approved the native lifecycle investigation and repair direction.
This written amendment requires review before the implementation plan is
amended. After approval, use writing-plans to add the diagnosis-first gate,
evidence-dependent minimal repair, explicit stock-control failure reporting,
and repeated candidate lifecycle acceptance. Preserve the previously selected
Native execution method and all six frozen full-loop acceptance runs. Existing
circuit-reset build infrastructure may be reused; Task 1 remains incomplete.
