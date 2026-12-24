# Adapted CP-PLL Closed-Loop Acceptance

**Status:** Accepted compatibility checkpoint toward M4; not final M4 CDR/MVP acceptance.

**Physically tested source revision:** `a29050bd8d26a9f3f0280e4d3ab969462b698b3a` (`feature/cp-pll-closed-loop`, clean source tree).

The explicitly adapted, noise-free CP-PLL project passed the frozen 40 us
physical gate under required Docker and Podman launchers. Each launcher ran
two nominal 10 ps simulations and one 2 ps convergence simulation. No UIC was
used. The policy, references, tolerances, circuit equations, and golden data
were unchanged.

## Command and outcome

```sh
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest \
  tests/integration/test_container_cp_pll_closed_loop.py -q
```

Result: **6 passed in 7125.71s**. All six reports were accepted and locked,
and the 2 ps traces passed the frozen comparison against the corresponding
10 ps run. Nominal assignment, voltage, and sampled-voltage trace hashes were
identical across both repeats and both launchers. The four canonical artifacts
(`model.ir.json`, `model.va`, `model.cir`, and `origin-map.json`) were
byte-identical across all six runs.

## Frozen inputs and policy

The policy uses a 1 fs event tick, zero event-time tolerance, a 40 us horizon,
no UIC, trapezoidal integration, `reltol=1e-6`, `abstol=1e-12 A`, and
`vntol=1e-9 V`. Maximum steps are 10 ps for nominal runs and 2 ps for
convergence. The per-run wall limit is 1800 s and the nominal parent Python
high-water limit is 512 MiB. Cgroup memory is reported separately. Lock requires
the final five 1 us windows to meet frozen frequency and phase limits.
Reference comparison uses the original voltage and current budgets on the 1 ns
reference grid.

The four immutable SHA-256 inputs were rechecked after all six runs:

| Input | SHA-256 |
| --- | --- |
| `closed_loop_policy.json` | `bd9cdadc53b379304ce0f2c34290ced1a5742875aa46c1ffba321766ed12e9f1` |
| `reference/provenance.json` | `a74c655587a27b8cceb9e9b27381ee04a321d8cbb0fe293029001f84256ec730` |
| `reference/golden/nominal.json` | `3a0cfdea927e381416a5dbd22be1ad66ad2aea6654091c4637619739d7bf5c2c` |
| `reference/golden/continuous.json` | `58956d45e38fa22543a7575f87c6a0e40a3dd86a18d9361c2dbd831428b97a43` |

The container acceptance test checks these recorded hashes before starting
each launcher, so changes to the policy or golden inputs require an explicit
acceptance revision.

## Run measurements and resources

All runs reached a 40 us horizon, acquired lock at 16 us, and had zero
acquisition error. Each nominal run counted 2000 divided rising edges against
2000 reference rising edges.

| Launcher | Run | Maximum step | Status | Wall time | Parent Python peak RSS | Cgroup peak memory |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| Docker | nominal-1 | 10 ps | accepted | 907.873 s | 49,197,056 B | 3,556,204,544 B |
| Docker | nominal-2 | 10 ps | accepted | 783.153 s | 48,930,816 B | 3,540,725,760 B |
| Docker | convergence | 2 ps | accepted | 1530.609 s | 49,049,600 B | 4,834,570,240 B |
| Podman | nominal-1 | 10 ps | accepted | 792.624 s | 48,721,920 B | 3,060,482,048 B |
| Podman | nominal-2 | 10 ps | accepted | 812.006 s | 49,475,584 B | 3,451,633,664 B |
| Podman | convergence | 2 ps | accepted | 1549.130 s | 48,836,608 B | 4,054,519,808 B |

| Comparison metric | Nominal maximum error | Convergence maximum error | Frozen limit |
| --- | ---: | ---: | ---: |
| Control voltage | 4.211177328738991e-6 V | 4.8531738762180865e-6 V | 1e-3 V absolute plus 1e-3 relative |
| Divided rising edge | 2.3e-14 s | 1.4e-14 s | 5e-11 s |
| Mean frequency | 0.003062214037896638 ppm | 0.012244911085090848 ppm | 20 ppm |
| UP/DN activity | 4.740000000022051e-13 s | 3.0200000000031597e-13 s | 1e-9 s |

All parent RSS values are below the 512 MiB nominal ceiling, and all six wall
times are below 1800 s. Container peaks are reported separately from the
parent CLI process limit.

## Runtime and native provenance

| Identity | Docker | Podman |
| --- | --- | --- |
| CI image | `localhost/amsforge-cp-pll-ci:docker-a29050bd8d26` | `localhost/amsforge-cp-pll-ci:podman-a29050bd8d26` |
| Runtime image ID | `sha256:713a9ba01269277510f9e71ddafae3320cb09c9c8815b58f371c0e3f57c170d4` | `6496caf866bb2ab1086660314b4aa4bc31d9117ddc9bbe7d9c5c4639a90e5961` |
| Pinned base | `docker.io/hpretl/iic-osic-tools:2025.01` | same |
| Base image digest | `sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50` | same |
| Runtime tools | Python 3.12.3; ngspice-44.2; OpenVAF 23.5.0; AMSForge 0.1.0.dev0 | same |
| Dedicated library SHA-256 | `fcf4eadc2687546b25cc036b27bc89ec6a301020094adadbfac4d4c7d6a018a6` | `dcc3a78a8679ac18cd40d4f7d0ffece339bd5db28ed7f5029fe562f80a7b3631` |
| Storage manifest SHA-256 | `ad5c7c6c6c3922a01f446d1ca9c9ad2c1b35c82e80186e2d43639fe0850c3979` | `d684e97d637be49264401ed618dc60855b261e5a81d0cd9f980793a3e7d62770` |

Both libraries report capability `circuit-scoped-save-none-v2` and use upstream
revision `80d22fc802557f8068d83637be905e1536e1c2a4`, archive SHA-256
`bb906feedef965b08937d779c510d0db6a8a1cbcc28b3ea3e53db70ab520921d`, and
patch SHA-256 `903de3574860deb8f2b27a7466ac38931ffbd2cda08abec211022a1be5537b03`.
The build used `-O2 -g0` and configure arguments `--with-ngshared
--without-x --with-readline=no --enable-xspice --enable-osdi --enable-klu`
under `/opt/amsforge/tools/ngspice-storage`. The run environment set
`OMP_NUM_THREADS=1`. Both environment manifests recorded the same clean source
revision.

## Deterministic artifacts

Each nominal run in both launchers had these trace hashes:

| Trace | SHA-256 |
| --- | --- |
| `assignments.ndjson` | `a75519f3d03f9865d08ff5e258b3d30a7265cd162cb461a17af6c09413d114b1` |
| `voltages.ndjson` | `fd8c735d4725c256fd1edd245d7c1243edcb0b25f53f79c938ffe2f575defaad` |
| `sampled-voltages.ndjson` | `29dcd1b39adaae1bbd67192edc9923075dee3bc53cc0c79e9c944a9a882ca5a3` |

These canonical artifact hashes were byte-identical across all six runs:

| Artifact | SHA-256 |
| --- | --- |
| `model.ir.json` | `67823c11495d067d30a58b9a25fe7990160d4f4f30d1a7f625fc68eb454dc9fa` |
| `model.va` | `a7721092fce88d4d971a3a02a1d0af95490af6e96d122fff267c289823b006f7` |
| `model.cir` | `09d4b2df0ec6baf4644071bf968e6ad9908ed80e85e80f549fff776a3419f809` |
| `origin-map.json` | `307fd7b4989c695dea59f24a9f22893c11b457a7fa802b68b8e2fa0046463642` |

Convergence traces differ from nominal because their maximum timestep differs;
both convergence reports passed the frozen 2 ps comparison.

## Boundaries and known limitations

This checkpoint is visibly adapted and noise-free. It does not certify the
unchanged upstream CP-PLL source, noise behavior, source-equivalent VCO
`idtmod`, arbitrary PLL hierarchy, or final M4 CDR/MVP requirements. The LPF
input-port adaptation and sampled event VCO are explicit benchmark changes.
The storage mode cannot switch between unrelated analyses within one loaded
circuit. UIC and direct unbacked observed-voltage feedthrough remain unsupported
for this streamed path. The native build is a downstream modified ngspice
distribution; see ADR-016 and `docker/ngspice/README.md` for source and
licensing boundaries.

An earlier pure-analog Podman LPF diagnostic at revision `31616ff` once
produced a different OSDI binary from the same generated `model.va` bytes; its
disassembly showed an incorrect capacitor branch, while later repeated
compilations and the clean `a29050b` physical regression passed. The cause was
not established, and this loop acceptance does not explain or eliminate that
unresolved compiler-generation anomaly. The anomalous binary was not retained
through pytest temporary-directory cleanup. Do not infer compiler
nondeterminism from this single unproven diagnostic or claim that it is fixed.

The captured environment manifest reports `validation_status: incomplete`
because no locked dependency file is present. Required CI image, tool, source,
native library, and capability identities were still verified by the physical
gate. This environment field is not represented as complete.
