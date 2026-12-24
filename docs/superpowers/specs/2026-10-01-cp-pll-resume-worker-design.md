# CP-PLL reusable resume worker design

**Status:** Proposed for written-spec review. The user approved preparing this
specification, not implementation. No reusable worker is implemented yet.

## Goal and requirements

Reduce repeated synchronous-resume thread creation without changing successful
simulation semantics. Establish the speed benefit before implementing the full
worker lifecycle. The final success criterion remains the existing frozen
CP-PLL qualification, not a thread microbenchmark or a shortened simulation.

Requirements come from `docs/COSIM_PROTOCOL.md`, the streaming and native
ownership contracts in `docs/ARCHITECTURE.md`, ADR-013/016 and the accepted
discontinuity design, and `benchmarks/cp_pll/closed_loop_policy.json`.

Preserve exact rational arrival times, binary64 values, every streamed
observation, A2D crossings, sampled-real snapshots, D2A settling and
discontinuity notifications, callback ownership, native stop conditions, and
command-history release ordering. Preserve frontend eligibility, source spans,
IR schemas, solver settings, reference data, and all numeric tolerances.

The frozen gate remains two nominal 10 ps runs and one refined 2 ps run per
Docker/Podman launcher, each at 40 us with the 1800 s CLI budget and the nominal
512 MiB parent RSS ceiling. The outer 2400 s container allowance does not
increase the simulation budget. Full CDR qualification is a subsequent task.

## Evidence and alternatives

The stable bounded repair is `61cac28b4e96af86469323955af8f314d7c49e71`.
Its clean gate failed both first nominal runs at 1800 s, reaching
36.837178659 us in Docker and 34.223351288 us in Podman. Native lifecycle and
storage tests passed. A retained older runtime also exceeded the same budget
on this host. These observations do not establish a source-level performance
regression or reproduce the historical accepted host performance.

The short diagnostic made 10,158 resumes in 500 ns. The current adapter creates
one Python thread per resume. A single worker can remove repeated startup and
teardown, but synchronization, solver work, callbacks, and serialization remain.
The benefit is unproven, particularly for 2 ps execution. Interpreter-wide
profile and join cumulative times must not be added as independent costs.
See `docs/acceptance/cp-pll-throughput.md` for measurements and provenance.

Three approaches were considered:

- A dedicated adapter worker has a small normal execution interface and makes
  ownership explicit. This is the selected candidate, subject to measurement.
- A generic executor hides shutdown and outstanding-call ownership behind a
  larger interface. It offers no required functionality over one dedicated
  worker and is excluded.
- Native observation batching can remove more callback boundaries, but changes
  the ABI, capabilities, build provenance, and observation transfer contract.
  It is a separate design if this candidate is inadequate.

## Stage 1: diagnostic feasibility gate

Use throwaway subprocess-isolated instrumentation against the stable bounded
repair and the same pinned native libraries. The overlay is diagnostic only,
stays in the ignored task workspace, records its own code digest, and is never
committed as production runtime code or presented as clean-image acceptance.

The probe reuses one thread to execute synchronous `command("resume")` calls
serially. It returns a result only after that call and its callbacks return.
Caller-side stop setup, command-history release, and sample consumption remain
as in the baseline. An external 120 s diagnostic supervisor bounds each child
process. If a child cannot complete a native request, the supervisor terminates
the child; the overlay must not raise into the old adapter cleanup while that
request is still active. Thus the probe does not pretend to validate production
timeout behavior.

Measure 100 ns for characterization, then three paired 500 ns trials for each
of 10 ps and 2 ps, alternating baseline/candidate order in fresh subprocesses.
Retain original sources, policy, numerical controls and deck settings; shorten
only the diagnostic CLI horizon, and set the matching refined deck/bridge step
for 2 ps. Do not overlap these measurements with owned builds, regression tests,
or other simulations. Record host load and quotas, Python/native identities,
wall and user/system CPU time, parent RSS, resume/data callback counts, and
actual worker creation. Compare all five traces byte-for-byte separately for
each step: voltages, assignments, sampled voltages, events, and synchronization.
Normal native calls must finish before probe shutdown and native close.

The readiness criterion is fixed before implementation: the candidate must
preserve all five traces and native resume/data callback counts, use one resume
worker, have a lower median wall
time than the paired baseline for both steps, and have median 500 ns wall time
at or below 22.5 s for both steps. The nominal 22.5 s diagnostic threshold is
retained; this design applies the same conservative proportional threshold to
refinement. It includes setup overhead and may reject an otherwise useful
optimization. It is not a qualification criterion or a guarantee of later
throughput. Do not relax it to make this experiment pass.

If this gate fails, stop before production worker implementation. Record the
result and discuss another architecture; do not add unapproved optimizations
or claim that CP-PLL is fixed. A passed probe permits the production work below
under the subsequently approved implementation plan.

## Stage 2: production components and successful flow

Add a private ngspice backend helper, `resume_worker.py`, responsible only for
one primary worker, one request slot, completion signaling, and native cleanup
ownership. It is not a generic pool and has no public configuration switch.

The adapter retains responsibility for validation, D2A values and notification,
stop installation, exact time normalization, coherent samples, and publication
readiness. Start the primary worker lazily when the first resume or native
cleanup task is needed. A verification failure before library creation starts
no worker. Cleanup after initialization failure may start a cleanup-only worker;
it may never accept a resume request.

Each request has a monotonically increasing identifier and distinct result or
exception storage. At most one request may be outstanding. A completion signal
belongs to a request, not to the lifetime of the reusable thread. An idle live
thread is not an unfinished simulation and cannot be tested with `is_alive()`
as the request-completion predicate.

Successful advance follows this order:

1. Reserve the complete adapter advance operation and verify active state.
2. Apply the existing final-source comparison and discontinuity notification;
   install exactly the existing native stops and active rational sync limit.
3. Submit one resume request to the worker.
4. The worker executes synchronous `command("resume")`, including the shared
   wrapper's post-call callback-error inspection, then publishes that request's
   result and waits for caller acknowledgment.
5. The caller checks cancellation and the matching result, clears command
   history only after successful native return, consumes samples, performs the
   existing endpoint normalization, and captures the accepted arrival.
6. The caller acknowledges the complete advance in a `finally` path. Only then
   may another request or cleanup task use the native library.

Hold the advance reservation through sample consumption and arrival capture,
not just native return. Reject overlapping advance and state-changing D2A or
reevaluation operations explicitly without modifying the running request.
Concurrent initialization is unsupported. A close request may cancel an active
advance, but cannot race a foreground call or caller-side history operation
with native quit. Keep lifecycle coordination separate from callback locks;
never hold a callback-required lock during native calls, waits, or joins.

## State and ownership

Adapter terminal state is an irreversible latch, separate from worker state.
The worker uses the following externally testable lifecycle boundaries:

| State | Required behavior |
| --- | --- |
| Not started | No resume thread exists; validated setup may proceed. |
| Ready | Accept one request only while the adapter permits advance. |
| Running | Keep library, callbacks, providers, and request state alive. |
| Result ready | Native call has returned; wait for full caller acknowledgment. |
| Closing | Reject new work and wait for foreground/caller ownership to end. |
| Cleanup pending | A native operation remains active; retain ownership and report incomplete close. |
| Cleanup failed | Native close returned an error; retain ownership and report failure. |
| Closed | Native close succeeded and the primary worker has terminated. |

Once a worker exists, it is the single native-quit owner. Normal close queues
cleanup, waits for native close and worker termination, and returns success only
after both. Repeated successful close is a no-op. A native-close failure is not
converted into `_closed = True` and is not retried automatically.

Use a private process-local quarantine of strong ownership references for
pending or failed cleanup. It retains the library, C callback objects, providers,
adapter callback targets, and outstanding request state even if the caller drops
the adapter. It is lifecycle ownership, not a numeric cache. Remove the entry
only after successful native cleanup; the worker's own strong references remain
valid until its final return. A failed native quit remains quarantined until
process exit. Add explicit process-wide admission for one active shared native
session: acquire ownership before `ngSpice_Init` and release it only after
confirmed native cleanup. The current wrapper has no such admission guard.
Reject a second session before native reinitialization, including when cleanup
is quarantined. Constructor failure before native initialization releases the
reservation; failure after native initialization requires bounded cleanup or
quarantine with a diagnostic. Both `load()` and direct wrapper construction
must respect admission. Independent concurrent native sessions in one process
are unsupported and fail clearly.

Keep native resource release separate from diagnostic success. Inspect errors
from callbacks invoked during native quit as well as during resume. A proven
native close followed by a callback diagnostic may release native ownership,
but still fails the close operation and prevents successful publication. Expose
a read-only `native_closed` shared-wrapper property for this distinction;
`close()` keeps its existing no-value success return. Do not infer resource
release from an exception message.

## Timeout, cancellation, and stream cleanup

Compute the resume deadline from `time.monotonic()` before worker startup and
submission, using the existing `wall_timeout_seconds`. Every wait uses remaining
time against that same deadline; unrelated notifications or startup cannot
reset it. The external 1800 s CLI monitor remains independent and unchanged.

If the request misses its deadline, latch terminal state, cancel a not-yet-started
request, and mark an active request aborted. Late success can never become an
accepted arrival or revive the adapter. Retain active source values and sync
limit until the outstanding native call returns; failure cleanup must not
change state still read by that call.

For this synchronous foreground path, do not issue concurrent `bg_halt`, stop,
history-clear, or quit commands as a cancellation shortcut. A Python thread
cannot establish that an unreturned native call is stopped. Cancellation is
logical until the call returns; the existing forced stop remains installed.
Background-run cancellation inside the shared wrapper remains unchanged.

Allow one 1 s cleanup grace after timeout. Automatic cleanup paths share that
deadline rather than extending it repeatedly. If the request still has not
returned, report the primary timeout and `cleanup pending` and keep the native
owner quarantined. The worker performs deferred native close after return and
caller acknowledgment. Subsequent close calls may reap a completed deferred
cleanup or report the stored pending/failed state; they do not reset the timeout,
grant new simulation time, or repeat a failed quit. Ordinary successful close
has its own 1 s cleanup deadline. These are bounded native waits, not hard
real-time guarantees about OS scheduling or filesystem I/O.

Distinguish orderly close from abort. Orderly idle close rejects new public work
but retains the baseline's native close messages and callback records until
native quit returns; it detaches streams only after that barrier. Abort latches
terminal state immediately. Data, initialization, and message callbacks must
then suppress new stream writes. Fence already-entered sink writes before
detaching observation/message sinks, then abort streams. Delayed callbacks must
not append to detached or aborted sinks. Retain callable/native ownership until
the native return barrier; detaching streams does not release callback objects
or providers.

`project_commands` must propagate close failure before successful publication.
Its failure cleanup must abort every sink and remove the private stage even if
adapter close reports pending or failed cleanup. Preserve the primary simulation
error and include secondary cleanup diagnostics rather than replacing the
primary error. No completed output or manifest is published after timeout,
cancellation, worker failure, or unsuccessful close.

An uninterruptible native call or failed native quit cannot be reclaimed safely
inside the same process under this design. Report this limitation explicitly.
The CLI supervisor can terminate the process; programmatic users need process
isolation for hard termination. Daemon status permits process exit but is not
evidence of successful cleanup.

## Scope and tests

Expected production scope:

- `backends/ngspice/resume_worker.py` and `cosim_adapter.py`: private worker,
  request/advance guards, callbacks, deadlines, and cleanup barriers.
- `backends/ngspice/shared.py`: session admission, construction-failure ownership,
  explicit native-close outcome, and post-quit callback diagnostics; preserve
  background launch/stop checks and the C ABI.
- `project_commands.py`: failure-preserving close/stream cleanup and publication.
- Backend worker/adapter/shared and project CLI tests, with explicit fixture
  teardown; native discontinuity lifecycle probe and container test extension.
- `ARCHITECTURE.md`, `COSIM_PROTOCOL.md`, and the throughput acceptance record.

Keep shared native ABI, patches, capabilities, source-provider semantics,
coordinator ordering, and compiler semantics unchanged. A need to alter these
boundaries requires another design review; there is no silent fallback path.

Write failing behavioral tests before production code. Required cases include:

- Repeated resumes retain the same `Thread` object, maximum native concurrency
  is one, and each request releases history only after its return. Do not use
  thread identifiers alone because the OS may reuse them.
- Completion of all callbacks precedes request completion. A previous request's
  result, spurious notification, or late success cannot satisfy a later wait.
- Exact forced endpoints, neighboring doubles, A2D crossings, complete streams,
  sampled-real holds, and D2A discontinuity order are unchanged.
- Deterministic event-controlled timeout before start and during a blocked
  foreground callback; no concurrent halt/quit/history call, no premature
  arrival, explicit pending cleanup, and successful deferred cleanup after
  release. Always release controllable blocks and join healthy workers.
- Close before advance, initialization failure, idle close, active cancellation,
  repeated close, startup failure, native/callback/history errors, and worker
  `BaseException` handling. Waiters must not be stranded.
- Strong callback/provider ownership survives GC while native work is active;
  late data/messages cannot write aborted streams. Test irreversible native
  quit failures in supervised subprocesses so quarantines do not leak into the
  main test process.
- A second native session cannot reinitialize an active or quarantined library.
  Successful close permits same-process reload; pre-init construction failure
  releases admission, while failed post-init cleanup keeps ownership. A close
  callback error still blocks publication even if `native_closed` is true.
- Project timeout and close failure preserve the primary diagnostic, abort all
  streams, remove staging, and never replace or publish an output directory.
- Real pinned native blocked-foreground timeout, release, deferred close, and
  same-process reload after successful close in both launchers. Existing native
  background lifecycle, RC/phase, and save-none/history restoration probes remain.

Run focused tests, practical host regression, independent review, and mandatory
native lifecycle/storage tests. Repeat the successful Stage 1 trace/performance
comparisons against production code before the expensive frozen gate. Run the
unchanged six-execution CP-PLL gate from clean committed images only after the
candidate preserves semantics and the measured readiness criterion still holds.

## Definition of done and handoff

CP-PLL is fixed only when both launchers complete all nominal/refined runs under
the frozen budgets and pass lock/reference correlation, nominal repeat hashes,
nominal/refined comparisons, and cross-launcher canonical equality. Unit tests,
worker reuse, or a passed feasibility probe do not establish that result.

Retain failed evidence and report incomplete work explicitly. Do not modify
goldens, tolerances, horizon, timestep, or timeout to obtain a pass. Do not merge
a candidate that remains unqualified.

After written-spec approval, prepare a separate implementation plan covering
the feasibility stop gate first, then production lifecycle, regression, review,
and qualification. Present that plan for review and execution-method selection
before implementation. This specification does not authorize skipping those
handoffs.
