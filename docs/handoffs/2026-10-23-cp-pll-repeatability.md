# CP-PLL Repeatability Blocker After Comparison Environment Preparation

## Correction status

The owner subsequently authorized correcting the numerical blocker. The pinned
OpenVAF optimizer reads both Call expression payloads from `self` in
`GVNExpression::eq`; the second must come from `other`. Hash-table collisions
can therefore merge distinct voltage inputs. The generated Verilog-A is identical
across good and bad executions, but their OSDI code differs. Diagnostic replay
of saved good/bad models reproduces the corresponding waveform in P/H/N twice
each, independently of the runtime route.

The correction preserves upstream revision, dependencies, goldens and tolerances.
Six direct equality regressions cover different functions, arguments, order,
arity, identical calls and empty calls. The unchanged optimizer passes one and
fails five; the corrected optimizer passes the complete 13-test crate suite.
The pinned release build also passes all six new tests. The separately hashed
patch is verified before zero-fuzz application and installed with its test log;
records reject missing/mismatched patches and zero-test logs.

The independent whole-change review found one build-resource issue: the new
`cargo test` also needs the ADR-026 two-job limit. An executable build-script
regression fails before `-j2` and passes after it. Relevant regression tests
report 228 passed and one optional-environment skip. The actual corrected
compiler build already used `CARGO_BUILD_JOBS=2`.

Correction artifacts are under `artifacts/cp-pll-repeatability-20261023/`.
The corrected compiler SHA-256 is
`0a8f37eb881b91f63d3f7adafbee93daabdcc1c3231abb7e639ed8a7b2fb52a3`.
Both launchers now contain immutable development image
`sha256:3c7eddea53b2dcfb632e6385af83e90c224b77919f5d79e3b174fada05bbe2d2`.
A fresh capture uses shipping-after `48ba5e98b89c48373b8a9ae39f3481cf27ed7fac`
and the unchanged shipping-before. All 24 short diagnostic executions match
complete required scientific streams. The mandatory full matrix now passes:

| Launcher | RC | Source-cross | CDR | CP-PLL | Total | Failures / scientific mismatches |
| --- | --- | --- | --- | --- | --- | --- |
| Docker | 80 | 60 | 10 | 10 | 160 | 0 / 0 |
| Podman | 80 | 60 | 10 | 10 | 160 | 0 / 0 |

Each case exercises all five arms at both worker and CLI boundaries. CDR uses
4096 UI; CP-PLL uses the complete 40 us / 10 ps nominal profile, unchanged
1800-second production deadlines and 512 MiB resource scopes. The required
pytest commands ran separately and sequentially: Docker passed in 11859.08
seconds and Podman passed in 11983.00 seconds. These are development gate
observations, not accepted performance measurements.

Docker uses `environment/frozen.json` and `smoke-config.json`. Podman uses
`environment/frozen-podman.json` and `smoke-config-podman.json`, with the same
capture, code, tools and image. Podman automatically injects `container=podman`;
the initial Docker-created environment correctly rejected that unbound key.
The first Podman attempt stopped after 37 identity failures before child commands
launched. Its failed pytest log and attempt directories remain unchanged. A
separate freeze captures the actual Podman ambient environment; the original
Docker freeze was preserved. No identity check was weakened.

The final local evidence is:

```text
artifacts/cp-pll-repeatability-20261023/
  final-summary.json
  physical-docker.log
  physical-docker/test_full_comparison_routes_in0/docker/trials/smoke.json
  physical-podman.log
  physical-podman-2.log
  physical-podman-2/test_full_comparison_routes_in0/podman/trials/
  podman-environment-red.log
  podman-environment-green.log
  archive-copies.json
  archives/
```

`final-summary.json` binds each retained report and development freeze by hash.
Docker's 8,309-file successful tree and the earlier failed Docker tree were
archived, verified against every original file and rechecked unchanged before
reclaiming their 160 and 80 raw attempt directories respectively. Verified
archive copies and complete inventories are retained under `archives/`:

- `corrected-full-docker.tar.zst`: SHA-256
  `19e6432018e7f0341653544d6953dd88cf310a321efd6734cda3a9a09cbbea24`.
- `old-required-smoke-2-docker.tar.zst`: SHA-256
  `96c3d464aca786ea86a3bc3c5e167354794eecb830e6cb1fca234d3193d3e351`.

The original `/tmp/amsforge-cp-pll-evidence-20261023/` archives, adjacent JSON
manifests and root `ARCHIVED.json` pointers also remain. To restore an archive,
extract it with `tar -I zstd -xf ARCHIVE -C NEW_PARENT`; it recreates the complete
`docker/` tree. Preserve the matching freeze, canonical mounts and Git objects
when re-auditing. Podman successful outputs remain directly available as raw files.

Comparison-plan Task 9 and the separately scoped OpenVAF correction are complete.
No official timing, Task 14 installed qualification, backend adoption, default
change or historical performance acceptance follows from this development gate.
The prior full host suite's ten failures were also reproduced on unchanged main
(nine missing optional-runtime prerequisites and one retained parent reference);
this checkpoint does not claim a green full host suite.

## Historical environment-preparation checkpoint

The owner authorized preparing the missing native comparison environment.
The isolated branch remains `native-comparison-v2`; it is not merged or pushed.
The image and development freeze are now available. The required full smoke
remains incomplete because a real numerical failure was observed. No official
performance experiment, qualification, backend adoption or retirement is claimed.

Both Docker and Podman contain the same immutable local image:

```text
sha256:833d863da3b2843f50ca2ed6fde47e379efbc8d49f0f405267c4972804c24858
```

The standalone release worker and protocol-4 extension were built with pinned
Rust/Cargo 1.75.0 using the locked dependencies. Missing crates were fetched into
a task-local cache, then both release products were built offline in the cached
builder. No dependency versions were substituted. The runtime includes the
fixed OpenVAF/ngspice tools; its toolchain record matches the repository lock.
Git built-in revision/object queries are supplied by an inventoried Git 2.43.0
binary. The venv interpreter is a regular executable so resolving its frozen
path preserves venv dependency discovery in child processes.

All paths below are relative to the implementation worktree:

```text
artifacts/native-comparison-v2-physical/
  worker-package/
  hybrid-package/
  image-context/Dockerfile
  environment/inputs-complete/capture.json
  environment/execution.json
  environment/frozen-canonical.json
  smoke-config-canonical.json
  required-smoke-2.log
  required-smoke-2/test_full_comparison_routes_in0/docker/
  diagnostics/
  checkpoint-summary.json
```

The explicit shipping revisions are before
`42d892bbdc037b6421c21c0c148c492c9098e035` and after
`002c89cfd684a046439bedbcfa86e60707d5b0ea`. These choices are for development
route coverage, not an official shipping comparison. Canonical mounts are
`/workspace`, `/comparison` and the recorded common Git directory. Exact external
CP inputs were copied from the previously hash-verified historical workspace;
the historical workspace itself was not modified.

## Actual physical observations

The initial RC and recorded-feedback source-cross preflight completed all 20
arm/boundary combinations successfully. Raw baseline JSON formatting differed
between Python and native. The comparison now uses strict canonical JSON for
scientific JSON objects while retaining raw sealed inventories and exact
stream/gzip bytes, as required by the approved design. A regression test first
failed, then passed; changed values and recording bytes still differ.

Podman image inspection returns a full digest without the Docker `sha256:`
prefix. The helper now normalizes only a complete valid Podman digest before
exact comparison. Matching, different and truncated identity tests pass.

The second required Docker smoke was interrupted after confirming the numerical
failure and completing the native CP trial. It retained:

| Coverage | Actual result |
| --- | --- |
| All eight RC worker cases, all five arms | 40 successful trials |
| All six source-cross worker cases, all five arms | 30 successful trials |
| Full CDR 4096 UI worker case, all five arms | Five successful trials; required scientific comparisons agree |
| Full CP-PLL 40 us, 10 ps worker P and N | Both successful, with matching scientific output |
| Full CP-PLL worker H | Numerical validation failure: `wrong restoring polarity or saturated control` |
| CP shipping-before after the interruption request | One cancelled record |
| CP shipping-after | One unfinished attempt directory |
| Full CLI matrix and full Podman matrix | Not completed; short diagnostics do not fill these gaps |

There are 79 terminal trial records: 77 successes, one validation failure and
one cancellation. The pytest command was interrupted after 4,340.23 seconds;
it did not report a passing test. No `smoke.json` success report was fabricated.
The outer pytest process was temporarily stopped to prevent automatic Podman
startup while planning storage handling, then resumed and interrupted. It is
no longer paused. No archive or evidence deletion was needed; raw evidence is
retained. Diagnostic containers also exited.

## Numerical evidence and remaining uncertainty

The full hybrid failure is:

```text
required-smoke-2/test_full_comparison_routes_in0/docker/trials/
eadfa2dbeb34061c3caeec00429661bf045fc21e320d1358f74261e7f4b3f521/
```

Its measured execution completed in 1,129.363 seconds with sampled peak tree RSS
91,299,840 bytes, within the unchanged production budgets. Independent correlation
failed. Final sampled control was approximately -0.00004236 V instead of the
Python result of approximately 0.90398435 V. This is a real waveform difference.
The first differing sampled observation is at 10.095627 ns. The first differing
accepted analog record is line 1,628 of `voltages.ndjson`; the failing path has
auxiliary voltage -2.4509803882253274 V at that point. These observations do not
establish which runtime, adapter or solver component causes the divergence.

Separate 20 ns diagnostics exercised P/H/N twice through each boundary on both
launchers. All 24 child executions returned zero. Docker CLI, Podman CLI and
Podman worker repeats had identical required scientific streams. Docker worker
native repeat `N1` diverged while the other five Docker worker repeats agreed.
Its first differing analog record reproduces the same line, time and voltage
branch seen in the full hybrid failure. A successful process exit therefore
cannot establish correctness or repeatability.

The diagnostic scripts and complete outputs are retained under `diagnostics/`:
`short.py` exercises CLI, `short_worker.py` exercises prepared workers, and each
launcher/boundary has a `report.json`. Their reports explicitly declare
`mode=diagnostic`, `full_profile=false` and `performance_accepted=false`.
Shortening the diagnostic horizon does not replace any required full profile.
The observed failure is intermittent; no seed or successful repeat was selected
to turn it into a passing acceptance result.

## Separately scoped correction

The approved comparison plan requires production defects to be recorded and
their correction scoped separately before runtime behavior changes. This
checkpoint makes no product runtime or native-core changes.

The next correction should isolate the first analog divergence with the exact
captured input, tool image and both short diagnostic outcomes retained. Compare
digital transitions, D2A application order, solver pause/restart state and accepted
time history before changing any component. Establish a repeatable regression
for the identified cause; do not guess a solver workaround from the final
waveform alone. Existing CP goldens, numeric tolerances, 40 us/10 ps nominal
settings, 1,800-second production limits and 512 MiB resource scopes remain fixed.

After the cause is corrected and focused/regression checks pass, create new
development freezes and fresh attempt directories. Complete all 160 combinations
on Docker, then all 160 on Podman. Keep this failed attempt and the historical
quarantine intact. Task 9 and native migration acceptance remain open until the
required physical gates pass.
