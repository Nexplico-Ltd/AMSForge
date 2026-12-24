# CP-PLL process ownership feasibility design

Status: Approved by the user on 2026-10-02 for diagnostic implementation
planning. Not an accepted production architecture decision or a production
implementation authorization.

## Goal and approved investigation scope

The user authorized an architecture review after the batch-replay experiment
failed readiness. The intended outcome is reliable CP-PLL execution within the
existing numerical and resource contract. Investigate ownership of the complete
simulation job, rather than assuming another local optimization will close the
gap. This document proposes one diagnostic experiment; it does not authorize
shipping previous prototypes or replacing the production adapter.

Keep frozen source, bridge semantics, exact event time, native accepted samples,
source-change notification, solver settings, references and tolerances. The
required physical gate remains two nominal 10 ps runs and one refined 2 ps run
per Docker/Podman launcher, each at 40 us and 1800 s. Retain the nominal 512 MiB
parent Python RSS ceiling. The diagnostic threshold remains 22.5 s at 500 ns
for both steps. Neither short-run success nor process isolation is qualification.

Requirements derive from ADR-011/013/016/022, `docs/COSIM_PROTOCOL.md`, the CP-PLL
checkpoint in `docs/PRD.md`, and the accepted worker design's unchanged gates.
The current runtime source is `61cac28b4e96af86469323955af8f314d7c49e71`.

## Evidence and the remaining uncertainty

[The throughput record](../../acceptance/cp-pll-throughput.md) retains the full
history and artifact locations. Four distinct approaches have missed readiness:

| Candidate | 500 ns candidate result | Relevant limitation |
| --- | --- | --- |
| Reusable resume thread | 27.783559 s at 10 ps; 54.926477 s at 2 ps | 2 ps became slower; caller/worker handoff remained |
| Native numerical callbacks | 27.014605 s; 36.574592 s | Removed Python numerical callbacks, retained resume lifecycle |
| Source/layout reuse | 28.042844 s; 35.753771 s | Paired improvement about 3%; every resume still notified layout |
| Batch Python replay | 27.172310 s; 34.762019 s | Paired improvement 0.11%/2.67%; thread lifecycle unchanged |

These experiments used different fresh baselines and host conditions. Their
candidate times are not a cumulative improvement series. All preserved the
five required trace streams in their measured fixtures; none passed 22.5 s at
both steps. Profiler perturbation prevents extrapolating function CPU timings
into savings. The latest matrix's process user plus system CPU was approximately
1.005 to 1.017 times measured CLI wall time. This is consistent with substantial
CPU work, but does not identify which thread or operation dominates.

The CP-PLL fixture has no configured A2D endpoints and has one arrival-snapshot
sampled-real endpoint. Even here, 500 ns produces 10158 resumes and 10159
vector-init callbacks. There are 80886/279790 data callbacks at 10 ps/2 ps.
An arrival must remain visible to DES and sampled-real feedback before the
next analog advance. Removing or grouping these arrivals is outside scope.

The hypothesis is that transferring synchronous resume execution between two
Python threads at every arrival imposes useful-to-remove overhead beyond thread
creation. The earlier persistent-thread failure does not test execution without
that handoff. Evidence does not yet prove sufficient savings.

## Current ownership and native control flow

The coordinator in `src/amsforge/runtime/cosim.py` selects the earliest DES,
observation or horizon boundary, calls the adapter, commits sampled-real/A2D
values, drains DES work, applies final D2A changes and reevaluates at that time.

`NgspiceAnalogAdapter.advance` currently performs these steps:

1. Notify a changed positive-time source before further integration.
2. Set the active rational endpoint and its native double representation.
3. Install the forced breakpoint and textual time/A2D stop conditions.
4. Create a Python thread for synchronous `command("resume")` and join it.
5. After the command returns, release completed command history.
6. Clear the active endpoint, consume coherent rows and accept the arrival.

The diagnostic bridge also flushes rows, snapshots held sources and updates its
limiter around native control calls. Its caches preserve validation boundaries.
Batch replay still uses per-row locks and the original TraceSink serializer.

The retained native source traces resume through `com_resume`, `if_run` and
`DCTran`. The resume branch relinks the existing plot through `OUTpBeginPlot`;
shared `sh_vecinit` then refreshes callback structures. Native pause returns
`E_PAUSE` only after an accepted point and marks external paused state. This is
not a new circuit or operating-point solve. Typed control or a continuously
running native loop would need to preserve these state transitions explicitly.
No native rebuild or patch is proposed for this experiment.

The production timeout path can still issue halt/close after a foreground
resume thread remains alive. The existing short probes avoided that lifetime
hazard with an external child-process supervisor. This experiment retains that
protection; it does not validate or repair the production timeout path.

## Alternatives and selected diagnostic direction

| Approach | Benefit to test | Cost and risk | Decision |
| --- | --- | --- | --- |
| Own the complete DES/ngspice loop in one supervised process; resume on its calling thread | Remove thread creation and every caller/worker handoff, without per-arrival IPC | Throughput unknown; production supervision/publication needs a separate design | Selected diagnostic |
| Add a typed native advance transaction replacing frontend stop/control commands | Potentially remove repeated parsing and control setup | New native ABI/provenance; early-crossing and accepted-state behavior require qualification | Defer until ownership evidence identifies remaining control cost |
| Keep a native analysis continuously active and pause it through a rendezvous | Potentially avoid repeated resume initialization | Changes pause, output-layout and startup/history transitions; largest numerical risk | Do not pursue on current evidence |

The selected process contains both DES and ngspice. A parent that executes DES
while an analog child exchanges messages at each arrival would retain the
handoff at a more expensive boundary; it is excluded. A reusable thread with a
request queue is also excluded because it was already tested.

## Diagnostic components and successful flow

Reuse the existing external process supervision pattern. Each fresh child owns
the complete CLI simulation, event coordinator, adapter, native library, held
sources and row/trace state. On the candidate path, its calling thread executes
`command("resume")`, propagates its exception if any, and calls
`clear_command_history()` only after normal return. Do not create a resume
thread, queue or per-arrival IPC channel. All other advance logic stays intact.

Both arms use the exact measured source/layout reuse and corrected batch-replay
candidate as their common substrate. This is an explicitly recorded diagnostic
baseline, not production code. The single changed variable is resume dispatch:
fresh thread plus join versus direct synchronous execution. Do not combine a
new cache, serializer, control transaction or solver change with this trial.

Retain the original helper binary/build record, pinned header, runtime, image
and ngspice library. Copy the prior probe into a fresh ignored task directory;
never mutate its scripts or raw evidence. Capture an immutable measured source
snapshot, exact container command, input bytes and artifact hashes before runs.

The existing native ownership rule remains: flush owned rows at the original
barriers, retain exact endpoint identity while replaying, complete callbacks and
row replay before clearing history or closing, then return the accepted arrival
to the same coordinator. Keep duplicate-name, signed-zero, finite/missing,
monotone, callback-error and method-replacement behavior unchanged.

## Failure and lifetime boundary

The outer supervisor retains an external 120 s limit per diagnostic child. A
stuck native call is terminated as a process; no other thread enters native
halt, history-clear, quit or bridge destruction while that call is active.
Require termination and reaping before the supervisor returns a failed trial.
Normal children close the native session after all synchronous calls return.

A callback/command error must stop further integration and fail the child.
An externally killed child is never a successful result, regardless of partial
trace files or a manifest found on disk. Preserve failure logs and the launch
ledger; do not rerun a failed child into its old directory. Retain abandoned
private staging for diagnosis rather than claiming complete cleanup semantics.

The probe does not introduce a public job protocol or split production
publication between processes. Existing CLI publication on successful children
remains in use. Production adoption would separately specify parent ownership
of staging, completed-result validation, terminal deadline races, kill/reap of
descendants and atomic publication after worker exit. That work is not approved
or implemented by this diagnostic design.

## Tests before performance trials

Add diagnostic tests before changing resume dispatch:

- Direct resume and command-history release execute on the calling thread.
  Thread creation fails if attempted; calls retain the original order.
- A resume exception skips history release, propagates the error and prevents
  another integration request. Existing callback errors remain observable.
- Ordinary exact-adapter advance retains the active endpoint during replay and
  clears it before sample consumption/accepted-arrival handling.
- A deliberately non-returning fake native request is supervised in a child.
  Timeout kills/reaps it without native cleanup or successful-result reporting.
- Corrupt/missing row, callback, thread, identity and resource evidence is
  rejected. In particular, swapping arm identities must not satisfy readiness.

Run the inherited bridge/cache/replay and lifecycle/publication tests, focused
backend adapter/shared tests and TraceSink tests. Run the probe suite in the
pinned image with no performance children active. Complete one independent
read-only review and a bounded correction pass before capturing measured code.
Do not repeat the full product suite for a diagnostic-only overlay.

## Frozen measurement and evidence gate

Run four fresh characterization children: baseline/candidate at 100 ns for
10 ps, then 2 ps. Require matching traces/counts and matching retained evidence
before starting the longer matrix. Then run three alternating 500 ns pairs per
step, ordered baseline/candidate, candidate/baseline, baseline/candidate.
Keep all 16 children, including slow trials. No profiler or owned concurrent
heavy job is allowed during speed trials.

Check all five traces byte for byte: voltages, assignments, sampled voltages,
events and synchronization. Native data/vsrc/isrc/sync/init/resume counts must
match both arms and retained batch-replay evidence. The deliberate exception
is Python resume-thread count: baseline equals resumes, candidate is zero.
No native sample, initialization callback, source request or synchronization
boundary is removed to obtain this count change. Both arms must replay all
native rows through the same batch path and retain balanced setup counters.

The original 40 us native deck, 1800 s manifest timeout, 10 ps/2 ps step
adaptations, frozen input and consumed-source hashes remain. Retain image/native
and actual helper/build identities, Python/OpenMP identity, CPU, RSS, load,
cgroup limits and buffer peak. The owned buffer stays at or below 1 MiB.
No child-parent split is introduced within the measured CLI process, so moving
work out of the monitored parent cannot masquerade as lower resource usage.

Recompute medians and evidence checks from raw artifacts using a separate audit.
Readiness requires a lower candidate median than its paired baseline and a
candidate median at or below 22.5 s for both steps. An empty semantic error list
with failed speed readiness remains a failed experiment, not a simulation bug.

## Stop rules and next decision

If identity, trace, count or lifetime checks fail, retain evidence and stop the
matrix. If speed readiness fails, stop after the prescribed matrix and report
the result. Do not bundle another change, loosen a gate, promote the prototype
or attempt full qualification. The next discussion must distinguish remaining
native integration work from control/replay work before considering a native
control ABI. Process safety alone is not a throughput result.

If the probe passes, propose a separate production process-ownership design.
It must preserve backend-neutral interfaces, define the whole-job deadline and
publication protocol, bind execution evidence, and measure worker and supervisor
memory without hiding work from the existing nominal ceiling. Production
packaging, timeout/cancellation tests, RC feedback and discontinuity/state
qualification precede the unchanged six-run CP-PLL gate. Full CDR precision and
correlation remain separate work.

User approval of this written document permits an implementation plan for the
diagnostic only. Execution starts after that plan is reviewed and its execution
method selected. No production code is authorized by this document.
