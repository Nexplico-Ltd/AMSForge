# Supervised Mixed-Project Execution and ngspice Thread Policy

**Status:** Approved by the user on 2026-10-03 for implementation planning.
No implementation or physical qualification is implied.

## Goal and evidence

Make mixed-project simulation safe under a foreground native stall and capable
of using calling-thread `resume` without the unintended eight-thread ngspice
OpenMP configuration. The immediate qualification target is the adapted,
noise-free CP-PLL compatibility loop; the same mixed-project path also runs
the frozen CDR. Preserve source, bridge, exact-time, accepted-sample,
discontinuity, solver, observation, and reference semantics.

The [2026-10-03 thread attribution](../../acceptance/cp-pll-throughput.md#openmp-thread-attribution-on-a-four-core-host-2026-10-03)
showed that the pinned base `spinit` sets `num_threads=8`. Circuit setup calls
`omp_set_num_threads` on the calling thread. A direct resume therefore used
an eight-thread OpenMP configuration despite `OMP_NUM_THREADS=1`. An isolated
`set num_threads=1` after shared-library initialization and before circuit
setup removed the extra active threads in a 100 ns diagnostic while preserving
five trace streams at 10 ps and 2 ps. These single short runs are causal
diagnostics, not throughput or 40 us qualification. The previous 2026-10-02
cache/batch overlay and raw evidence are absent on the new four-core host.

The current project path, `project_commands.run_project_simulation`, owns one
process, creates a private staging directory, and publishes it after the
coordinator returns. `NgspiceAnalogAdapter` creates and joins a Python thread
for every synchronous resume. Its timeout path may call native halt and close
while the resume thread is still active. The CP-PLL container test adds an
external whole-CLI watchdog; it cannot make the public host CLI's native
lifetime safe. ADR-011, ADR-013, ADR-016 and ADR-022 keep ngspice-specific
control behind the backend boundary and require the dedicated native
capabilities. No new native ABI or frontend/AMS-IR behavior is proposed.

## Alternatives and decision

| Approach | Benefit | Cost and disposition |
| --- | --- | --- |
| Parent supervises a complete mixed-project worker; worker runs ngspice on its calling thread with one explicit OpenMP thread | Removes per-resume Python thread handoff and makes timeout termination process-scoped | Selected. Requires an internal job protocol and parent-owned publication. |
| Retain the resume thread and set `num_threads=1` | Makes native thread policy explicit | Leaves the measured handoff cost and unsafe foreground timeout path; useful fallback only. |
| Add a new native advance/control ABI | Could reduce parsing and native control overhead | Unjustified until the supervised, one-thread path is measured and qualified. |

The selected path covers **mixed project `simulate` only**. Event-only project
execution remains in process. The legacy single-source mixed command and
programmatic adapter retain their existing implementation and are not claimed
safe by this change. A later separate design can reuse the supervisor for
those entry points. The worker must not expose a new public CLI option to
choose unsafe direct resume.

## Ownership and data flow

1. The public mixed-project command validates the output destination, loads
   the project with `load_project`, captures all source bytes and logical
   source paths, and captures bridge, testbench, numerical-policy and optional
   solver-profile bytes once. It performs the existing semantic and deck
   eligibility checks before launching a worker. No unsupported construct is
   translated or accepted during this step.
2. The parent creates a private directory under the output parent and writes
   an internal versioned job descriptor plus content-addressed input files.
   The descriptor binds each input digest, original diagnostic path, top,
   horizon, requested output, worker mode and a random job nonce. The worker
   validates every byte digest before constructing `ProjectInput` from the
   captured bytes and original logical paths; it never rereads user files.
   Original paths remain in source spans, IR origins and diagnostics.
3. The parent starts one child in a new process session. The child owns
   OpenVAF, ngspice, the DES coordinator, bridges, callback and trace state,
   and all per-arrival work. There is no IPC at synchronization arrivals.
   The child writes a complete run under `private/result` using the existing
   staging and trace-finalization rules, and writes a separate terminal
   worker record with hashes of every result file only after native close and
   all trace files finish.
4. The parent accepts a result only after the child exits zero, all descendants
   have exited, the deadline has not expired, the worker record matches the
   nonce and input digests, and the result manifest/artifacts pass structural
   and provenance checks. It atomically publishes `private/result` to the
   original new destination with the existing no-replace rename. The parent
   removes its remaining private files after success or failure. A failed,
   killed, timed-out, incomplete or malformed worker never publishes a final
   destination.

The internal descriptor is not a source language or public IR schema. It
contains no executable command strings from user files. The worker executable
is selected from the installed package, with a fixed argument form. The
parent passes file descriptors and paths as separate process arguments, never
through a shell. The child cannot select the final output path.

## Native thread and resume contract

The supervised worker calls `set num_threads=1` through the ngspice shared API
after initialization and before OSDI load or circuit setup. It captures the
native `set` response and requires exactly one `num_threads` value equal to
`1`; the pinned library returned `stdout num_threads\t1` in a direct readback
check. A nonzero command status, callback error or failed readback fails the
job.
The setting is explicit because `OMP_NUM_THREADS` is only an initial OpenMP
value and the pinned `spinit` sets ngspice's own `num_threads=8`. The backend
records `ngspice_thread_policy` with schema version, requested count `1`,
command, observed readback, setup phase, and native library SHA-256. It records
the environmental `OMP_NUM_THREADS` separately and does not claim that this
value alone controls native execution. Optional sampled thread counts are diagnostic, not proof
of the configured value.

Only inside this supervised worker does `_resume_until_stopped` execute the
synchronous `resume` command on the calling thread. It releases frontend
command history only after normal return, then consumes rows and accepts the
arrival in the current order. A callback or command error is terminal and
skips history release if the native command did not return normally. Existing
exact rational endpoint handling, D2A batching, source-discontinuity
notification, accepted-row locks and trace serialization remain unchanged.
No other thread enters native halt, quit or cleanup while a foreground call
is active. Direct resume in a non-supervised adapter is rejected.

## Deadline, cancellation and descendants

The existing positive `wall_timeout_seconds` in the bridge configuration is
the whole mixed-project job budget, measured with a monotonic clock from the
start of the public command's input capture through final publication. The
previous per-resume interpretation remains only for unsupervised legacy
adapter calls. The parent reserves the last `min(5 seconds, 10% of budget)`
for termination, reaping and publication. It starts cancellation when the
remaining time reaches that reserve; a completed worker can still publish
before the absolute deadline after validation. A terminal result at or after
the deadline fails even if the child exited zero. The final no-replace rename
is the publication decision point and is preceded by a fresh deadline check.

On timeout, cancellation, worker failure, malformed output or parent SIGINT /
SIGTERM, the parent signals the worker process group, waits a bounded grace
interval within the remaining budget, then sends SIGKILL if necessary and
reaps the direct child. OpenVAF and other descendants inherit that process
group; a surviving group member is a failed job, not a publishable result.
Only after termination/reaping may the parent remove its private directory.
The parent never asks an active worker to call native halt or close. A parent
SIGKILL or kernel crash cannot be handled in process; container launchers
remain the outer isolation boundary and such termination cannot publish a
completed result.

The CP-PLL acceptance budget remains 40 us and 1800 s. A cleanup reserve
causes an unfinished job to fail before 1800 s; it does not extend the
acceptance wall limit. The host's four-core performance cannot be compared
directly with the previous host's 22.5 s short-probe threshold. That threshold
is neither changed nor reused as a new-host qualification claim.

## Result and resource validation

The parent requires exactly one terminal worker record with the job nonce,
zero exit, complete manifest status, expected project/bridge/deck/policy and
solver-profile digests, horizon, native library digest/capabilities, and
thread-policy/supervision blocks. Required model, trace, observation and
manifest files must be regular files beneath `private/result`; symlinks,
missing or incomplete files, mismatched hashes, stale worker records and
unexpected result paths fail closed. For CDR, existing original-input
evidence and solver/observation verification remain required. Offline
verification must validate any present thread and supervision blocks and
retain them in the report; absence in legacy runs is explicitly unrecorded.

The parent samples its own and the worker/descendants' resident memory and
CPU throughout the job. It records separate parent, worker and combined
concurrent peaks in the run evidence. The nominal CP-PLL 512 MiB ceiling
applies to the **combined** parent plus worker/descendant RSS peak, a stricter
check than inspecting the now-small supervisor alone. The existing parent
RSS field remains visible for continuity, but it cannot by itself pass this
gate. Preserve cgroup peak and CPU quota/throttling evidence where available;
do not treat shared-library mappings or the worker process as free resources.

## Tests and acceptance sequence

The implementation plan must put tests before product code:

- Captured bytes and original source paths survive worker transfer; tampered,
  missing and reordered inputs fail before native execution. Unsupported
  constructs retain source-located diagnostics.
- A fake native foreground call that never returns is killed as a process.
  No concurrent native halt/close/history-clear occurs. Verify descendant
  SIGTERM resistance, SIGKILL escalation, reaping, parent cancellation, and
  a child completing exactly at the deadline.
- Publication tests cover zero exit, nonzero exit, malformed/missing record,
  partial manifest, corrupt trace, symlink, concurrent destination creation,
  deadline race, and process-tree residue. No failed case publishes.
- Backend tests verify the one-thread command precedes circuit setup, a
  command failure stops the job, direct resume has calling-thread identity,
  and command/history/row/close ordering is preserved. Ordinary adapters
  retain their current safe-thread behavior.
- RC feedback and phase/discontinuity physical tests compare accepted rows,
  exact timestamps, D2A notifications and trace hashes with the existing
  implementation. Short CP-PLL 10 ps/2 ps and CDR runs compare all relevant
  trace streams, native counts and provenance before any speed claim.
- A clean committed image runs focused tests, the broad host suite, and
  Docker/Podman system tests. The unchanged CP-PLL gate requires two 10 ps
  nominal and one 2 ps convergence 40 us run per launcher, each within
  1800 s, the nominal combined 512 MiB budget, frozen correlation, lock and
  deterministic-trace checks. The full CDR execution, six-family correlation
  and v0.4 PRD acceptance remain separate; this design cannot waive existing
  CDR Vctrl failures.

No historical raw probe is replaced. A new-host short trial can establish a
paired local change, but cannot by itself qualify the production path. If
the slower host cannot meet the unchanged physical gate, retain the failure
and report the host resource limit rather than changing reference data,
numerical tolerances, maximum step, horizons or budgets.
