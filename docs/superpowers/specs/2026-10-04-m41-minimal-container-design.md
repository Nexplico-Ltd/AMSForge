# M4.1 Minimal Container Design

Date: 2026-10-04
Status: Written specification approved by the owner on 2026-10-04.

## Intent and scope

The owner requested an AMSForge-specific image that does not derive from
IIC-OSIC-TOOLS, to reduce image size and make release qualification practical
on a standard hosted runner. This adds a container migration to the approved
M4.1 public release readiness design. Packaging, publication review, security
reporting, and publication authorization retain their existing scope.

The current local AMSForge images report approximately 14 GB each. Shared
layers mean this is not a sum of unique storage. The new implementation must
measure final image size, cold-build peak storage, and retained test evidence
separately. No successful standard-runner qualification has been recorded.

The proposed change affects the execution environment and provenance contract.
Compiler semantics, supported constructs, golden data, numeric tolerances,
ngspice patches, and physical acceptance criteria remain governed by their
existing specifications.

## Selected approach and alternatives

Build the required native tools directly in dedicated builder stages based on
a small, immutable Ubuntu 24.04 image. Assemble a headless runtime containing
Python, AMSForge, OpenVAF, ngspice, their required libraries, provenance probes,
and license notices. The development and CI profiles share the native tool
builds and Python dependency lock. Both contain the existing verification tools;
GUI, VNC, PDKs, unrelated EDA tools, and Rust/LLVM build toolchains are excluded
from the final runtime.

Copying binaries from IIC-OSIC-TOOLS could produce a smaller final image, but
would retain the large upstream pull and its build-storage requirement. Keeping
the current image and buying a larger runner would address capacity while
retaining the download and dependency burden. Direct tool builds are selected
because they address both the final image and the upstream dependency boundary.

Use multi-stage builds to separate native construction from runtime assembly.
A shared toolchain Dockerfile and common runtime assembly must prevent the two
profiles from independently defining compiler or simulator versions. Preserve
the existing public build entry points where practical; document any required
build invocation changes explicitly. Docker and Podman must consume the same
locked inputs and support the documented build sequence.

## Locked native and Python inputs

Introduce a machine-readable toolchain lock containing the base tag, immutable
base digest, target architecture, source URLs and commits, archive checksums,
compiler/build dependency versions, configure options, and license locations.
Resolve and verify these identities during implementation before native builds
are accepted. Downloads must fail closed on a checksum mismatch. Floating
image tags or source branches cannot supply acceptance evidence.

Initial qualification targets Linux amd64. Other architectures are unsupported
until separately built and physically qualified; an unsupported architecture
must fail clearly during the build.

Preserve the OpenVAF source identity already recorded by the reference image:
`2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f`, with executable version 23.5.0.
Build this commit in a separate stage with explicitly locked compatible Rust
and LLVM dependencies. A compiler build failure is an infrastructure blocker;
substituting another OpenVAF revision requires an explicit design amendment and
fresh physical qualification. Native build parallelism remains bounded to two
jobs. Measure builder storage because Rust/LLVM requirements can dominate the
cold-build footprint even when the final image is small.

Use ngspice revision `80d22fc802557f8068d83637be905e1536e1c2a4` and the existing
verified source archive. Build a baseline executable and baseline shared
library for the existing analog workflows and historical negative tests.
Separately build the production shared library using all three existing
hash-checked patches and the exact configure contract in
`docker/ngspice/source.json`. Preserve OSDI, XSPICE, KLU, bounded storage,
external discontinuity, and crossing-refinement capabilities. Preserve
`OMP_NUM_THREADS=1`, the production library path, and its capability sidecars.
Do not replace the production library with a distribution ngspice package.

Retain the current Python 3.12.3 runtime target and `requirements.lock` pins.
Record the actual Python binary identity. Installing operating-system packages
must use a reproducible repository snapshot and explicit version records;
apt installation time is not a substitute for dependency identity. Preserve
required operating-system and native notices in the assembled image.

## Runtime and provenance contract

Keep `amsforge-dev` and `amsforge-ci`, the installed CLI entrypoint,
`/workspace` as the read-only source mount, and `/artifacts` as the writable
output mount. Execution remains headless, with network disabled during
qualification and bounded writable scratch storage. Preserve Docker host
UID/GID handling and rootless Podman ownership handling.

Use `/opt/amsforge/tools` for native tool installations. Include runtime
libraries and the small command-line utilities actually used by the CLI,
manifest verification, and tests, including symbol and checksum inspection.
Determine dynamic dependencies from the built artifacts, verify that none are
missing, and exercise compiler invocation with an arbitrary runtime UID.
Any required OpenVAF runtime data must be copied with the executable.

Update `amsforge env` and manifest validation to recognize the locked new base
and toolchain identities instead of hard-coding the IIC-OSIC identity. Preserve
all existing source, profile, configuration, native capability, and artifact
hash fields. Validate against the tracked toolchain lock; environment variables
alone cannot establish that a toolchain is qualified. A different native binary
hash is expected after rebuilding and must be recorded, not represented as the
historical binary identity.

Historical manifests and acceptance records retain their recorded image and
binary identities. Preserve verification of supported historical schemas and
records. Do not rewrite old evidence to describe the new environment.

## Compatibility and capacity acceptance

Contract tests must cover lock validation, failed checksum and unsupported
architecture paths, complete manifest identity, the absence of runtime build
toolchains, and required native capabilities. Review existing container tests
before updating their base and path expectations.

Build both profiles with Docker and Podman from clean exported source contexts.
Verify the installed CLI, environment inspection, source readability, artifact
ownership, analysis, IR and backend compilation, and supported simulation
flows. Run the complete release gates at one candidate revision, with required
physical checks unable to skip.

Compare new CP-PLL and CDR results with the accepted reference criteria using
the existing tolerances. Compare deterministic observations across launchers
and profiles. Preserve nominal repeats and refined CDR runs. Legacy negative
characterization must still use the intended baseline library. Passing host
or packaging tests cannot establish native compatibility.

The initial final-image budget is at most 2 GiB uncompressed per profile,
measured from launcher image inspection. This is an engineering acceptance
budget, not a prediction of the eventual size. A budget failure requires an
explicit explanation and a reviewed adjustment rather than silently dropping
runtime capabilities or tests.

On the selected standard hosted runner, record available storage and memory
before builds, pull/build elapsed time, peak filesystem usage during builds
and tests, final image sizes, and free storage after evidence collection. The
complete required stages must pass without disk exhaustion or manual cleanup
of unrelated runner content. Final-image size alone cannot satisfy this gate.
Docker and Podman jobs may run on separate fresh standard runners, while the
required stages remain sequential. A shared native image may be reused within
a job only when its lock, revision independence, and identity are recorded.

## Integration into M4.1

Implement the migration before treating the current release workflow as a
qualified public-runner configuration. Update ADR-009 through an explicit
superseding decision, PRD Section 6, architecture and container documentation,
manifest policies, release inventory, and affected tests in the same migration.
The superseding decision becomes accepted when the written specification is
approved; until then the current accepted environment contract remains active.

Keep the existing IIC-OSIC identity as historical reference evidence. Retain a
documented way to reproduce that reference while assessing the migration;
IIC-OSIC must not be a build input of the new required profiles. The reduced
component inventory narrows the image notice review but does not resolve
outstanding benchmark rights or downstream patch attribution.

Acceptance records must distinguish local checks from actual hosted-runner
qualification. Public workflow execution and publication remain governed by
the previously agreed authorization boundary. M4.1 remains incomplete until
its publication and public qualification requirements pass.

## Implementation review and handoff

Likely changes include the profile Dockerfiles, a common native toolchain
Dockerfile and lock, native build helpers, environment probes, manifest
validation, Compose/build instructions, release workflows, container tests,
ADR-009's successor, PRD Section 6, and release documentation.

Review this specification for the tool identities, baseline/production split,
2 GiB final-image budget, Linux amd64 scope, historical verification behavior,
and cold-build capacity gate. After written-spec approval, amend the existing
implementation plan with explicit migration tasks and their verification
commands before resuming product or workflow implementation.
