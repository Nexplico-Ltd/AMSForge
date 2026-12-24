# M4.1 Minimal Container Candidate Evidence

Status: local physical compatibility observed; final-source and fresh public
runner qualification pending.

Candidate: `e3252c0a63e4978d55e38b339e73a94ab825661e`.

## Installed profiles

All four images passed isolated imports from the installed venv, baked candidate
revision checks, Python 3.12.3 and all eight requirements.lock pins. Each image
is below 2 GiB uncompressed. The former IIC-derived CI image is 14,037,683,400
bytes; cross-engine size comparison is approximate.

| Launcher | Profile | Image bytes | Image ID |
| --- | --- | ---: | --- |
| docker | dev | 393063496 | `sha256:2790a2ba5f7fdd468d88dc1c2c544c1f3c37f1e3838084ab6554221b1510ff65` |
| docker | ci | 393063496 | `sha256:cae912e310a65a08234c9acd90ac0cad0a73d53babecb737ea94c3e75cdaeda2` |
| podman | dev | 401180052 | `e87b1b9cb2c086847aff4e42e5b3aaf889f384380348982aac0f46e5a5cdd633` |
| podman | ci | 401180051 | `4709b2f5d23cdb22d59a8c3bc670383c9237ba9515c46dff957c7a7272679805` |

The profile suite passed all 18 tests; measured wrapper elapsed 2828.0 seconds.
All twelve CDR correlations passed, with identical observation hashes for each
role across all four environments and unchanged reference tolerances.

| Launcher | Profile | Role | Wall seconds | Max RSS KiB | Verification exit |
| --- | --- | --- | ---: | ---: | ---: |
| docker | amsforge-dev | nominal-1 | 213.902 | 65372 | 0 |
| docker | amsforge-dev | nominal-2 | 211.365 | 66456 | 0 |
| docker | amsforge-dev | refined | 207.312 | 66036 | 0 |
| docker | amsforge-ci | nominal-1 | 206.413 | 66192 | 0 |
| docker | amsforge-ci | nominal-2 | 214.026 | 65876 | 0 |
| docker | amsforge-ci | refined | 214.287 | 65588 | 0 |
| podman | amsforge-dev | nominal-1 | 222.988 | 66496 | 0 |
| podman | amsforge-dev | nominal-2 | 220.265 | 65772 | 0 |
| podman | amsforge-dev | refined | 212.338 | 65444 | 0 |
| podman | amsforge-ci | nominal-1 | 221.035 | 65908 | 0 |
| podman | amsforge-ci | nominal-2 | 209.167 | 66680 | 0 |
| podman | amsforge-ci | refined | 220.198 | 65696 | 0 |

The separate arbitrary UID 12345 run compiled, loaded and simulated the gain
model under a read-only root, disabled networking and 64 MiB scratch. Model
ownership and candidate provenance matched; gain was 2 V within 1e-6 V.

## Actual distribution checks

Actual wheel/sdist were built from a clean candidate export on local Python
3.12.0. Separate clean installations without host site packages, sdist rebuild
and outside-checkout smoke checks passed locally and on both Docker and
rootless Podman CI using locked Python 3.12.3, no network and read-only roots.

- `amsforge-0.4.0-py3-none-any.whl`: `1170ae9fd5b8d90bca9ff5a509d603c95ce27760aad962d9eed9cbf514b0834d`
- `amsforge-0.4.0.tar.gz`: `77e29b7b6c10ba4719021bed362d52de04691190aab59bff7a5fa2fdf75c3b8f`

Gitleaks 8.30.1 candidate reachable HEAD history, exported source and actual
archives each returned exit 0 with zero findings. Redacted reports stay private.

## Current test status

- Related release/native-contract/documentation suite: 180 passed in 69.56 s.
- Native discontinuity integration: 2 passed in 57.52 s, Docker and Podman.
- Profile suite: 18 passed, including all twelve CDR physical correlations.
- Broad pytest: 1937 passed, 25 skipped in 1941.23 seconds. The gate file at
  this measured candidate rejected ten unregistered host-applicability skips.
  Subsequent policy correction adds precise entries and four regression cases;
  30 qualification tests passed in 7.42 seconds. Those later source changes
  need final-source qualification; the old evidence is not relabeled.
- CP-PLL: 7 passed, no skips; measured wrapper elapsed 5762.637 seconds.
  Both launchers accepted nominal repeats and convergence. All five nominal
  trace files match across all four executions. The exact CP gate contract passed.

## Construction and capacity scope

The candidate profiles reuse the input-keyed native runtimes constructed
locally before this candidate. Their native input digest and built records
are verified against this candidate. The retained Docker and Podman native
construction timings describe those earlier constructions, not a fresh build
of this application candidate. No fresh standard-runner evidence exists.

Local capacity samples describe whole-host memory and filesystem occupancy
with existing stores and other work. They do not isolate workload peak RSS.
Shared filesystems must not be added as independent capacities. Full samples
and image/build identities remain in ignored engineering artifacts.

## Previous attempts

Candidate 0281b1711f74eaffd4931a88b6c65a9d164caae3 passed its 18 profile tests
and all CDR roles, then failed broad with 3 failed, 1934 passed and 25 skipped
in 1935.88 seconds. CP-PLL did not start. The two native fixtures called system
Python outside the venv; the synthetic collection fixture inherited the parent
pytest root. Corrected runners and fixture isolation passed focused checks;
this candidate supplies its own evidence. Earlier measurements are separately
retained and are not relabeled as this candidate.

## Remaining public conditions

Qualify the final source SHA with the current M4.1 CI workflow on a fresh
standard runner: packages, broad regression, and Docker/Podman profiles.
Physical CDR and CP-PLL are excluded from the required CI gate; historical CDR
measurements in this record remain benchmark evidence, not a current CI gate.
Resolve owner CP-PLL/patch rights evidence, confirm security reporting, and
review final refs/artifacts before authorized publication.
The migration and M4.1 remain unqualified while required gates are pending.

## Host applicability evidence

The host does not have native tools and uses Python 3.12.0. The skipped native
generated-VCO and compiled RC tests plus canonical regeneration were actually
run on locked Python 3.12.3 CI images: Docker 12 passed in 394.71 seconds;
Podman 12 passed in 427.15 seconds. Warnings were only read-only pytest caches.
The proposed policy limits native absence to the VCO module and compiled RC
cases, and interpreter mismatch to one canonical regeneration test. Pure
Python RC oracles are not exempt. Required container and physical gates remain
mandatory. Original frozen reference bytes were not modified.

## CP-PLL physical results

All runs used the unchanged 40 us horizon, frozen reference inputs, lock and
correlation policy, nominal 10 ps and convergence 2 ps steps. Nominal combined
peak RSS remained below 512 MiB and every CLI wall remained below 1800 seconds.
The test confirmed cross-launcher canonical artifacts and within-launcher
nominal/convergence agreement. Full five-stream nominal file hashes also match
across launchers and repeats.

| Launcher | Role | CLI wall seconds | Combined peak RSS bytes | Status |
| --- | --- | ---: | ---: | --- |
| docker | nominal-1 | 650.922 | 133722112 | accepted |
| docker | nominal-2 | 602.631 | 133996544 | accepted |
| docker | convergence | 1257.995 | 134168576 | accepted |
| podman | nominal-1 | 582.961 | 133713920 | accepted |
| podman | nominal-2 | 581.787 | 133701632 | accepted |
| podman | convergence | 1274.933 | 134856704 | accepted |

## Measured local capacity

Each measurement samples Linux memory availability and filesystem free space
once per second, including builds/tests and evidence hashing. These are whole
host values with existing stores; source and container stores can share disks.
They cannot establish fresh hosted runner fit or isolated workload memory.

| Local stage | Wrapper elapsed seconds | Minimum available host memory bytes |
| --- | ---: | ---: |
| native-discontinuity | 57.874 | 24534642688 |
| profiles | 2827.957 | 24027668480 |
| broad | 1949.503 | 24149094400 |
| cp-pll | 5762.637 | 21289005056 |

| Stage | Storage location | Minimum free bytes | Maximum whole-filesystem occupied bytes |
| --- | --- | ---: | ---: |
| native-discontinuity | Rootless Podman store | 38644248576 | 561844047872 |
| native-discontinuity | Source checkout filesystem | 47690342400 | 870888914944 |
| native-discontinuity | Docker store | 38644248576 | 561844047872 |
| profiles | Rootless Podman store | 38238429184 | 562249867264 |
| profiles | Source checkout filesystem | 38328934400 | 880250322944 |
| profiles | Docker store | 38238429184 | 562249867264 |
| broad | Rootless Podman store | 38236594176 | 562251702272 |
| broad | Source checkout filesystem | 37286465536 | 881292791808 |
| broad | Docker store | 38236594176 | 562251702272 |
| cp-pll | Rootless Podman store | 38219943936 | 562268352512 |
| cp-pll | Source checkout filesystem | 12347170816 | 906232086528 |
| cp-pll | Docker store | 38219943936 | 562268352512 |

Supporting native constructions used the same verified input digest
`03a2ae29fe693878d602a28b30b337290d0d8fb5050ad19f04f7f5e4392b1a15`.
Docker construction took 1236.348 seconds and produced a 247838804-byte common
runtime; Podman construction took 1133.697 seconds. They preceded this
application candidate. Native inputs and built tool records are verified by
each current profile build; these earlier timings are not relabeled as fresh
builds of the application candidate.

## Candidate and publication boundary

This evidence identifies e3252c0a63e4978d55e38b339e73a94ab825661e. Later changes
record these results and correct host applicability accounting; they do not
change compiler/runtime semantics, goldens, tolerances, source patches or
native inputs. Final candidate SHA and current three-stage fresh-runner
qualification must be selected and recorded before publication.
Rights evidence and security reporting activation remain open. Neither this
record nor local compatibility completes the migration or M4.1.

The subsequent related policy/documentation suite passed 184 tests in 62.98
seconds. This supports the reporting correction; it is separate from the
physical measurements bound to the candidate above.
