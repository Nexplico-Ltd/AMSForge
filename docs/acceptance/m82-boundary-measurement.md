# M8.2 Step 0 Boundary Measurement Record

Date: 2026-12-19. Verdict: **PROCEED** under the frozen gate, with the limits below.

Design: [boundary measurement gate](../superpowers/specs/2026-12-19-m82-boundary-measurement-gate-design.md).
Plan: [implementation plan](../superpowers/plans/2026-12-19-m82-boundary-measurement-gate.md).

## What was measured

The standalone Rust/ngspice worker (ADR-036) attributes simulation-loop wall time to
non-overlapping categories by self-time accounting (`native/cosim-worker/src/boundary.rs`).
The loop starts after `adapter.initialize()` returns. Diagnostics are enabled only by
`AMSFORGE_BOUNDARY_TIMING_FILE`. Gate: `halt_resume + callback` is at least 0.30 of loop
time on the RC feedback workload (median of trials), frozen in
`scripts/performance/m82_boundary_analysis.py` in commit `37a85d2`, before any measurement.

## Evidence and identity

- Raw data (git-ignored, local): `artifacts/m82-boundary-20261219/m82-boundary.json`,
  SHA-256 `4c41bba3f7f052f36673818ecc895343ede65c109da34629e4c22adbd0c8dd33`. Every trial is retained, with quartiles.
- Revision `5a6abb9` (clean), run once on 2026-12-19; 5 on/off pairs per scenario plus one
  discarded warmup; all 44 timed trials completed and passed the independent semantic checks.
- Nix profile `amsforge-nix`, ngspice shared library SHA-256
  `c9b680452e3554132c20cead71480344297ede3e918d2cd51c99c2b1ed573f01`, Intel Core i3-9100F.
  The installed worker was rebuilt from this source with
  `scripts.release.build_cosim_worker` (not a full `nix-setup-rust`).
- Host not exclusive; no cold-cache guarantee.

## Results (medians; Q1-Q3 in the raw file)

| Scenario | Advance calls | Loop time | Boundary share (lower) | + other (upper) | Event runtime | Solver | Loop / end-to-end |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| m82-rc-feedback (gate) | 423 | 306 ms | **0.317** | 0.321 | 0.530 | 0.149 | 0.120 |
| m82-rc-delay-1000 | 4016 | 2207 ms | 0.217 | 0.222 | 0.682 | 0.096 | 0.353 |
| m82-rc-delay-100000 | 64 | 123 ms | 0.616 | 0.618 | 0.131 | 0.252 | 0.055 |
| m82-rc-horizon-2000000 | 207 | 157 ms | 0.321 | 0.325 | 0.526 | 0.151 | 0.070 |

Gate workload detail: callbacks 89.0 ms over 28,728 calls (68 per advance), halt/resume
8.0 ms over 870 calls, solver 45.5 ms, event runtime 162.4 ms. Both bounds exceed 0.30
(0.317 and 0.321), so the verdict does not depend on how `other` is attributed.
Boundary time is **3.8%** of end-to-end wall time on the gate workload.

Overhead check: accepted in every scenario (largest median shift 0.020 s against a
tolerance of 0.048 s). It compares end-to-end CLI wall time, which includes compilation.
Across scenarios, median loop time against advance count fits intercept 72.4 ms and slope
0.53 ms per advance for all categories combined; that is not a boundary-only cost.

## Limits that bound any decision from this record

- The gate passes by 1.7 points on one workload and **fails on the densest one**
  (delay-1000: 0.217). The boundary share falls as event density rises because event
  runtime grows faster than boundary time.
- On the gate workload the simulation loop is only 12% of end-to-end wall time, so even
  eliminating all boundary time would save at most 3.8% end-to-end and 31.7% of loop time.
- Callback time dominates the boundary (about 92% of it). It includes the worker's own
  observation and recording work done inside ngspice callbacks, which a native model might
  still have to perform; this measurement does not separate callback overhead from that work.
- `solver` includes ngspice's fixed per-resume cost. Event runtime includes output writing.
- One host, one run, one pinned toolchain; five trials per cell.
- The semantic M5.1 blockers (ADC threshold and hysteresis, UNKNOWN, DFF assignment identity,
  same-time and NBA ordering) are unchanged; this measurement does not address them.

## Addendum: callback time by kind (2026-12-19)

Reports schema 1.1 add `callback_kinds`, which splits callback self-time by ngspice callback
(`native/cosim-worker/src/ngspice/callbacks.rs`). A second run of the same runner and fixed
scenarios, 5 on/off pairs each, 0 failures, raw data
`artifacts/m82-callback-kinds-20261219/m82-boundary.json` (SHA-256 `fe213b64d30ee41595820f18305cb659e0fbc623d7b3305d6a8f19a77188175e`, git-ignored).
In this run the gate workload's callback share alone is 0.294 of loop time; run-to-run
variation of the boundary share is about two points, so the 30% gate verdict is sensitive to it.

Gate workload (m82-rc-feedback), medians:

| Callback | Calls | Time | Per call | Share of loop | Share of callback time |
| --- | ---: | ---: | ---: | ---: | ---: |
| `send_data` (per accepted time point) | 5,303 | 83.0 ms | 15.7 us | 0.267 | 0.91 |
| `voltage` (D2A external source) | 10,665 | 3.0 ms | 0.28 us | 0.010 | 0.03 |
| `message` | 1,702 | 2.8 ms | 1.6 us | 0.009 | 0.03 |
| `sync` | 10,633 | 1.4 ms | 0.13 us | 0.004 | 0.01 |
| `init_data` | 423 | 0.8 ms | 1.9 us | 0.003 | 0.01 |

The other three scenarios agree: `send_data` is 88-95% of callback time and `voltage`
is 3%.

Interpretation: the D2A source callback that a native source model (scope A) would
replace is about 1% of loop time (3 ms of 310 ms), well below any credible benefit. The
cost is in `send_data`, which is the worker's own per-step processing (vector copy,
name normalization, monitor and observation handling). That is Rust work in the worker,
not a context switch, and its per-call cost is 55 times that of the source callback.
This addendum does not profile `send_data` internally.

## Addendum: where `send_data` time goes (2026-12-19)

Method: temporary nested spans inside `send_data`, the adapter's observer and the output
observer, run on a throwaway branch that was discarded and is not part of the repository
(keeping any of it is a new request). Gate workload `m82-rc-feedback`, 5 diagnostics trials,
median per category; loop time was 322 ms with the spans (310 ms without, so the spans add
about 4%). Two runs of different span depths agree. `perf` could not be used: this host
sets `kernel.perf_event_paranoid=4`.

| Phase (per accepted time point, 5,303 calls) | Time | Per call | Share of loop |
| --- | ---: | ---: | ---: |
| Probe recording (`recording.analog`) | 41.3 ms | 7.8 us | 0.128 |
| `voltages.ndjson` row write | 13.4 ms | 2.5 us | 0.042 |
| Vector copy and name normalization | 8.1 ms | 1.5 us | 0.025 |
| Exact-time and hex conversion | 7.3 ms | 1.4 us | 0.023 |
| Monitor evaluation (`monitors.accept`) | 4.9 ms | 0.9 us | 0.015 |
| `send_data` residual (validation, setup) | 4.5 ms | 0.8 us | 0.014 |
| Observation clones (adapter and output) | 4.2 ms | 0.8 us | 0.013 |

Findings:

- About two thirds of `send_data` time is the worker writing the outputs the run was asked
  to produce: the probe recording and the voltages file. The workload enables one probe
  recording, so that share depends on the configuration.
- Monitor evaluation, the only part tied to co-simulation semantics, is 1.5% of loop time.
- Nothing here is ngspice boundary cost. The remaining sources of speed-up are optimizing
  the recording and voltages writers, or recording fewer observations, each worth at most
  about 17% of loop time and about 2% of end-to-end time on this workload.
- The 2.2 s outside the simulation loop is still unattributed.

## Addendum: where the end-to-end time outside the loop goes (2026-12-19)

Workload `m82-rc-feedback`, diagnostics off, native Rust worker, CLI `simulate`. Nothing in
the repository was changed for this measurement; it used file timestamps from the retained
trial directories, one `strace -f --seccomp-bpf` run limited to `execve`, `exit_group`,
`mkdir`, `rename`, `fsync` and `fdatasync` (so most syscalls are not stopped), and one
`cProfile` run of the parent process. `perf` is unavailable on this host.

End-to-end wall time is a median of 2.54 s over 5 trials. Timeline of one untraced trial
(`1-off`, from file birth and modification times), cross-checked against the traced run:

| Phase | Time | Share | What runs |
| --- | ---: | ---: | --- |
| Before the worker writes its first result file | 1.02 s | 41% | Python parent: start-up, imports, parse, elaboration, IR validation, partitioning, probe capability setup, bundle write, worker launch |
| Worker run to end of loop | 0.55 s | 22% | Result artifacts, OpenVAF (0.05 s), initialization, the 0.31 s loop |
| After the loop ends until the manifest is final | 0.91 s | 36% | Worker finalization, then the parent validating and publishing the worker result |

So about 1.9 s (75%) of the 2.5 s is Python parent work, and the simulation loop is 12%. The
traced run showed the same shape (1.06 s before the worker starts, 0.84 s after it exits).
It also measured OpenVAF at about 0.4 s there against 0.05 s untraced, so the traced run's
absolute times in the worker are not reliable; only the ordering is.

Parent profile (cumulative seconds under `cProfile`, which roughly doubles the wall time,
so treat these as relative sizes only):

| Parent activity | Profiled time | Note |
| --- | ---: | --- |
| `validate_worker_result` (re-reads the worker's outputs) | 1.73 s | independent verification; includes 0.89 s reading probe recordings |
| IR validation (`validate_ir`, 58 calls) | 1.30 s | the same IR is validated at several stages |
| Parser construction (`Lark.__init__`, 2 calls) | 1.04 s | the grammar parser is rebuilt every process |
| `prepare_mixed` | 1.21 s | contains partitioning (0.94 s) and part of the validation above |
| `elaborate_project` | 0.68 s | |
| Resource-sampling thread (`_process_stats`, about 10,000 calls) | 2.33 s | runs concurrently and competes for the interpreter lock |

Limits: one workload, one host, a single traced run, and a profiler that distorts absolute
time. The profile does not partition the 1.9 s exactly, because some activities nest or run
on another thread.

Consequences for choosing speed work: the largest opportunity is the parent's Python work,
not the ngspice boundary, the worker's output writing, or OpenVAF. Candidates that do not
change semantics are caching the parser construction, validating the IR once per process
instead of at each stage, and lowering the sampling thread's cost. The post-worker
verification must keep its independence, so it can be made cheaper but not removed.

## Addendum: measured gain from parser memoization (2026-12-19)

Change: `amsforge.frontend.parser._parser` builds the LALR parser once per start rule per
process (merge `4c7e7b5`). Before it, every `_parse_syntax` call rebuilt it (0.20 s each,
twice per run).

Method: gate workload `m82-rc-feedback`, diagnostics off, the same prepared inputs for both
arms, native Rust worker, CLI `simulate`. The old arm ran the source tree extracted with
`git archive a7e9fb7`, the new arm the current tree; 10 alternating pairs after one
discarded warmup per arm, each trial passing the independent semantic checks.

| Arm | Median | Q1-Q3 | Min-max |
| --- | ---: | ---: | ---: |
| Before (`a7e9fb7`) | 2.543 s | 2.535-2.545 | 2.530-2.550 |
| After (`4c7e7b5`) | 2.350 s | 2.339-2.359 | 2.332-2.366 |

Paired difference: median and mean 0.192 s (7.6% of end-to-end time), positive in 10 of 10
pairs. This matches the 0.20 s single-build cost. One host, one workload; the saving per
process is fixed, so it is a larger share of shorter runs. The remaining parser cost is the
first build in each process.

## Addendum: measured gain from partition memoization (2026-12-19)

Finding: `partition_mixed_ir` ran 14 times per run on only 2 distinct module objects, about
25 ms each (0.355 s), re-validating the module and a freshly built event view every time.
The IR dataclasses and `MixedPartitions` are frozen and slotted with no mutable fields, so
the result is a pure function of the module object.

Change: `partition_mixed_ir` reuses the result for the same module object through a small
bounded cache (8 entries, strong references, failures never cached), and
`clear_partition_cache()` releases it. `_run_project_simulation_supervised` calls it right
after dropping the parent's parsed design, because a supervised worker must not run while
the parent still holds the IR. The first merge omitted that release and broke
`tests/integration/test_project_supervised_route.py`; the full suite found it, and the fix
adds a test that the cache keeps a module alive only until cleared.

Method as for the parser addendum: gate workload, diagnostics off, same prepared inputs,
10 alternating pairs after a discarded warmup per arm, every trial passing the semantic
checks. Baseline is the tree at `66967e2` (parser memoization only).

| Arm | Median | Q1-Q3 |
| --- | ---: | ---: |
| Before partition memoization | 2.362 s | 2.341-2.383 |
| After, with the cache release | 2.042 s | 2.036-2.064 |

Paired difference: median 0.306 s, mean 0.321 s, positive in 10 of 10 pairs (the first merge
without the release measured 0.297 s). Together with the parser change, the gate workload
went from 2.54 s to about 2.04 s end-to-end (about 20%).

Verification: full suite excluding CDR and container tests, 3,511 passed and 0 failed on
the fix branch. Container tests were not rerun for this change; they were run for the parser
change, where only baseline failures remained.

## Addendum: parent verification and the observation replay (2026-12-19)

Measured (gate workload, unprofiled, about 1.75 s in-process): `validate_worker_result` takes
0.39 s, plus 0.06 s for `_revalidate_native_worker`. Inside it, the parent's replay of the
6,107 recorded observations (2.2 MB) in `RecordingReader.iter_observations` takes 0.25 s
(about 40 microseconds per row). The other 0.15 s is `prepare_saved_recording` (0.05 s),
re-elaboration (0.04 s) and hashing 10 MB of result files (0.02 s). Publication is negligible.
The replay is the parent's independent check of an untrusted worker, so it cannot be skipped,
sampled or replaced by the worker's digest.

Replay split (best of 5): `json.loads` 0.034 s, `strict_document` 0.094 s, whole
`decode_observation` 0.209 s, whole `iter_observations` 0.248 s.

Attempt: a decode fast path that kept every check but removed recomputation, namely scalar
children handled inline in the `strict_document` structure walk, field-name and required-field
sets hoisted out of `decode_observation`, and a precompiled signal-id pattern. A differential
test against a frozen copy of the previous code (21 cases, including depth 128/129 and
99,999/100,000/100,001-node boundaries, duplicate keys, NaN and Infinity, invalid UTF-8) showed
identical verdicts.

Result: the replay went from 0.245 s to 0.225 s, a gain of 0.02 s (about 1% of the run). That is
below the 0.05 s threshold fixed in the design, so the source change was reverted and not
merged. A profile after the change shows no remaining hot spot: the cost is spread over many
small per-row operations (generator expressions, a fresh `JSONDecoder` per `json.loads`, the
per-field checks in `validate_observation`). A further gain would need a rewrite of the decode
path, which carries real risk for security-relevant code and a payoff of roughly 0.05 s at
best. Decision: leave verification as it is. The differential test is kept as a characterization
test of `strict_document` limits and observation decoding.

## Addendum: `prepare_mixed` and the grammar build (2026-12-19)

Measured on the gate workload, unprofiled, about 1.75 s in-process:

| Step | Time |
| --- | ---: |
| `_prepared` (parse, elaborate, build IR) | 0.27 s |
| `prepare_mixed` | 0.13 s |
| `write_prepared_bundle` | 0.044 s |

`prepare_mixed` splits into `partition_mixed_ir` 0.027 s (one uncached call that validates the same
IR about three times), `_artifacts` 0.042 s, `prepare_saved_recording` 0.04 s and `_manifest`
0.019 s. Every other step is under 1 ms. `prepare_saved_recording` also runs in the parent's
verification step by design (an independent re-derivation), so it is not redundant. A
validate-once change in partitioning could save about 0.02 s at most, so the realistic ceiling
for trimming `prepare_mixed` is 0.03 s or less (about 1.5% of the run). Decision: leave it.

The larger item is inside `_prepared`: the first Lark LALR grammar build takes 0.204 to 0.206 s
(three runs, `compilation_unit`; the `start` rule takes 0.195 s) and happens once in every
process, which is about 10% of the run. In-process memoization (already merged) cannot help it.
Persisting the parser was rejected earlier because `Lark.save()` and the standalone generator are
not byte-reproducible across processes, and Lark's own cache file is pickle in a writable
temporary directory. The remaining route would be build-time parse tables checked into the
repository and guarded by a structural-equality regeneration test; it has not been investigated.

## Addendum: shipped parser tables (2026-12-19, ADR-042)

Finding: the first Lark LALR grammar build takes 0.204 to 0.206 s in every process (about 10% of
the gate workload); loading saved tables takes 0.016 s. Saves from different processes differ in
bytes, but a spike showed all of them reduce to one canonical form (493 states, all reachable;
the lexer terminals, rules and options also agree), so equivalence can be proved structurally.

Change: committed tables for both start rules plus metadata, loaded when the format, Lark
version, grammar hash and blob hash match, otherwise built as before. Guards: a staleness test on
canonical hashes, built-versus-loaded agreement on the repository's real sources plus
truncations of each (parse trees, and for errors the class, line, column, offset, token and
expected-token sets; Lark's own error text lists expected tokens in set order, which varies
between any two processes and is never used by AMSForge diagnostics), fallback tests for a
changed grammar hash, Lark version, format, an altered or truncated or missing blob, malformed or
missing metadata, a concurrent-first-use test, and release checks on the wheel, the sdist and the
installed package.

Method as for the earlier addenda: gate workload, diagnostics off, same prepared inputs, 10
alternating pairs after a discarded warmup per arm, every trial passing the semantic checks.

| Arm | Median | Q1-Q3 |
| --- | ---: | --- |
| `main` (tables built) | 2.045 s | 2.031-2.055 |
| Branch (tables loaded) | 1.820 s | 1.813-1.829 |

Paired difference: median 0.219 s, mean 0.221 s, positive in 10 of 10 pairs. With the parser
memoization and partition memoization changes, the gate workload went from 2.54 s to about 1.82 s
end-to-end (about 28%).

## Addendum: supervision and the process-group scan (2026-12-19)

Measured on the gate workload, untraced. The supervised phase (`supervise_job`) takes 0.76 s. The
worker process lives 0.72 s, then the supervisor takes another 0.047 s to notice the exit, wait
the mandatory 20 ms for the group to stay empty, and reap. Worker timeline from result-file
modification times, relative to launch: first artifact at 0.020 s, seed artifacts done at 0.041 s,
OpenVAF finished at 0.099 s, ngspice setup plus the simulation loop done at 0.516 s (the loop
itself is 0.31 s, so ngspice setup is about 0.1 s), post-loop writes done at 0.575 s, and exit
at about 0.72 s (the last 0.15 s is result hashing, provenance and exit; its split is not yet
measured).

The supervisor polled every 10 ms and called `_group_stats` 39 times at 12.5 ms each (0.5 s of
parent CPU), because every scan read and parsed `/proc/<pid>/stat` for all 302 processes to find
the 3 or 4 in the worker's process group. That also stretched each poll period to about 22 ms.

Change: `_group_stats` asks `os.getpgid(pid)` first and reads `stat` only for members, keeping the
group and zombie recheck. One scan went from 11.55 ms to 0.57 ms. Equivalence is pinned by a
differential test against a frozen copy of the old function on a real process group (leader,
children, an unreaped zombie, a stranger group), plus injected `ProcessLookupError`,
`PermissionError` and mid-scan exits.

Method as for the earlier addenda: gate workload, same prepared inputs, 10 alternating pairs after
a discarded warmup per arm, every trial passing the semantic checks.

| Arm | Median | Q1-Q3 |
| --- | ---: | --- |
| `main` | 1.838 s | 1.823-1.840 |
| Branch | 1.773 s | 1.769-1.780 |

Paired difference: median 0.059 s, mean 0.052 s, positive in 10 of 10 pairs.

Not changed on purpose: the 10 ms poll period, the 20 ms empty-group wait (a liveness safety
margin) and deadline handling. Waking on a pidfd instead of polling would save at most about
0.01 s. The remaining worker-side time outside the loop (about 0.4 s: startup, ngspice setup,
provenance subprocesses, executable hashing, probe-recording finalization, result hashing) needs
its own measurement before any design.

## Addendum: where the native worker spends its time (2026-12-19)

Measured inside the worker with a throwaway instrumented build (timestamps at phase boundaries,
written to a file named by an environment variable; not committed), gate workload, median of 6
runs, run-to-run spread about 1 ms in most phases. The worker takes 711 ms from process start
to its last write; the parent sees 715 to 720 ms for the process.

| Phase | ms |
| --- | ---: |
| Startup and bundle read | 16.3 |
| Create result directory and write seed artifacts (20 files, each fsynced) | 15.1 |
| OpenVAF compile | 62.2 |
| ngspice open (library hash and load, capability check) | 41.1 |
| Coordinator setup | 1.7 |
| Simulation loop | 305.8 |
| Hash own executable (7.8 MB) | 31.5 |
| Build identity (zlib identity, write) | 34.5 |
| `openvaf --version` and `ngspice --version` | 21.0 |
| `outputs.finish` (flush and fsync 8 traces, recording gzip) | 114.7 |
| Manifest and recording hash | 4.7 |
| `finish` (rescan and hash all result files, terminal record) | 61.7 |

So 406 ms is outside the loop. Measured directly with `strace` limited to `fsync` and
`fdatasync`: 40 calls, about 72 ms (median 1.2 ms, worst 14 ms for the 6 MB trace). The parent
publishes with a plain atomic rename and no fsync, so the worker's fsync is what makes a published
result durable; it is a durability policy, not slack. Hashing is estimated, not measured per call:
this CPU has AVX2 but no SHA extensions, the worker's pure-Rust SHA-256 runs at about 250 MB/s
(7.8 MB in 31.5 ms) against 531 MB/s for OpenSSL on the same machine, and the worker hashes about
37 MB per run (libngspice 9.5 MB, its own executable 7.8 MB, the 10 MB of results at write and
again at the final rescan), roughly 150 ms. Whether the 41 ms for ngspice open is mostly hashing
`libngspice.so` is inferred from its size, not measured.

Two things need no policy decision and were chosen for the next change: `wait_supervised` sleeps a
fixed 10 ms between polls, so each `--version` probe takes at least 10 ms; and the executable digest
is independent of OpenVAF, which is 62 ms. An experiment running OpenVAF next to two hashing threads
slowed it from 55 ms to 58 ms.

## Addendum: prompt child polling and an overlapped executable digest (2026-12-19)

Two changes to the native worker, both without any change to artifacts, manifest content, error
categories or verification: `wait_supervised` now sleeps 1 ms doubling to the previous 10 ms cap
instead of a fixed 10 ms (every iteration still checks the supervisor pipe and the deadline), and
the SHA-256 of the worker's own executable, which only feeds the manifest, is computed on a thread
started before OpenVAF and joined where it was used before. The libngspice hash and load, fsync
policy, result hashing and the SHA-256 implementation are unchanged.

Gate workload, two workers built from the same sources before and after the change and selected
through `AMSFORGE_NATIVE_COSIM_WORKER`, 10 alternating pairs after one warm-up pair, two
independent sets:

| Set | Before median | After median | Paired median gain | Positive pairs |
| --- | ---: | ---: | ---: | ---: |
| 1 | 1.757 s | 1.725 s | 0.033 s | 9/10 |
| 2 | 1.754 s | 1.718 s | 0.039 s | 9/10 |

Set 1 had one slow outlier in the "after" arm (1.870 s), which is why its mean gain (0.018 s) is
below its median; set 2 had none (mean 0.037 s). Both medians clear the 0.03 s merge threshold set
in the design, but the gain is about 0.035 s, somewhat smaller than the roughly 0.045 s estimated from the
phase table. The split between the two changes and the reason for the shortfall were not measured
(a plausible but unverified cause is contention between OpenVAF and the hashing thread). The change was kept because it is small, local, covered by new tests, and
consistently positive.

Verification: 5 new compiler tests and 4 new digest tests (31 to 35 lib tests in total, all
passing). The crate's other integration targets give the same results as on the unchanged sources:
`ffi` 11 failed, `ngspice_adapter` 9 failed, `output` 1 failed, in this nix shell before and after
the change. The 1,036 Python native end-to-end, backend and supervised-route tests pass against the
new worker.
