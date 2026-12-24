# Nix Primary Environment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run AMSForge's pinned toolchain (patched ngspice 44.2, baseline ngspice, libfst, later OpenVAF) from a repository flake, and run development through `scripts/nix-run`.

**Architecture:** A root `flake.nix` imports one file per tool under `nix/`. Each derivation verifies hashes from the existing lock files in `docker/`, and installs with the same configure flags as the container build so recorded build identity still verifies. A tiny resolver module maps `AMSFORGE_TOOLS` to tool paths; the wrapper enters `nix develop`.

**Tech Stack:** Nix 2.36 (single user, store at `/nix` from `../nix-env/nix`), Python 3.12, Rust (cargo), pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-nix-primary-environment-design.md` (ADR-037 in `docs/DECISIONS.md`).

## Global Constraints

- `docker/ngspice/source.json` and its four patches are the only source of truth; do not copy hashes into nix files, read them with `builtins.fromJSON`.
- Never substitute ngspice-45 or an unpatched build for ngspice 44.2 (upstream revision `80d22fc802557f8068d83637be905e1536e1c2a4`).
- Configure args must stay exactly those in `source.json`, including `--prefix=/opt/amsforge/tools/ngspice-storage` (it is part of the frozen build identity checked by `verify_storage_capability`); stage into `$out` with `DESTDIR`.
- Patches apply with `--fuzz=0`.
- Do not edit Dockerfiles, `docker/`, tolerances or golden data.
- Results from nix are labelled `environment: nix`; missing tools cause skips with a stated reason, never passes.
- Documentation, comments and commit messages in English. Commits end with the Co-Authored-By and Claude-Session lines.
- `/nix` must be mounted (bind from `../nix-env/nix`); do not move that directory.

## Review Focus

- `AMSFORGE_TOOLS` unset: resolver falls back to `/opt/amsforge/tools` exactly as before.
- `AMSFORGE_TOOLS` set to a missing or empty directory: fails with a message naming the path, no silent fallback to another ngspice.
- Patch digest in `source.json` edited: nix build fails, not builds an unverified binary.
- `/nix` not mounted when running `scripts/nix-run`: clear error, nonzero exit.
- Nix library loaded via `ctypes` but its `.storage.json` manifest missing or stale: `verify_storage_capability` raises `NgspiceLibraryError`.

---

### Task 1: Patched ngspice 44.2 derivation

**Files:**
- Create: `flake.nix`, `nix/ngspice-amsforge.nix`
- Create: `flake.lock` (generated, committed)
- Test: `tests/nix/test_ngspice_derivation.py`

**Interfaces:**
- Produces: flake output `packages.x86_64-linux.ngspice-amsforge`; its store path contains `opt/amsforge/tools/ngspice-storage/lib/libngspice.so` plus `.storage.json`, `.discontinuity.json`, `.crossing.json` beside the resolved library file. Also `lib` symlink target `libngspice.so.0` as in the container.
- Later tasks consume this attribute name.

- [ ] **Step 1: Write failing test** `test_nix_library_passes_storage_verification`: skip if `nix` is absent; run `nix build .#ngspice-amsforge --no-link --print-out-paths`, locate `lib/libngspice.so` under the output's `opt/amsforge/tools/ngspice-storage`, call `amsforge.backends.ngspice.storage.verify_storage_capability(path)` and assert the returned dict's `capability == 'circuit-scoped-save-none-v2'`. Add `test_tampered_patch_digest_fails_build`: copy `docker/ngspice` to a tmp dir, flip one patch byte, build with `--override-input`/path override pointing at it, assert nonzero exit and "digest" in stderr.
- [ ] **Step 2:** Run `../nix-env`-enabled shell: `. ~/.nix-profile/etc/profile.d/nix.sh && pytest tests/nix -v`. Expected: FAIL (no flake).
- [ ] **Step 3:** Write `nix/ngspice-amsforge.nix` as `{ pkgs, lock, srcDir }: derivation`. Use `fetchurl` with `lock.source_url` and `sha256 = lock.source_archive_sha256`; in `postUnpack` verify the four patch sha256 values from `lock` against files in `srcDir` (`sha256sum -c`), then `patch --fuzz=0 -p1` in the order of `docker/ngspice/build.sh` (reset-save-none, external-discontinuity, crossing-refinement, source-cross). `configureFlags = lock.configure_args`, `CFLAGS=-O2 -g0`, `enableParallelBuilding`, run `./autogen.sh` in `preConfigure`, `make install DESTDIR=$out`. In `postInstall` write the three manifest JSONs with the exact keys of `build.sh` (reuse its Python block extracted into `docker/ngspice/write-manifests.py` only if the container script is not changed; otherwise duplicate the minimal block and add a test that both emit identical bytes), then run `docker/ngspice/qualify-source-cross.py <library> source.json` in `doCheck`. Write `flake.nix` pinning nixpkgs (record the rev) and exposing the package; read `lock` via `builtins.fromJSON (builtins.readFile ./docker/ngspice/source.json)`.
- [ ] **Step 4:** Run the tests; expected PASS. Also run `nix build .#ngspice-amsforge` twice and confirm the same store path.
- [ ] **Step 5:** Commit `flake.nix flake.lock nix/ tests/nix/` ("build patched ngspice 44.2 with nix").

### Task 2: Tool-root resolver

**Files:**
- Create: `src/amsforge/toolpaths.py`
- Modify: `src/amsforge/backends/ngspice/mixed_simulate.py` (`_library_path`, lines ~28-38)
- Test: `tests/runtime/test_toolpaths.py`

**Interfaces:**
- Produces: `tool_root() -> Path` (returns `Path(os.environ['AMSFORGE_TOOLS'])` if set, else `Path('/opt/amsforge/tools')`; raises `ToolRootError(ValueError)` naming the path if the env value is not an existing directory) and `ngspice_storage_library() -> Path` (`tool_root()/'ngspice-storage'/'lib'/'libngspice.so'`).

- [ ] **Step 1: Write failing tests** `test_default_root`, `test_env_root_used`, `test_missing_env_root_raises_with_path` (asserts the message contains the path), `test_library_path_prefers_explicit_env` (`NGSPICE_SHARED_LIBRARY` still wins in `_library_path`), `test_library_path_uses_tool_root_candidate` (tmp tree with a dummy `libngspice.so`).
- [ ] **Step 2:** `pytest tests/runtime/test_toolpaths.py -v`; expected FAIL (module absent).
- [ ] **Step 3:** Implement the two functions; in `_library_path` replace the first hard-coded candidate with `ngspice_storage_library()` while keeping the `/foss` candidate and the existing env-var order.
- [ ] **Step 4:** Run the new tests plus `pytest tests/backend -k ngspice -q`; expected PASS, no regressions.
- [ ] **Step 5:** Commit ("add AMSFORGE_TOOLS resolver").

### Task 3: Dev shell and `scripts/nix-run`

**Files:**
- Modify: `flake.nix` (add `devShells.default`)
- Create: `scripts/nix-run`
- Test: `tests/nix/test_nix_run.py`

**Interfaces:**
- Consumes: `packages.ngspice-amsforge`.
- Produces: `scripts/nix-run CMD...` runs CMD in the dev shell with `AMSFORGE_TOOLS` set to a directory whose `ngspice-storage` links to the Task 1 output, Python 3.12 and cargo on `PATH`.

- [ ] **Step 1: Write failing tests:** `test_nix_run_exports_tools_root` (`scripts/nix-run printenv AMSFORGE_TOOLS` exits 0, path exists), `test_nix_run_fails_without_nix_mount` (run with `AMSFORGE_NIX_ROOT=/nonexistent` override; expect exit 2, "not mounted" in stderr).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement the shell in the flake (`mkShell` with python312, rustup-free `cargo`/`rustc` from nixpkgs, `shellHook` building the tools dir with `ln -s`), and the wrapper (bash, `set -euo pipefail`, check `mountpoint -q /nix`, source `~/.nix-profile/etc/profile.d/nix.sh`, `exec nix develop "$REPO" --no-write-lock-file -c "$@"`).
- [ ] **Step 4:** Tests pass; then run `scripts/nix-run python -m pytest tests/runtime/test_toolpaths.py -q`.
- [ ] **Step 5:** Commit.

### Task 4: Baseline ngspice and libfst

**Files:**
- Create: `nix/ngspice-baseline.nix`, `nix/libfst.nix`
- Modify: `flake.nix`, devShell tools dir
- Test: `tests/nix/test_tool_packages.py`

**Interfaces:**
- Produces: packages `ngspice-baseline`, `libfst`; tools dir gains `fst/bin` helpers and baseline ngspice at the paths the container uses (see `docker/toolchain/build-ngspice-baseline.sh`, `build-libfst.sh`).

- [ ] **Step 1: Write failing tests:** build each package and assert `ngspice-baseline`'s `bin/ngspice -v` prints an ngspice-44 banner, and libfst archive hash equals `6c31dad3616c8f7eef7998e03fe282738a1627c6da36cb9781c8876ce0e9c204` (read from the build script's pinned commit `518618135dea24344fb5499132e1d0da2e80dd7a`).
- [ ] **Step 2-4:** Run FAIL; port the two build scripts' pins and flags into derivations, reading the pins from the scripts' sources of truth where they are machine-readable; run PASS.
- [ ] **Step 5:** Commit.

### Task 5: Nix qualification run and documentation

**Files:**
- Modify: `docs/INSTALLATION.md` (new "Nix environment" section), `docs/CONTAINER_RUNTIME.md` (one note that nix is primary per ADR-037)
- Create: `docs/handoffs/2026-12-19-nix-environment-qualification.md`

- [ ] **Step 1:** Run `scripts/nix-run python scripts/qualify-m81-inspection.py` (use the script's documented arguments) and compare its capability report with the container's saved report in `docs/`; any difference is recorded, not fixed by editing policy or tolerances.
- [ ] **Step 2:** Run `scripts/nix-run python -m pytest -q`. Record passes, failures and skips with reasons (OpenVAF-dependent tests skip until Task 6). Do not claim a clean suite if failures remain.
- [ ] **Step 3:** Write the handoff doc: commands, `environment: nix` label, any numeric differences from container results, known limitations.
- [ ] **Step 4:** Commit docs.

### Task 6: OpenVAF 23.5.0 (separate, may be deferred)

**Files:**
- Create: `nix/openvaf.nix`; Modify: `flake.nix`, devShell tools dir
- Test: `tests/nix/test_openvaf.py`

**Interfaces:** Produces package `openvaf` and `bin/openvaf` in the tools dir; the existing OpenVAF-dependent tests stop skipping.

- [ ] **Step 1:** Write a failing test asserting `openvaf --version` reports 23.5.0 and that compiling a tiny Verilog-A resistor produces an OSDI file.
- [ ] **Step 2-4:** Port `docker/toolchain/build-openvaf.sh` (fixed commit, `openvaf-clang.patch`, `openvaf-gvn-call-equality.patch`, LLVM version it requires). If nixpkgs lacks the LLVM, build it from source as its own derivation. If the build cannot be completed in reasonable time, stop, record the blocker in the handoff doc, and keep tests skipping with the reason.
- [ ] **Step 5:** Re-run the full suite via `scripts/nix-run`, update the handoff doc, commit.
