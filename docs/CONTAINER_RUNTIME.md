# AMSForge Container Runtime

M6.2 native profiles include direct FST helpers under
`/opt/amsforge/tools/fst/bin`, pinned to libfst commit
`518618135dea24344fb5499132e1d0da2e80dd7a` and archive SHA-256
`6c31dad3616c8f7eef7998e03fe282738a1627c6da36cb9781c8876ce0e9c204`.
The installed identity records helper/library/license hashes and a deterministic
single-thread LZ4 profile. No GUI or intermediate VCD is required. See
[PROBES.md](PROBES.md) for capture and CSV/FST export contracts.

> **Note (ADR-037):** during development Nix is the primary environment and the
> Docker/Podman gates are suspended until final requalification. This document
> remains the container contract.

## 1. Current Capability

AMSForge provides reproducible development/reference and headless CI container
contracts. M4.1 migrates both to an AMSForge native runtime built on this
immutable Ubuntu 24.04 OCI index. Migration qualification is still pending:

```text
docker.io/library/ubuntu:noble-20241015@sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295
```

Both images install the source package copied to
`${AMSFORGE_HOME}/source`. The entrypoint preserves `amsforge env` as a
provenance command and dispatches other arguments to the Python CLI. The CLI
provides frontend analysis, AMS-IR compilation, pure-analog backend artifact
generation, and M1.4 `amsforge simulate`. M1.4 passed acceptance against both
historical IIC-OSIC pinned profiles: gain, current-contribution, and transient voltage-follower
fixtures were each run twice using Docker and Podman. This is pure-analog
execution acceptance, not mixed-signal co-simulation or waveform correlation
acceptance. Analysis status `supported` describes frontend recognition and
semantic validity only, not executable support.

## 2. Runtime Contract

Both current profiles build the same pinned native ngspice capabilities and
install `requirements.lock` into the application virtual environment. The lock
fixes build, runtime and transitive test versions, including pytest/PyYAML;
the package install uses `--no-deps --no-build-isolation`. Its hash is retained
in `configuration_hashes.locked_dependencies`. A complete environment manifest
also requires all the existing source, context and tool identities to resolve.

- `amsforge-dev` is the development/reference image.
- `amsforge-ci` is the non-interactive, headless CI image.
- `/workspace` contains source and inputs and is mounted read-only in the
  documented run commands.
- `/artifacts` is the writable location for manifests, traces, and generated
  simulation outputs.
- `/tmp` must be writable even when the container root filesystem is
  read-only; use a size-bounded tmpfs for staging and tool temporary files.
- `amsforge env` emits stable YAML provenance.
- Docker and Podman use the same Dockerfiles, image names, entrypoint, mounts,
  and runtime semantics.
- GUI, VNC, and noVNC are optional development facilities and are never CI or
  MVP acceptance prerequisites.

Create the ignored host artifact directory before running a profile. Commands
are run from the repository root.

## 3. Build with Docker

Build both profiles with an explicit source revision:

```sh
context=$(sh docker/prepare-context.sh)
revision=$(git rev-parse HEAD)
mkdir -p artifacts
sh "${context}/docker/build-profile.sh" docker Dockerfile amsforge-dev "${context}" "${revision}"
sh "${context}/docker/build-profile.sh" docker docker/Dockerfile.ci amsforge-ci "${context}" "${revision}"
```

The common toolchain Dockerfile pins the Ubuntu tag and digest. The wrapper
reuses an existing input-keyed native image only after an offline check of its
input digest, complete native record, and the current source lock. An invalid
cached image stops the build. If the image is absent, the wrapper builds the
common runtime. Profile assembly verifies the actual native record and source
lock again. The measured `native-build.json` command records either cache
verification or a native build, so cached verification is not a cold build.
The local `amsforge-dev` and `amsforge-ci` tags name the derived images; they
do not replace the recorded upstream identity.

## 4. Run the Headless CLI with Docker

Inspect each profile and retain the YAML output with the run artifacts. Analyze
a mounted source file in JSON form as follows:

```sh
docker run --rm --read-only --user "$(id -u):$(id -g)" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-dev env
docker run --rm --read-only --user "$(id -u):$(id -g)" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-ci env
docker run --rm --read-only --user "$(id -u):$(id -g)" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-dev analyze /workspace/tests/frontend/corpus/supported_basic.vams --format json
```

The default entrypoint is `amsforge`; therefore the final `env` argument is
equivalent to invoking `amsforge env` inside the container. The analyze
command emits a deterministic frontend report; it does not compile or execute
the model. M1.3 artifact generation uses the same CLI syntax as on the host:

```sh
docker run --rm --read-only --user "$(id -u):$(id -g)" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-dev compile /workspace/design.vams --backend ngspice --output-dir /artifacts/design
```

This command generates `model.va` and `model.cir` only. Compile `model.va`
with OpenVAF to generate `model.osdi` before loading the template; the
generated netlist does not include stimulus or a simulation analysis command.
This documented compile flow does not claim that OpenVAF or ngspice ran.

## 4.1 Run a Headless Simulation

The public command is:

```sh
amsforge simulate SOURCE --testbench DECK --output-dir DIR
```

For container execution, mount source and testbench inputs read-only at
`/workspace:ro`, mount a writable host directory at `/artifacts`, and provide
a bounded writable `/tmp` tmpfs. Run the committed gain example as follows:

```sh
docker run --rm --read-only --tmpfs /tmp:rw,nosuid,size=64m \
  --user "$(id -u):$(id -g)" \
  --volume WORKTREE:/workspace:ro \
  --volume ARTIFACTS:/artifacts \
  amsforge-dev simulate \
  /workspace/tests/integration/fixtures/gain.vams \
  --testbench /workspace/tests/integration/fixtures/gain.cir \
  --output-dir /artifacts/gain-run
```

Replace `WORKTREE` and `ARTIFACTS` with absolute host paths. The output
directory must be fresh. Simulation stages results privately and publishes
them atomically only after OpenVAF has generated a non-empty `model.osdi` and
ngspice has completed an analysis with data rows. Existing destinations are
refused; failure publishes no success directory.

The complete user deck owns the circuit, stimulus, and analysis. Before its
first `.end` it must contain `pre_osdi model.osdi`,
`.model af_instance af_model`, and an `N1` instance whose node count matches
the generated model ports and whose final token is `af_instance`. The
generated `model.cir` is an inspectable backend template, not a standalone
simulation deck. Results contain `model.va`, `model.cir`, `model.osdi`,
`testbench.cir`, captured OpenVAF/ngspice stdout and stderr files,
`manifest.json`, and deck-requested outputs such as `trace.dat`. The manifest
records input hashes, tool and AMSForge versions, runtime profile, pinned
base image tag and digest, and project revision (or explicit unavailable or
unresolved markers).

The historical M1.4 upstream was
`hpretl/iic-osic-tools:2025.01@sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`.
OpenVAF 23.5.0 rejects Verilog-A `transition()`. AMSForge preserves the
diagnostic and does not approximate it; M1.4's transient fixture is a
supported continuous voltage follower. M1.4 is pure-analog execution only.
Event scheduling, A2D/D2A synchronization, mixed-signal co-simulation, and
waveform correlation are later milestones.

## 5. Run the CI Profile with Compose

The Compose service builds `docker/Dockerfile.ci`, mounts the source tree at
`/workspace:ro`, mounts `artifacts/` at `/artifacts`, and runs
`amsforge env`:

```sh
revision=$(git rev-parse HEAD)
mkdir -p artifacts
inputs=$(python3 "${context}/docker/toolchain.py" input-digest --context "${context}")
AMSFORGE_TOOLCHAIN_IMAGE="localhost/amsforge-toolchain:${inputs}" AMSFORGE_REVISION="${revision}" docker compose -f docker/compose.yml build
AMSFORGE_REVISION="${revision}" docker compose -f docker/compose.yml run --rm amsforge-ci
```

The service is headless and does not start X11, VNC, noVNC, or an interactive
shell.

## 6. Build and Run with Podman

Podman must honor the same Dockerfile and mount contract:

```sh
context=$(sh docker/prepare-context.sh)
revision=$(git rev-parse HEAD)
mkdir -p artifacts
sh "${context}/docker/build-profile.sh" podman Dockerfile amsforge-dev "${context}" "${revision}"
sh "${context}/docker/build-profile.sh" podman docker/Dockerfile.ci amsforge-ci "${context}" "${revision}"
if [ "$(podman info --format '{{.Host.Security.Rootless}}')" = true ]; then
  podman_user='0:0'
else
  podman_user="$(id -u):$(id -g)"
fi
podman run --rm --read-only --user "${podman_user}" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-dev env
podman run --rm --read-only --user "${podman_user}" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-ci env
```

For rootless Podman, container UID/GID 0:0 maps to the invoking unprivileged
host user and preserves host ownership for files written through the artifact
bind mount. Rootful Podman uses the invoking host UID/GID explicitly. This
avoids requiring ID-mapped layer copies on storage configurations where they
are unsupported or expensive.

Launcher choice must not change parsing, AMS-IR, lowering, event ordering,
co-simulation, or verification semantics. Any Docker/Podman discrepancy is a
runtime integration defect, not a semantic variant.

## 7. Environment Manifest

`amsforge env` emits YAML fields for:

- `manifest_schema_version` and `runtime_profile`;
- `base_image` and `image_digest`;
- `python`, `ngspice`, `openvaf`, and `amsforge` identities;
- `project_revision`;
- `source_dirty_state` and `build_context_digest`;
- tool-manifest and locked-dependency hashes under `configuration_hashes`;
  and
- `validation_status`.

Missing, unresolved, or failed probes are retained as explicit values and set
`validation_status` to `incomplete`; fields are not silently omitted. Save
the manifest beside test, benchmark, and correlation artifacts. The checked-in
`docker/tool-manifest.yml` is an initial declaration, not a substitute for
executable-reported identities from a successful built-image run.

## 8. Tag and Digest Maintenance

Acceptance and release evidence must never use a floating image reference.
When updating the current shared native toolchain:

1. review the explicit Ubuntu tag and immutable OCI index digest;
2. update the authenticated apt snapshot and exact package pins deliberately;
3. keep native source/archive/patch/configure identities coherent across
   `docker/toolchain.lock.json`, `docker/ngspice/source.json`, and build helpers;
4. update the common runtime Dockerfile, validators, declarations and ADR when
   their supported identity contract changes; and
5. build and physically qualify both profiles and launchers, retaining native
   records, `amsforge env`, final sizes and sampled capacity evidence.

Historical IIC-OSIC reference changes require their own explicit tag/digest
review and fresh evidence; archived acceptance retains its recorded inputs.

A tag-only update is incomplete because a registry tag can move. A digest-only
record is also insufficient for human release identification; retain both.

## 9. Optional GUI or VNC Development

The current profiles use the headless `amsforge` entrypoint and contain no
GUI or VNC stack. Developers who later add optional graphical access must
confine it to the development/reference profile, document and test the exact
launcher separately, and preserve the same pinned image and artifact
provenance. Graphical access must not be required by `amsforge-ci`, automated
tests, or final MVP acceptance.

## 10. Dependency and License Boundary

The current Ubuntu/native toolchain is an execution dependency. Historical
IIC-OSIC-TOOLS and its bundled tools and PDKs are also execution dependencies,
not AMSForge semantic authorities. Their licenses and redistribution terms remain
independently applicable; the upstream repository license is not an umbrella
license for every bundled component. See `docker/README.md` for the current
notice-inspection command and upstream metadata locations.

## 11. M3.1 Co-Simulation Runtime

M3.1 runs the event session, synchronization coordinator, and analog adapter
inside the same pinned container. Docker and Podman only start the image.
The APIs are exercised with a deterministic test analog adapter; this is
not evidence of ngspice stop/resume or physical crossing accuracy.

The required acceptance command builds the pinned CI image from a clean
committed revision and runs the focused synchronization suite twice through
each launcher:

```sh
AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 PYTHONPATH=src \
  python -m pytest tests/integration/test_container_cosim.py -q
```

Both runs use a read-only root filesystem and `/workspace:ro`, a writable
`/artifacts` mount, and a bounded writable `/tmp` tmpfs. The test retains the
`amsforge env` manifest, derived image identity, launcher, revision, command,
and test output in its temporary artifact directory. A skipped or unavailable
launcher does not count as M3.1 acceptance. Real ngspice adapter execution
is covered by M3.2 acceptance.

## 12. M3.2 ngspice Shared-Library Acceptance

M3.2 uses the pinned ngspice-44.2 shared library inside the same container as
the DES and synchronization coordinator. `amsforge env` reports
`ngspice_shared_library`, verifies the exports required by the ctypes wrapper,
and reports `ngspice_shared_library_sha256`. A missing library, required
symbol, or hash tool makes the manifest incomplete without suppressing other
environment fields. The accepted library path is
`/foss/tools/ngspice/lib/libngspice.so`; its SHA-256 is
`0b4faf30b8627d345e91fb46062ad05e4283dfe0b7b2a112de80c38d58507ac0`.

The acceptance test builds the clean pinned CI image through Docker and
Podman, runs `tests/backend/run_ngspice_cosim.py` twice in each, and compares
the synchronization, event, assignment, and state artifacts byte-for-byte.
It retains the environment manifest, library identity/hash, image ID,
launcher, source revision, commands, and outputs under its temporary artifact
directory. The captured manifest can still report `validation_status:
incomplete` when an unrelated provenance input, such as a repository
dependency lock file, is unavailable; the shared-library identity is checked
independently. Source-level bridge compilation, full CDR execution, and
waveform correlation remain outside M3.2 acceptance.

## M3.3 Shared-Library Model Loading

The existing pinned CI image supports source-driven mixed simulation through
ngspice-44.2's shared-library `osdi` command. No additional simulator build is
required. `amsforge env` and run manifests record the selected library identity.
Mount `/workspace` read-only and `/artifacts` writable and provide
`/tmp:rw,nosuid,size=64m` as before. See MIXED_SIGNAL_CONFIGURATION.md and
ADR-013 for explicit model loading and the deck binding contract.

### Native arrival-sampling gate

Native mixed-signal execution, including the optional CP-PLL checkpoint,
requires explicit arrival snapshots from
ngspice's accepted capacitor-state voltage records. Backend endpoint selection
and binary64 time-stop normalization remain adapter responsibilities. The
snapshot is copied when an arrival is accepted; later callbacks or same-time
external-source updates cannot replace it. Missing vectors, unsupported direct
feedthrough, and UIC decks fail before successful publication.

Run the physical RC ramp/snapshot gate from a clean committed checkout:

```sh
AMSFORGE_REQUIRE_CONTAINER=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_sampled_voltage.py -q
```

Both pinned Docker and Podman runtimes are required. This component gate is
separate from the later complete 40 us loop acceptance.

In sampled runs, time-zero D2A outputs must match the deck's explicit DC
values. ngspice resume from its initial stop can recalculate the operating
point when those values change, which does not preserve the stated initial
capacitor snapshot. The adapter rejects that unsupported case; later physical
arrivals support ideal source updates. This restriction leaves legacy adapters
and runs without sampled bindings unchanged.

Project execution uses the shared-library `ngSpice_SetBkpt` capability while
ngspice is paused to force the next known DES boundary to become an accepted
integration point. A command-language time-stop condition alone can stop after
a computed event time. Missing forced-breakpoint capability fails explicitly.
The typed wrapper follows the official [ngspice shared-library manual](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf),
section 15.6.2.2. Backend roundoff normalization remains separate from physical
event grouping tolerance.


## Dedicated Shared-Library Storage Identity

The CI image now keeps the historical base ngspice executable and library,
while selecting `/opt/amsforge/tools/ngspice-storage/lib/libngspice.so` for
shared-library execution. Its frozen source, downstream patch, build arguments,
and binary identity are recorded by `docker/ngspice/source.json` and the
installed adjacent `.storage.json` manifest. The earlier acceptance hashes
above remain historical evidence.

Environment reporting resolves library symlinks and reports the actual binary
path and digest. `ngspice_storage_capability` and
`ngspice_storage_manifest_sha256` identify a verified bounded-storage build.
A library without this manifest can still support ordinary-history API use;
its storage fields report `not enabled`. A present invalid manifest reports
`unavailable` and makes environment validation incomplete. The executable's
`ngspice` version field continues to describe the unchanged base executable.

Streamed project execution requires verified `circuit-scoped-save-none-v2`
evidence and records the complete verified mapping in its run manifest under
`ngspice_storage_capability`. Verification rejects absent or malformed metadata,
duplicate JSON keys, unsupported build identities, and binary digest mismatch.
This identity check does not by itself prove physical or CP-PLL acceptance.

### OpenMP resume-worker default

The CI image sets `OMP_NUM_THREADS=1` in its runtime layer, after the dedicated
ngspice build. New Python resume workers therefore inherit a fixed OpenMP
default instead of a host-dependent team size. The native `spinit` file and
its initial circuit-setup setting remain unchanged. This environment variable
is a worker default, not a measurement of the entire process's thread count.
`amsforge env` and mixed project run manifests report `openmp_num_threads`;
manual overrides are recorded as supplied and remain subject to physical
acceptance. This setting does not change the source/patch/library identity,
waveform format, numerical tolerances, or timestep policy.

### Optional external CP-PLL closed-loop checkpoint

Set `AMSFORGE_CP_PLL_SOURCE_DIR` to a separately prepared adapted workspace
matching `benchmarks/cp_pll/external_sources.json`. Original and adapted models
are excluded from the current source tree; see `benchmarks/cp_pll/README.md`.

The compatibility checkpoint runs the explicitly adapted, noise-free loop for
40 us with no UIC. Docker and Podman each require two 10 ps nominal runs and one
2 ps convergence run. It enforces the frozen reference/correlation and lock
budgets, 1800 second per-run wall limit, and 512 MiB parent CLI RSS limit on
nominal runs; cgroup peak memory is recorded separately. Nominal assignment,
voltage, and sampled-voltage traces must match exactly across repeats and
launchers. Run:

```sh
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest \
  tests/integration/test_container_cp_pll_closed_loop.py -q
```

The accepted run identities and measured results are recorded in
`docs/acceptance/cp-pll-adapted-closed-loop.md`. This checkpoint validates the
adapted compatibility project; it does not claim original upstream PLL or
noise equivalence, or complete M4 CDR/MVP acceptance.

### External-input discontinuity capability

The fixed ngspice source build applies both hash-checked downstream patches
with zero fuzz. Alongside `.storage.json`, it writes a separate
`.discontinuity.json` beside the resolved native library. The latter binds
`external-discontinuity-v1` to the source, both patches, configure arguments,
and actual native digest. D2A adapters verify it before loading the transient.
No system-library fallback can silently qualify an older binary.

Run the mandatory native and compiled lifecycle gate in both launchers:

```sh
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest \
  tests/integration/test_container_ngspice_discontinuity.py -q
```

The gate alternates nominal/refined option readbacks in one process, preserves
compiled RC and phase state, and restores ordinary history after streamed
circuits. Upstream retains OSDI `dlopen` handles across `quit` and suppresses
reloading the same object; each new compiled circuit in this gate uses its own
byte-identical model file, matching separate project compilation outputs.
Repeated loading of the same OSDI object after quit is not qualified here.
Test-only native state observers and retry injection are excluded from the
production library. See [the measured record](acceptance/cdr-external-discontinuity.md)
for exact images, native digests, compatibility coverage and CDR results.

## Public release qualification

The public pull-request workflow runs host tests and distribution checks on
Python 3.11 and 3.12. The manual `Release qualification` workflow accepts a
full candidate commit SHA and defaults to package and broad checks only.
With `run_physical=true`, it adds Docker and Podman profile checks. CDR tests
are excluded from every CI pytest stage with `-k "not cdr"`; broad regression
also excludes the CDR-specific verification package. The `run_cdr` input,
dedicated CDR jobs, and profile CDR runs have been removed. The validator
checks the three required stages: packages, broad, and profiles. CDR tests
remain available for local execution. Broad defers the four profile image
smoke cases to the required profiles stage, where they run without the skip flag.
CP-PLL is an optional external benchmark outside required release qualification
under ADR-027. Full
qualification rejects missing test inventory,
unapproved skips, failed commands, and evidence from other revisions. Required
container runs use the pinned project image, a read-only source mount, no
network access during execution, and bounded writable scratch storage. Only
the exact optional host and external-source skips declared in `scripts/release/gates.json` are
accepted; any new skip reason requires review and an explicit policy update.

GitHub currently documents the standard public `ubuntu-24.04` runner as 4 CPU,
16 GB RAM, and 14 GB SSD. The M4.1 workflow records fresh disk and memory
measurements because image builds and retained CDR evidence may exceed that
storage budget. A successful workflow run and retained evidence are needed
before claiming runner capacity or release qualification. See the
[GitHub-hosted runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).

## Minimal toolchain provenance

`amsforge env` retains schema 1 and its existing fields, with additive
`toolchain_lock_sha256` and `toolchain_record_sha256` fields for the current
native runtime. Current complete status requires built-file hashes, source
lock and native input digest to agree. Historical IIC-OSIC manifests retain
their identities and mark these additive fields as not applicable. Existing
verification schemas and stored acceptance results are not rewritten.

The fixed compiler is built with Ubuntu's LLVM/clang 16.0.6 and Rust 1.75.0;
its static LLVM build requires the separately locked Polly development
package. The runtime retains no Rust/LLVM development toolchain or unrelated
EDA/PDK filesystem. See [the build guide](../docker/README.md) for the shared
profile sequence and [the historical guide](../docker/reference/README.md)
for reference reproduction.

The native record includes the resolved runtime Python executable path, actual
binary SHA-256, and observed version. The production library's storage,
discontinuity and crossing sidecars must match the recorded source/configure
contract and actual library digest before a common runtime can be accepted.
Current environment completeness also requires the production library selection;
historical baseline manifests retain their prior supported interpretation.
