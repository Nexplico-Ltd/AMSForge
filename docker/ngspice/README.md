# AMSForge ngspice shared-library build

The CI image retains the pinned ngspice 44.2 executable and base shared
library. AMSForge also builds a dedicated shared library from the source
archive and revision recorded in `source.json`.

`reset-save-none.patch` resets ngspice's shared-module latest-value storage
when `ngSpice_Circ()` accepts a new circuit, before processing its first deck
card. Resume within that circuit preserves the setting, including when the
analysis recreates an output plot. Each sequential adapter closes its prior
ngspice session before initializing and loading the next circuit.

The candidate storage contract is `circuit-scoped-save-none-v2`. Switching
save modes between unrelated analyses in one loaded circuit remains unsupported.
Repeated circuit replacement without quit is outside this acceptance contract;
earlier diagnostics did not establish that the upstream API is inherently unsafe.

The combined patch also clears the global source-information tail after shared
`com_quit()` removes its circuits. The upstream quit path frees the circuit's
source-list nodes while retaining `sourceinfo`; a later initialization reads
`spinit` and appends through that freed tail. AddressSanitizer reproduced an
8-byte write after free in `wl_append_word`, with allocation during the prior
circuit load and release in `com_quit` / `wl_delete`. The identical diagnostic
sequence exited zero without an invalid-access report after clearing the tail.
This change preserves the existing source-string and list-node release paths;
it adds no simulation-thread synchronization or numerical behavior change.

Candidate acceptance requires 20 consecutive lifecycle probe invocations under
each pinned launcher, exact ordinary-history equality against a fresh baseline,
and bounded latest-value storage through pauses. All candidate failures fail
the gate. Stock crashes and timeouts are recorded as failed diagnostics while
candidate evidence is collected independently; a successful stock leakage
control is still required. Probe success does not imply full CP-PLL acceptance.

The build verifies the source archive digest and all four exact patch digests, enables
shared-library, OSDI, XSPICE, and KLU support, and writes a `.storage.json`
capability manifest beside the resolved shared object. The manifest binds the
storage behavior to the source revision, patch, configure arguments, and
installed binary digest. AMSForge verifies that manifest before using bounded
storage for streamed project execution.

The native storage flag remains process-global while one analysis runs. The
adapter continues to use the existing single active shared-library instance;
this build does not add parallel ngspice instances.

`external-discontinuity.patch` adds the downstream shared export
`ngSpice_NotifyExternalDiscontinuity()`. A positive-time accepted transient
pause may mark changed external excitation for first-order startup on the next
resume. The notification preserves accepted time, solution and integration
history. It rejects running, time-zero, unloaded and completed analyses;
repeated notifications during one pause are idempotent. The pending state is
circuit-scoped and is cleared on initialization/restart.

The dedicated `.discontinuity.json` sidecar binds `external-discontinuity-v1`
to both patches, the source/configure identity and the actual binary digest.
It is separate from the unchanged bounded-storage contract. Test-only native
state observers are compiled into temporary diagnostic builds, never the
production library. Native notification and physical CDR qualification have
separate acceptance gates.

The ngspice source is distributed under the license and notices in `COPYING`.
The [patch attribution and license notices](NOTICE.md) retain the applicable
upstream terms and touched-file notices. Include that notice with the four
patch files when distributing them. Original AMSForge contributions use the
root Apache-2.0 license; upstream material retains its own terms.
The AMSForge patch is an explicit downstream modification of `outitf.c`,
`outitf.h`, `sharedspice.c`, and `misccoms.c`. The discontinuity patch also
modifies `cktdefs.h`, `cktinit.c`, `dctran.c`, and `sharedspice.h`.


`crossing-refinement.patch` adds paused ClearCrossings/AddCrossing exports and
circuit-scoped voltage monitors. Converged crossing trials are bisected before
acceptance through ordinary rejection and event backup. Accepted baselines are
updated only after device acceptance; an accepted refined trip restores the
pre-bracket next-step candidate within maximum step. Restart clears monitors.
The `.crossing.json` sidecar binds `accepted-crossing-refinement-v1` to all three
patches, pinned source/configure and actual binary. Proven model-output A2D
requires this separately verified capability. The patch also modifies
`cktdefs.h`, `sharedspice.h`, `sharedspice.c`, `cktinit.c` and `dctran.c`.


`source-cross.patch` adds `ngSpice_AddSourceCrossing` and
`ngSpice_ClearSourceCrossings`. Source monitors retain the accepted strict side
through exact zero, accept initially zero baselines and direction 0, and share
the 64-slot circuit inventory with ordinary A2D monitors. Each clear operation
removes only its own monitor class. Source histories survive accepted pauses;
restart clears both classes. Source trials use the existing pre-accept bisection
and ordinary rejected-step backup; unaccepted trials never update sign history.
The adapter registers source endpoints once, filters directions after accepted
history updates, and consumes baseline departures internally without dispatch.

The build runs `qualify-source-cross.py` against the just-built binary before
writing `.source-cross.json`. Smooth roots, zero plateau departure and joint
slot/clear probes must pass. The `source-cross-events-v1` record binds all four
patches, binary and qualification-script identity plus physical probe signatures.
Independent compiled OSDI fixtures remain a separate adapter acceptance gate.
The bracket target is 0.1 fs; the smooth-fixture root and half-step acceptance
budget is 1 fs, with no universal waveform or pulse-resolution guarantee.

OSDI timing qualification uses reltol=1e-9, abstol=1e-15 and vntol=1e-12.
Default convergence settings showed 140-280 fs plateau-departure delay even
with the native bracket enabled. Refining the solver's accepted voltage sign
does not remove the model convergence error. Tests retain the 1 fs oracle
budget and separately compare half maximum step at the same explicit precision.
