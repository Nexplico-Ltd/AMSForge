# Nix as the Primary Development Environment

Date: 2026-12-19
Status: Draft, awaiting owner approval

## Intent

Run AMSForge development, tests and qualification on the host through the Nix
environment at `../nix-env` until the remaining milestones (v0.9 onward) are
complete. Docker and Podman are not used during that period. The motivation is
faster iteration and freeing the container runtimes.

## Goals

- A committed `flake.nix`/`flake.lock` in this repository builds every tool the
  project depends on, from the same hash-verified sources and patches the
  container build uses.
- A wrapper, `scripts/nix-run`, runs any command (pytest, `amsforge`, cargo)
  inside that environment from the repository root.
- Tool locations are resolved through `AMSFORGE_TOOLS` instead of the fixed
  `/opt/amsforge/tools` prefix, with the old path kept as the default.
- ADR-037 records the decision and the status of the Docker/Podman gates.

## Non-goals

- Removing or editing the Dockerfiles, `docker/`, or container documentation.
- Changing language semantics, solver tolerances, golden data or ngspice patches.
- Using the nix environment for release publication.

## Anti-goals

- Silently substituting ngspice-45 or any unpatched build for the pinned 44.2.
- Treating a nix-qualified result as a Docker/Podman result.
- Making `nix` a hard requirement for users who install via containers.

## Constraints

- `source.json` and the four patch digests in `docker/ngspice/` stay the single
  source of truth; the flake must verify them, not duplicate them.
- ngspice is configured with `--with-ngshared --enable-xspice --enable-osdi
  --enable-klu --without-x` at upstream revision `80d22fc8...`. The configure
  prefix is hard-coded to `/opt/amsforge/tools/ngspice-storage` in
  `docker/ngspice/build.sh`, `backends/ngspice/storage.py`,
  `inspection_policy.json` and `mixed_simulate.py`; 57 files mention
  `/opt/amsforge`.
- `../nix-env/nix` is bind-mounted at `/nix`; do not move it.
- Nix is single-user (2.36.0); the store has about 211 GB free.

## Approaches considered

1. **Own flake in this repository (chosen).** Patches, source lock and
   derivations live together and cannot drift. Cost: a path-resolution change.
2. Flake and lock kept in `../nix-env`, as CktForge does. Rejected: derivations
   would live apart from the patches they consume.
3. Build with nix, then symlink into `/opt/amsforge/tools`. Rejected: needs root
   and makes provenance records name a location that is not the real one.

Ngspice choice (owner decision): build the patched 44.2 as a nix derivation.
Alternatives rejected: nix ngspice-45 as is (forces requalification and loses
the patches); host build outside nix (less reproducible).

## Design

**Packages (in order of delivery)**
1. `ngspice-amsforge`: fetches the pinned tarball, checks its SHA-256 against
   `source.json`, applies the four patches with `--fuzz=0`, builds the shared
   library with the configure flags above. A check phase fails if any patch
   digest differs from the lock.
2. `ngspice-baseline`, `libfst` (pinned commit `5186181...`, archive SHA-256 in
   the container docs): same pattern.
3. `devShell`: Python 3.12, Rust toolchain, the packages above, and the existing
   `../nix-env/venv` where useful. Exports `AMSFORGE_TOOLS`.
4. `openvaf`: separate, later step. Needs the two OpenVAF patches and a
   compatible LLVM; if nixpkgs cannot provide one, it is built from source as a
   fixed-output derivation and may take long. Until it lands, OpenVAF-dependent
   tests are reported as skipped for that reason, never as passed.

**Path resolution.** A single helper reads `AMSFORGE_TOOLS`, falling back to
`/opt/amsforge/tools`. The four hard-coded sites above use it. Tool identity
records keep the real resolved path and the nix store hash, so provenance stays
truthful. Library layout inside the nix output mirrors
`ngspice-storage/lib/libngspice.so` so the loader logic is unchanged.

**Wrapper.** `scripts/nix-run <cmd>` sets `PATH`, `AMSFORGE_TOOLS` and the
`/nix` mount check, then execs the command inside `nix develop`. It fails with a
clear message if `/nix` is not mounted.

**Qualification.** First step after the ngspice derivation builds: the existing
M8.1 capability inspection (`scripts/qualify-m81-inspection.py`) must report the
same capabilities as the container binary, and the ngspice-related unit tests
must pass. Results are labelled `environment: nix`.

**ADR-037.** Accepted on 2026-12-19. Nix is the primary environment until all
milestones are complete. Docker/Podman gates in earlier ADRs are suspended, not
satisfied. A final container requalification is required before any release.

## Left to the builder

- Exact nixpkgs revision (pin it in `flake.lock`).
- Whether the helper lives in `src/amsforge` or `scripts/`.
- OpenVAF build strategy once LLVM availability is known.

## Risks

- Byte-identical results versus the container binary are expected but unproven:
  a different compiler and libc may change floating point. If outputs differ,
  that is reported, and tolerances and goldens are not touched.
- Nix-built libngspice may need `rpath` handling for `ctypes` loading.
