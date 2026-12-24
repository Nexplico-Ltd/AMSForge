# Third-Party Code, Data, Tools and Container Inventory

**Status:** In progress; publication is blocked by the open rights findings.
**Review date:** 2026-10-04
**Release scope:** GitHub source repository and separately built AMSForge wheel/sdist. No AMSForge container image is published by this release.

| Component | Origin and version | License evidence | Changes or use | Included in release artifacts | Disposition |
| --- | --- | --- | --- | --- | --- |
| AMSForge application, tests, CDR reference implementation and generated CDR reference data | Nexplico Ltd.; versioned in the reviewed repository | Root Apache-2.0 LICENSE and NOTICE; source headers | Repository code and internally generated frozen data | Source repository; runtime modules in wheel/sdist | Retain existing notices and frozen provenance. |
| `lark` | PyPI; runtime requirement `lark>=1.2,<2`, qualified pin `1.3.1` | Installed package metadata and packaged MIT license | Parser dependency | Not vendored; users install it as a separate dependency | No third-party source is copied into AMSForge artifacts. Verify actual dependency lock and installation at release. |
| `PyYAML` | PyPI; runtime requirement `PyYAML>=6.0.2,<7`, qualified pin `6.0.2` | Installed package metadata and packaged MIT license | Runtime dependency (probe configuration parsing) | Not vendored; users install it as a separate dependency | No third-party source is copied into AMSForge artifacts. |
| `setuptools`, `pytest`, `iniconfig`, `packaging`, `pluggy`, `Pygments` | PyPI; exact versions in `requirements.lock` | Installed distribution metadata reports MIT, Apache-2.0 OR BSD-2-Clause, or BSD-2-Clause as applicable; license files are present in the distributions | Build and test environment; not AMSForge runtime dependencies | Not vendored into the wheel or sdist; installed separately in build/test environments | Preserve exact lock. Validate license metadata against the locked release environment, not an unrelated host install. |
| External upstream/adapted CP-PLL Verilog-AMS models | `aporiachip/cp-pll-verilogams`; pinned identity and file hashes in `benchmarks/cp_pll/*provenance.json` and `external_sources.json` | Upstream README states MIT; no standalone license file at the pinned revision | Optional compatibility input supplied separately through `AMSFORGE_CP_PLL_SOURCE_DIR`; no submodule or automatic acquisition | Excluded from the current tracked source tree, wheel, and sdist; historical Git commits still contain copies | **Current-tree exclusion complete; historical publication scope remains blocking.** Obtain adequate rights evidence for intended public refs or exclude affected history from the initial public snapshot. |
| CP-PLL benchmark infrastructure and independent reference data | AMSForge-authored testbenches, measurement/reference code, fixed independent data and provenance | Root Apache-2.0 LICENSE and NOTICE; independently authored reference provenance | Retained to exercise optional external sources and independent capacitor checks | Source repository; excluded from runtime distributions | Preserve frozen references and numerical criteria. Retention of this infrastructure does not grant rights to external models. |
| ngspice downstream patch set | `imr/ngspice`, revision `80d22fc802557f8068d83637be905e1536e1c2a4`; source archive and patch SHA-256 values are in `docker/ngspice/source.json` | Pinned upstream `COPYING` assigns Modified BSD to all eight touched paths. The owner confirmed on 2026-10-10 that the patches were authored for AMSForge. Original contributions use the root Apache-2.0 license; upstream terms and header notices are retained in `docker/ngspice/NOTICE.md`. | Three patches modify shared-library lifecycle, external-input discontinuity handling, and voltage-crossing refinement. The native source archive is downloaded during a container build. | Patch text and build scripts are in the GitHub source repository; modified ngspice source and compiled binaries are not included in the wheel/sdist or published as an AMSForge image | **Resolved for the proposed patch source distribution.** Retain `docker/ngspice/NOTICE.md` with the patches and preserve upstream source headers and build-retained notices. Final artifact review remains required. |
| OpenVAF downstream patch set | `dwarning/OpenVAF`, revision `2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f`; patch SHA-256 values are in `docker/toolchain.lock.json` | The pinned upstream source is GPL-3.0. `openvaf-clang.patch` reproduces an IIC-OSIC build change; `openvaf-gvn-call-equality.patch` and `openvaf-idt-initial-condition.patch` were added in this repository (`a6cf974`, `ce67bd4`) | Build portability, call-equality correction, and `idt`/`idtmod` initial-condition correction. The patches contain upstream context and removed upstream lines | Patch text is in the GitHub source repository; excluded from wheel/sdist | **Resolved for patch source distribution.** On 2026-12-24 the owner confirmed that the two patches were written for AMSForge and approved GPL-3.0 for all three. Retain `docker/openvaf/NOTICE.md` and `docker/openvaf/COPYING` with the patches. |
| libfst | `gtkwave/libfst`, revision `518618135dea24344fb5499132e1d0da2e80dd7a`; archive SHA-256 in `docker/toolchain.lock.json` | MIT, with notices for incorporated libraries, retained as `/opt/amsforge/tools/fst/share/LICENSE` | Built in the user-built image and linked by the FST helper programs | Not bundled in wheel/sdist; no AMSForge image is published | Retain the notice in built images. |
| Rust crates of `native/event-runtime` and `native/cosim-worker` | crates.io; exact versions in each `Cargo.lock` | Declared licenses in each `dependencies.json`: every third-party crate offers MIT or Apache-2.0 terms; one crate in each list additionally carries Unicode-3.0 | Dependencies of the optional native components | Not vendored in the repository, wheel or sdist; no native binary is published by this release | Re-review if a native wheel or worker binary is ever published: binaries must carry the crate notices. |
| Case-folding table `native/cosim-worker/src/ngspice/casefold.rs` | Generated from CPython 3.12.3 `str.casefold`, Unicode 15.0.0 | `native/cosim-worker/UNICODE-NOTICE` retains the Debian CPython copyright file | Generated data in the native worker | GitHub source repository; excluded from wheel/sdist | Retain the notice. |
| Nix build inputs | `flake.nix`, `nix/`; `nix/openvaf-Cargo.lock` is the upstream OpenVAF lock file | Upstream OpenVAF terms for the lock file; root Apache-2.0 for AMSForge files | Optional build environment | GitHub source repository; excluded from wheel/sdist | Keep the lock file unmodified; its hash is checked against `docker/toolchain.lock.json`. |
| OpenVAF executable | Fixed source `23.5.0` / `2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f`; hashes in `docker/toolchain.lock.json` | Source GPL-3.0 LICENSE and upstream copyright notices are retained under `/opt/amsforge/tools/openvaf/share/` in the user-built image | Built from source with the recorded clang portability patch; invoked inside both profiles | Not bundled in Python distributions; no AMSForge image is published | Retain notices, Cargo.lock and source reproduction instructions. Qualification and redistribution review remain required. |
| ngspice executable, shared libraries and patched build output | Baseline executable/shared library and production shared library built from the fixed source and recorded patches | Upstream source `COPYING` and notices apply to the relevant components; image contents retain upstream notices | Simulation toolchain and backend adapter | Not bundled in wheel/sdist; no AMSForge image is published | Build instructions identify the base image and source. Users must review their own redistribution obligations if they redistribute derived images. |
| IIC-OSIC-TOOLS base image and bundled tools/PDKs | `docker.io/hpretl/iic-osic-tools:2025.01`, immutable OCI index digest in `docker/README.md` and `docs/CONTAINER_RUNTIME.md` | Upstream metadata and per-component notices/terms inside the image; upstream project license is not an umbrella license | Historical reference environment; the new required profiles build directly from Ubuntu and fixed native sources | Referenced by public build instructions; image layers are not included in AMSForge release artifacts or published by AMSForge | No derived image distribution is planned. Keep component-level notice warnings in container documentation. |
| Historical CDR reference archive | Generated, preserved AMSForge reference bundle; provenance and previous bundle history are tracked beside it | AMSForge provenance and repository notices | Retains earlier reference bytes for audit history | GitHub source repository; excluded from wheel/sdist | Preserve unchanged. Not a compiled executable or third-party source archive. |

## Required follow-up

1. Current source excludes copied CP-PLL models. Resolve the copyright-holder/notice gap for historical commits in intended public refs, or publish an initial snapshot excluding affected history. Preserve the external adapted workspace and historical evidence privately.
2. Preserve the recorded ngspice patch attribution and distribute `docker/ngspice/NOTICE.md` with the three patches. Re-review the disposition if the patch contents or native distribution scope changes.
3. Capture actual license/notice evidence for OpenVAF and bundled tools from the exact pinned image used by the public qualification run.
4. Reconcile locked package license metadata against the exact build/test container versions and capture the dependency/artifact manifest.
5. Re-run the inventory when the final distribution member list and intended public refs are fixed.

This inventory identifies engineering review evidence and outstanding work; it is not legal advice or a legal conclusion.

## Minimal toolchain migration inputs

The new required profiles are being migrated to Ubuntu Noble's official
`noble-20241015` image and the authenticated `20250115T000000Z` Ubuntu package
snapshot. `docker/toolchain.lock.json` records the immutable image digest,
direct build/runtime package versions, source and archive identities, and
notice paths. Apt signature verification remains enabled; the exact hashed
CA certificate package bootstraps TLS before snapshot installation. Full
installed dpkg inventories are captured in the built toolchain record.

The fixed OpenVAF source archive contains GPL-3.0 licensing and the upstream
`copyright/` notices. Its Cargo.lock retains checksums for registry crates and
the fixed salsa Git revision. The `openvaf-clang.patch` reproduces the
reference image's build portability change, from the official
[IIC-OSIC build script](https://github.com/iic-jku/IIC-OSIC-TOOLS/blob/2025.01/_build/images/openvaf/scripts/install.sh).
The patch and Cargo.lock hashes are independently recorded. LLVM/clang 16.0.6
and Rust 1.75.0 match the inspected reference environment's reported versions.
The source archive and component notices must accompany built-image source
reproduction guidance; this release still does not publish container images.

Input acquisition and validation do not establish native compatibility.
The local common-runtime build retains notices and complete dependency
inventories. Profile physical results and standard runner capacity still require
qualification. Existing
benchmark attribution remains open. The subsequent ngspice patch disposition
is recorded below.

## Pinned ngspice patch file evidence

Engineering review covers the verified source archive for
`80d22fc802557f8068d83637be905e1536e1c2a4` with SHA-256
`bb906feedef965b08937d779c510d0db6a8a1cbcc28b3ea3e53db70ab520921d`.
The upstream `COPYING` SHA-256 is
`df9e98a686fad462feeff23d780d733bce3d615e351938ac86ef8119d707da20`.
The table records upstream attribution from the touched-file headers. On
2026-10-10, the repository owner confirmed: "We did the patches for this
project." This establishes project authorship for the three added patches.
Original AMSForge contributions are covered by the root Apache-2.0 license
and Nexplico Ltd. notice. Upstream material retains its own terms.

Pinned `COPYING` assigns Modified BSD terms by default, with listed exceptions.
None of these eight paths falls under its exception paths. Two files explicitly
state Modified BSD in their headers; the default disposition for the other
six is an inference from `COPYING`. Retain the upstream copyright, conditions
and disclaimer when distributing affected source, and the required notices
with binary distributions. The `COPYING` document itself declares CC-BY-SA 4.0.
This is an engineering record, not a legal clearance.

| Touched upstream file | Upstream header attribution | Patches | File SHA-256 |
| --- | --- | --- | --- |
| `src/frontend/misccoms.c` | Regents of the University of California (1990); Wayne A. Christopher (1985) | `reset-save-none.patch` | `fdd1d59384973c5f3e92970e3404f1f35d1077fa47fdff6af2bd55baaf44cbab` |
| `src/frontend/outitf.c` | Regents of the University of California (1990); Wayne A. Christopher (1988), AlansFixes (2000), Krzysztof Blaszkowski (2013/2015) | `reset-save-none.patch` | `2a368ea8870e3bfc3d02ff9fb153d6b9e03495479839898a481ee3d5296356ca` |
| `src/frontend/outitf.h` | E. Rouat (1999) | `reset-save-none.patch` | `82564162ebcc9611bd17f5f985101664fe1db0b00fa92ab4d045eb90c38fb1a6` |
| `src/include/ngspice/cktdefs.h` | Thomas L. Quarles (1985); Paolo Nenzi (1999), AlansFixes (2000) modifications | `external-discontinuity.patch`, `crossing-refinement.patch` | `c28bbf5b38ed410670c8676fc84e9af7d88ffb6aafbf41b08bcbd90b0c8cf668` |
| `src/include/ngspice/sharedspice.h` | Holger Vogt (2021-2024); explicit Modified BSD header | `external-discontinuity.patch`, `crossing-refinement.patch` | `4041c4e257e45baf4e6983e2fd981b1a2e975f082734a53b502d5bb6ea877c43` |
| `src/sharedspice.c` | Holger Vogt (2013-2019); explicit Modified BSD header | `reset-save-none.patch`, `external-discontinuity.patch`, `crossing-refinement.patch` | `3e1fb2623221607d8948acc56ce184d9a25d76217da381e9b6256a469d52dc4c` |
| `src/spicelib/analysis/dctran.c` | Regents of the University of California (1990); Thomas L. Quarles (1985), AlansFixes (2000), Vyacheslav Shevchuk (2023) | `external-discontinuity.patch`, `crossing-refinement.patch` | `b80b796def263812f82a0356fee79da5faa625c483794d9cb6a959ea12638794` |
| `src/spicelib/devices/cktinit.c` | Regents of the University of California (1990); Thomas L. Quarles (1985), AlansFixes (2000) | `external-discontinuity.patch`, `crossing-refinement.patch` | `295ede88f528846a9af633b1af859e7bf09b49a30a9cbc8aaebfd9d451f1fb88` |

The public source scope includes the three patch files and build instructions.
The Python wheel and sdist exclude them and exclude native source/binaries.
No built container image is part of the proposed release. The proposed patch
source distribution includes [the retained patch notices](../../docker/ngspice/NOTICE.md):
the unchanged Modified BSD section of pinned `COPYING` and the attribution
comments from all eight touched files. The eight source hashes and the
`COPYING` hash were rechecked against upstream on 2026-10-10. This resolves
the ngspice patch attribution and source distribution finding for the current
scope. Preserve source headers and build-retained upstream notices; the root
AMSForge notice does not substitute for third-party notices. Final release
authorization, artifact review and hosted qualification remain separate gates.

## Locally retained component notice evidence

The candidate Docker CI runtime at
`0281b1711f74eaffd4931a88b6c65a9d164caae3` was inspected under a read-only,
network-disabled invocation. Its built toolchain record and 27 native notice
files were captured with file hashes. OpenVAF GPL-3.0 and upstream component
notices, baseline ngspice COPYING and production ngspice notices are present.
Actual installed Python distribution metadata and notice file hashes were
captured as follows. These are local image observations; final public-runner
and redistribution review remains pending.

| Dependency | Installed version | Observed license metadata | Notice files captured |
| --- | --- | --- | ---: |
| setuptools | 80.9.0 | MIT | 28 |
| lark | 1.3.1 | License :: OSI Approved :: MIT License | 1 |
| pytest | 8.4.2 | License :: OSI Approved :: MIT License | 2 |
| PyYAML | 6.0.2 | License :: OSI Approved :: MIT License | 1 |
| iniconfig | 2.1.0 | MIT | 1 |
| packaging | 25.0 | License :: OSI Approved :: Apache Software License, License :: OSI Approved :: BSD License | 7 |
| pluggy | 1.6.0 | License :: OSI Approved :: MIT License | 1 |
| Pygments | 2.19.2 | License :: OSI Approved :: BSD License | 2 |

Complete local evidence: `artifacts/m41-minimal-qualified/component-notices.json`
(ignored engineering artifacts, not shipped Python distribution contents).
Reconcile this with the final image/artifacts rather than copying notices from
an unrelated host installation. No container redistribution is authorized.

## External CP-PLL source scope (2026-10-11)

ADR-027 replaces bundled CP-PLL source with optional user-prepared input. Fourteen
copied upstream/adapted source and README files are removed from the current
tracked source tree; only empty bind-target directory markers remain beside
the retained AMSForge-authored infrastructure. `external_sources.json` contains
file names and frozen SHA-256 identities, not model code. An external workspace
must match those identities before tests access the models.

A verified local backup is kept in ignored `artifacts/external-benchmarks/cp-pll/`
in the implementation worktree. It is not a release artifact or a public source
for users. No source rights are inferred from this local preservation. Previous
Git copies remain reachable and require a publication disposition before the
repository or affected history becomes public.
