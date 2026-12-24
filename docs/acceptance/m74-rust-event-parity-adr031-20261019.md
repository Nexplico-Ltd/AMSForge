# M7.4 ADR-031 Re-qualification

Status: **Qualification Go; Rust extension adopted under ADR-032.** Recorded 2026-10-19
(Asia/Taipei). The previous no-go remains the accurate result for its original
frozen experiment; this record supersedes it as the latest qualification result.

Both launcher matrices passed all frozen performance gates, byte-identity checks,
and independent evidence audits. The correctness gates listed below also passed.
The owner subsequently authorized Rust adoption and source push on 2026-10-19.
[ADR-032](../DECISIONS.md)
records the adopted event-only compatibility scope. Python was the
default/reference engine at qualification. ADR-033 subsequently changes the
event-only simulation default to Rust. The mixed/analog boundary and M7.2 status
are unchanged; no historical measurement is reinterpreted.

## Frozen candidate and environment

- Measured source revision: `d4022576ed3ddf1b553ae4f3b61b24a6f23ed28d`.
- Candidate base: `93ab6784af6bb48a17255f0d1f84a702c30ccd2b`; product source tree
  equality with this base is true.
- Before freezing, corrected the qualifier's configuration-directory lookup and
  added a regression test that loads all three frozen configurations. This was
  tooling-only; no `src/` or `native/` product code changed from the candidate base.
- Freeze: `artifacts/m74-requalification-20261019/FREEZE.json`, SHA-256
  `a200176b41c0bb6a91bff3829cbb0db2f36f8dc4e4db5e80de624d294e906602`.
  The freeze commit precedes both launchers' timing runs; the independent audits
  verified the revision, wheels, configuration, execution schedule, probes and
  complete evidence hash inventories.
- Persistent ext4 benchmark/evidence storage on device `sdc1`. Probe data was
  recorded before and after each matrix and showed nonzero I/O pressure and
  variable `fsync` latency. The measurements do not establish a causal source for
  that variation.
- Docker image: `sha256:2889e96b5c3c44a8fe16d1a0f12d2fde5ee6592c748feba672d3ef51d88f9307`.
- Podman image: `sha256:97a9b5f16610e0b7eb33e8b2fcbd958ae74e55d2ce75cc131cbe44d9e1be0d4a`.
- Each image used the same frozen source and image for its before/after wheel arms.
  Per-arm loaded-code identity is recorded once per arm, outside individual trial
  timing, and was checked against the frozen wheel identities.
- Before wheel SHA-256:
  `3da1a7ce33ae3e55c7519290b3111b3ffe877880fde7628cb4f5a1f425a5d442`;
  loaded-code SHA-256:
  `8db2204ab3be8f1267c1f8d01b4bcb3c6cab6474ba0dac8a459b644212b78f8a`.
- After wheel SHA-256:
  `b494fe91b4da765b44997ceb8275fa5b1683114db769c18b3be9f648dd3d0cb8`;
  loaded-code SHA-256:
  `b3e9610055305e4606e5a3fe1faf186204e5da2b7d30b95d5c85b1044f99da22`.
- Three frozen configurations each used one warmup and fifteen ordinary samples,
  plus instrumented and profiled observations as configured. Arms were interleaved;
  no samples were retried, replaced, discarded or pooled across launchers.

The runtime implementation includes concurrent stream synchronization. It retains
the same durability guarantee: publication waits until every stream sync succeeds,
and a failure aborts publication. Synchronization is a shared cost, and the probe
data show that this host's ext4 journal activity can affect observed latency. No
claim is made that concurrent synchronization caused or eliminated a measured
effect; the result is limited to the frozen workloads and this environment.

## Qualification results

All ordinary scenario comparisons passed. Event-only baseline scenarios retain the
wall regression ceiling `C <= 1.05 * B`; the dense `event-delay-1` and
`event-horizon-200000` targets retain `C <= 0.80 * B`. Mixed baseline scenarios
execute Python in both arms, so their wall ratios are descriptive noise controls,
not gates. All baseline scenarios retain the RSS ceiling
`C <= B + max(0.05 * B, 4,194,304 bytes)` and exact trace-output identity.
Compatibility uses the existing 1.05 wall and unchanged RSS limits. The two-wheel
Python regression matrix uses the same 1.05 wall and RSS limits.

| Launcher | Baseline | Event compatibility | Python regression | Audit |
| --- | ---: | ---: | ---: | --- |
| Docker | 14/14 passed | 4/4 passed | 6/6 passed | 6/6 checks passed |
| Podman | 14/14 passed | 4/4 passed | 6/6 passed | 6/6 checks passed |

Range of ordinary median ratios (candidate/control, or after/before for the
Python regression):

| Launcher | Baseline wall, all scenarios | Baseline RSS | Compatibility wall | Compatibility RSS | Regression wall | Regression RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Docker | 0.2312–1.0050 | 0.9966–1.0355 | 0.9422–1.0379 | 1.0217–1.0330 | 0.7721–0.9836 | 0.9286–1.0034 |
| Podman | 0.2338–1.0101 | 0.9867–1.0323 | 0.9485–1.0479 | 1.0217–1.0330 | 0.7764–0.9816 | 0.9286–1.0034 |

The dense scenario wall ratios were 0.2312 and 0.2347 in Docker, and 0.2338 and
0.2342 in Podman (`event-delay-1` and `event-horizon-200000`, respectively).
Every baseline event trace identity check passed. Mixed baseline wall ratios were
reported but did not gate. The comparison reports retain scenario-level values,
distributions, pair ratios, engine identities and limitations.

The qualification driver recorded all three executions per launcher with exit code
zero and complete container cleanup:

| Launcher | Baseline elapsed | Compatibility elapsed | Regression elapsed |
| --- | ---: | ---: | ---: |
| Docker | 7,086.6 s | 220.4 s | 1,079.7 s |
| Podman | 7,154.1 s | 218.8 s | 1,055.5 s |

## Correctness gates and retained evidence

On the pinned Python 3.12.3 host, `tests/performance` and `tests/runtime` passed
with **589 passed, 237 skipped**. The skips are optional host-dependent cases;
the required in-image FST checks below had zero skips.

On each of Docker and Podman, the installed focused suite covering Rust core,
performance (excluding freeze/audit fixture tests requiring Git in the runtime
image), probes, Rust event integration, FST toolchain/export, durable sync and
mixed synchronization passed with **809 passed**. The independent RC and physical
recording suites passed with **4 passed, 1 skipped** per launcher; the skip is the
optional legacy-library negative characterization. The Rust smoke gate also passed
on each launcher.

An earlier overbroad in-image test invocation included Git-dependent freeze/audit
fixtures and produced environment-related setup failures. Its transient combined
physical run also missed probe vectors; rerunning the isolated physical files
together on both launchers passed as recorded above. These exploratory failures
are retained in the progress log and were not treated as acceptance results. No
specification, tolerance or golden data was weakened.

Evidence is retained outside the checkout under
`artifacts/m74-requalification-20261019/`:

- `docker/` and `podman/`: configuration, environment, execution logs, probes,
  wheels, all trial trees, summaries and complete `sha256.json` inventories.
- `reports/`: baseline, compatibility and regression comparisons and independent
  audit reports for both launchers; the regression expected-identity input is also
  retained there.
- `PROGRESS.md`: commands, intermediate verification and execution notes.

Each independent audit passed `inventory`, `executions`, `freeze`, `configuration`,
`schedule` and `probes`. Product and evidence were measured before this
documentation-only record; later documentation commits do not alter the measured
revision.

The tooling review's deferred limitations remain: the mounted evidence directory
is writable during trials; the qualifier compares its checkout configurations
with themselves rather than directly with the freeze hash list; instrumented and
profiled samples use arm zero first; a probe exception in finalization could omit
an execution row; the Python regression comparator does not require per-trial
engine evidence; and two otherwise reserved arm labels are accepted. None of
these conditions was observed to alter this run's configuration, schedules,
loaded-code identities, successful exits, or independently verified evidence.
They remain tooling follow-up items and do not broaden the qualification claim.

## Reproduction commands

The qualification command was run once per launcher with the corresponding frozen
image, wheel pair, evidence root and `--device sdc1`:

```sh
PYTHONPATH=src:. python -m scripts.performance.qualify_adr031 \
  --launcher LAUNCHER --image IMMUTABLE_IMAGE \
  --evidence-root EVIDENCE_ROOT --freeze FREEZE.json \
  --wheel-before BEFORE.whl --wheel-after AFTER.whl --device sdc1
```

Comparisons used `scripts.performance.compare_adr031` for baseline and event
compatibility, `scripts.performance.compare_regression` with the two frozen
loaded-code digests, then `scripts.performance.audit_adr031`. The exact command
arguments and immutable artifacts are retained in the evidence and progress log.

ADR-032 separately authorizes adoption and the requested source push. The
qualification itself does not change the Python default, extend analog/mixed
acceleration, accept M7.2 or authorize release publication.
