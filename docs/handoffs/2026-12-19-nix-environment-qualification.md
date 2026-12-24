# Nix Environment Qualification (ADR-037)

Date: 2026-12-19. Environment label: `environment: nix`. This is not a Docker or
Podman result.

## Usage

```sh
scripts/nix-run python -m pytest -q          # tests inside the nix shell
scripts/nix-run python -m amsforge ...       # CLI inside the nix shell
```

`/nix` must be mounted (bind of `../nix-env/nix`). The shell exports
`AMSFORGE_TOOLS` (a directory laid out like `/opt/amsforge/tools`), the
shared-library variables the containers set, and prepends the FST helpers and
baseline ngspice to `PATH`. Cargo comes from the host rustup so that each
crate's `rust-toolchain.toml` pin (1.75.0) is honoured.

## Rust runtime and cosim worker

Run once (and after changing `native/`): `scripts/nix-run scripts/nix-setup-rust`.
It creates the git-ignored `.nix-state/` (override with `AMSFORGE_NIX_STATE`):
a venv that sees the shell's packages, the pinned `maturin==1.8.3` wheel (fetched
with curl and SHA-256 checked, because pip's own downloader stalls on some
networks), the `amsforge-rust-runtime` wheel built by
`scripts/release/build_rust_runtime.py`, and the worker built by
`scripts/release/build_cosim_worker.py`. Both use the host rustup toolchain 1.75.0
(`RUSTUP_TOOLCHAIN`), so compiler-pin identity checks pass. `scripts/nix-run`
then activates the venv and sets `AMSFORGE_NATIVE_COSIM_WORKER`; without
`.nix-state` it prints a hint. Builds are `environment: nix` and are not the
qualified container artifacts.

## What is built from the repository flake

| Package | Source of truth | Verified by |
|---|---|---|
| `ngspice-amsforge` (patched 44.2) | `docker/ngspice/source.json` + 4 patches | patch digests at build, `verify_storage_capability`, `qualify-source-cross.py` in install check |
| `ngspice-baseline` | `docker/toolchain.lock.json` | version banner, no patch manifests |
| `openvaf` 23.5.0 | `docker/toolchain.lock.json`, `docker/toolchain/*.patch`, `nix/openvaf-Cargo.lock` | source/Cargo.lock/patch digests at build; `mir_opt call_equality` (6 passed) log retained |
| `amsforge-root` | the four packages above | `/opt/amsforge`-style tree plus `toolchain-record.json` from the unchanged `docker/toolchain.py record`; `verify-environment` passes in the shell |
| `libfst` + FST helpers | `docker/toolchain.lock.json`, `native/fst` | `share/fst-identity.json` digests |

## Results

- `tests/nix` (9 tests) and `tests/runtime/test_toolpaths.py` (5 tests) pass.
- Full suite via `scripts/nix-run python -m pytest -q`: 3381 passed, 526 skipped,
  54 failed, 16 errors (17 minutes). After fixes in this branch (license headers
  on new tests, `AMSFORGE_TOOLS` isolation in one existing test, `pip`/`wheel` in
  the shell) six of those pass. The remaining 64 are not defects in the code:
  - 55 in `tests/container` and `tests/integration/test_container_*` require
    Docker or Podman images (`docker/prepare-context.sh`, installed images).
    These gates are suspended by ADR-037.
  - 9 (`tests/performance/test_workloads.py`, `test_event_compat.py`,
    `tests/verification/test_evidence.py`) needed the default native Rust runtime;
    they pass after `scripts/nix-setup-rust` (see above).
- No tolerance, golden file or ngspice patch was changed.

With OpenVAF, the Rust runtime and worker installed (`scripts/nix-setup-rust`) the
full suite is 3762 passed, 168 skipped, 45 failed, 12 errors (22 minutes):

- 55 failures/errors are the container-gated tests in `tests/container` and
  `tests/integration/test_container_*` (ADR-037 suspends them).
- 1 is `tests/backend/test_cdr_native_vco.py`, the raw native `idt`/`idtmod`
  capability gate ("unexpected native VCO transition count 500", expected 4). This is
  the documented ADR-020 limitation, not a nix defect: in `docs/acceptance/
  cdr-source-execution.md` the pinned Docker profile (OpenVAF 23.5.0, ngspice 44.2)
  already returns 0.0000199 instead of 0.6000199 at the first transient point and
  diverges to +/-1.0005322e12 near 1.008 ns. The nix toolchain reproduces both
  numbers exactly, and ngspice 43, 44.2 and 45 all give the same waveform with the
  same OSDI file, so the cause is in the generated OSDI or its transient `idt`
  state initialisation, not in our ngspice patches. The backend avoids it by lowering
  circular integrals to `u=c+idt(f,0.0)` plus modulo. The test stays red as a
  deliberate blocked-capability gate; a real fix would be a new downstream
  OpenVAF/ngspice patch, which needs an ADR.
- `tests/integration/test_cdr_physical.py` failed under nix only because `amsforge
  verify` requires container-style provenance (`runtime_profile`, `base_image`,
  `image_digest`, `project_revision`). The nix shell now exports
  `AMSFORGE_RUNTIME_PROFILE=amsforge-nix`, `AMSFORGE_BASE_IMAGE=nix:nixpkgs-<rev>+
  llvm16-<rev>`, `AMSFORGE_BASE_IMAGE_DIGEST=sha256:<sha256 of the nix root's
  toolchain-record.json>` and `AMSFORGE_REVISION=<git HEAD>` (plus the dirty
  state). With these the test passes under nix (three 4.096 us runs, six-family
  correlation, repeat determinism; 284 s). The digest identifies the nix tool
  closure, not a container image, and `environment: nix` results stay labelled.

(Totals above are from the full run before this change; `test_cdr_physical.py` now
passes in isolation, which moves one failure out of the list.)

`amsforge backend inspect ngspice` against `nix build .#amsforge-root`
(`opt/amsforge`) now reports every required check as pass (identity, build record,
header, models, four patch capabilities, composition inputs and all ADC/DAC/DFF/
lifecycle/OSDI probes); only the optional `ngSpice_Raw_Evt`/`ngSpice_Decode_Evt`
symbols are unavailable, as in the container policy.

## Known limitations

- OpenVAF is built with LLVM 16 and Rust 1.77.2 from a second, older nixpkgs pin
  (`nixpkgs-llvm16`); the container used Ubuntu's Rust 1.75. The compiler output
  depends on LLVM 16 and the two patches, but it is not proven byte-identical to the
  container binary.
- `nix/openvaf-Cargo.lock` is a committed copy of OpenVAF's lock (digest asserted
  against `cargo_lock_sha256`), needed because git crates cannot be vendored by hash.
- The nix toolchain record is schema-identical to the container record, but its
  package lists (`toolchain/build-packages.txt`, `runtime-packages.txt`) are nix store
  closures instead of apt packages, and it records the nix Python interpreter.
  `scripts/nix-run`/`AMSFORGE_TOOLS` still use the linked tools; the inspection and
  record checks use `nix build .#amsforge-root` (`opt/amsforge`).
- The Rust runtime and worker need host rustup with toolchain 1.75.0, network for
  crates (the release scripts use `--locked`), and are rebuilt by hand with
  `scripts/nix-setup-rust`.
- Python packages come from nixpkgs (locked by `flake.lock`), not
  `requirements.lock` pins; byte-identity with container outputs is unproven.

## Suggested next tasks

1. (Done: ADR-038 adopted the OpenVAF patch; `test_cdr_native_vco.py` passes under nix. Remaining: rebuild container images before release, and decide whether to retire the ADR-020 lowering.) Original item: decide (ADR) whether to patch OpenVAF/ngspice so raw native `idt`/`idtmod`
   honours its initial condition and modulus wrap, which would turn the native VCO
   gate green.
