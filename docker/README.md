# AMSForge Container Profiles

M6.2 adds pinned libfst with headless writer/readback helpers under
`/opt/amsforge/tools/fst`. Its source archive, helper sources, installed binaries,
and MIT/bundled compression notices are part of native build identity. No GTKWave
GUI or additional Python native extension is installed. See
[`native/fst/README.md`](../native/fst/README.md) for the private protocol.

The required development and CI profiles use a common AMSForge native runtime
built directly from this immutable Ubuntu 24.04 identity:

```text
docker.io/library/ubuntu:noble-20241015@sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295
```

The initial platform is Linux amd64. `docker/toolchain.lock.json` records the
Ubuntu snapshot, exact direct packages, native source/archive checksums,
OpenVAF Cargo.lock and build patch identities. Unsupported architectures and
checksum mismatches fail explicitly. The final image budget is 2 GiB per
profile; actual compatibility and capacity status is recorded in the migration
acceptance record when qualification runs. The old MVP evidence describes the
historical reference image and does not establish qualification of these builds.

The OpenVAF call-expression equality correction is independently pinned by
`gvn_patch_sha256`. Its source patch and six passing direct optimizer regression
tests are installed under `tools/openvaf/share` and bound into the native record.
Missing or altered correction bytes and zero-test logs are rejected. This fixes
incorrect merging of distinct pure calls on hash-table collisions; it does not
change numerical policies or qualify historical images retroactively.

A third downstream patch, `openvaf-idt-initial-condition.patch`, is pinned by
`idt_patch_sha256` and installed beside it (ADR-038). It makes native
`idt`/`idtmod` honour the initial condition and wrap without divergence. Images
built before it do not contain it.

## Common native runtime and profiles

`docker/toolchain/Dockerfile` separates native construction from runtime
assembly. Rust/LLVM and native construction tools stay in the builder stages.
The runtime carries OpenVAF 23.5.0, baseline ngspice executable/shared library,
the production patched library, Python 3.12.3, required dynamic libraries,
provenance utilities and component notices. Both profiles install the same
application and `requirements.lock` using `--no-deps --no-build-isolation`.
`OMP_NUM_THREADS=1` is inherited from the common native runtime.

The baseline library is
`/opt/amsforge/tools/ngspice-baseline/lib/libngspice.so`; the production library
remains `/opt/amsforge/tools/ngspice-storage/lib/libngspice.so`. Production
capability sidecars remain bound to the exact binary and existing ngspice
source/patch/configure identities. Historical negative tests select the
baseline explicitly.

`docker/build-profile.sh` invokes `docker build` or `podman build` for the
common runtime and then the selected profile. Its local native image tag is
keyed by native build inputs, independent of application revision. Profile
The wrapper supplies `AMSFORGE_REVISION` and a clean source state. Profile
assembly verifies the copied application lock against the actual native
record and checks the native input digest; a mutable local tag alone cannot
establish qualification. Runtime inspection verifies those bindings again.
The built record retains complete dpkg inventories and file hashes.

## Docker

Build both profiles from a clean exported tracked snapshot:

```sh
context=$(sh docker/prepare-context.sh)
revision=$(git rev-parse HEAD)
mkdir -p artifacts
sh "${context}/docker/build-profile.sh" docker Dockerfile amsforge-dev "${context}" "${revision}"
sh "${context}/docker/build-profile.sh" docker docker/Dockerfile.ci amsforge-ci "${context}" "${revision}"
```

Inspect each installed profile with explicit source and output mounts:

```sh
docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,size=1g --user "$(id -u):$(id -g)" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-dev env
docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,size=1g --user "$(id -u):$(id -g)" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-ci env
```

Compose requires the common runtime to have been built first and its exact
input-keyed local tag supplied:

```sh
inputs=$(python3 "${context}/docker/toolchain.py" input-digest --context "${context}")
AMSFORGE_TOOLCHAIN_IMAGE="localhost/amsforge-toolchain:${inputs}" AMSFORGE_BUILD_CONTEXT="${context}" AMSFORGE_REVISION="${revision}" AMSFORGE_UID="$(id -u)" AMSFORGE_GID="$(id -g)" docker compose -f docker/compose.yml build
```

## Podman

Use the same snapshot, revision and profile Dockerfiles:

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
podman run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,size=1g --user "${podman_user}" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-dev env
podman run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,size=1g --user "${podman_user}" --volume "${context}:/workspace:ro" --volume "$PWD/artifacts:/artifacts" amsforge-ci env
```

Docker uses the host UID/GID. Rootless Podman maps container root to the
invoking host user and uses `--user 0:0`; rootful Podman uses the host UID/GID.
Smoke tests verify source readability and actual output ownership. `/workspace`
is read-only and `/artifacts` is writable. Execution requires no graphical
session and disables network access during qualification.

## Dependency and License Boundary

The Ubuntu packages, OpenVAF, ngspice and Cargo dependencies retain their own
terms. The final runtime retains native notices under
`/opt/amsforge/tools/*/share` and distribution notices under `/usr/share/doc`.
The fixed source archives, patches, Cargo.lock and recorded build dependencies
provide the inputs for source reproduction. This release provides build
instructions; it does not publish container images. Anyone distributing their
built images must review all included components and applicable source and
notice obligations.

IIC-OSIC-TOOLS is an execution dependency of the historical reference, retained
under `docker/reference/`. Its repository license does not cover all bundled
tools, PDKs, models, or data. Historical notice locations include
`/tool_metadata.yml`, `/usr/share/doc`, `/foss/tools` and `/foss/pdks`; these
remain relevant to redistribution of the historical image. It is not a build
input of the new required profiles. See `docs/release/third-party-inventory.md`
for open publication findings.

Host tests use `requirements-test.txt`; container build/runtime/test pins use
`requirements.lock`. Change pins deliberately and requalify both profiles.
