# Install AMSForge

The first public AMSForge release is 1.0.0 (the package
version in this tree is `1.0.0`). Python 3.11 or newer is required (`Requires-Python: >=3.11`). The wheel contains the installed
runtime and parser grammar. The sdist contains the source needed to rebuild the
package. Benchmarks, the test suite, and pinned container builds live in the
full repository checkout, not in the Python distributions.

## Install a release wheel

Download the `1.0.0` wheel attached to the public GitHub release after it is
published. No package index publication is provided for this release.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install /path/to/amsforge-1.0.0-py3-none-any.whl
```

Pip installs the declared runtime dependency from its package index. The
release workflow records the wheel SHA-256; compare the downloaded artifact
with the hash in the release evidence before installation.

## Run a supported example

Create an event-only model in a new directory:

```sh
cat > independent_initials.vams <<'EOF'
module independent_initials;
  parameter integer P = 2;
  integer x, y;
  initial begin
    x = P;
    x = x + 1;
  end
  initial begin
    y = P * 2;
  end
endmodule
EOF
```

The base-wheel example explicitly selects Python. Event-only simulation otherwise
defaults to Rust and requires the matching separately installed Rust runtime.
Use the installed CLI to analyze, compile, and simulate it:

```sh
.venv/bin/amsforge analyze independent_initials.vams --format json
.venv/bin/amsforge compile independent_initials.vams --emit-ir independent_initials.ir.json
.venv/bin/amsforge simulate independent_initials.vams --event-engine python --output-dir independent_initials-run
```

The analysis reports `supported`. The simulation writes `model.ir.json`,
`state.json`, `events.ndjson`, `assignments.ndjson`, and `manifest.json` in the
new output directory. `state.json` records `x = 3` and `y = 4`. This example
uses constructs in the documented event-only subset; it does not exercise
analog lowering or mixed-domain synchronization.

## Install from source and run tests

The GitHub source repository contains benchmark, test, and container-build
inputs that are absent from the wheel and sdist. From a clean source checkout,
run these commands from the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e . --no-deps --no-build-isolation
PYTHONPATH=src:. .venv/bin/python -m pytest tests -q
```

The full test suite includes physical acceptance checks. A clean environment
without required native tools or container engines may report optional tests
as skipped; those skips do not qualify a public release. Follow the
[development handoff](DEVELOPMENT_HANDOFF.md) and
[container guide](CONTAINER_RUNTIME.md) for the required Docker/Podman release
gates and their environment setup.

## Supported behavior and limitations

The supported Verilog-AMS subset, deferred constructs, and diagnostics are
listed in the [language subset specification](VERILOG_AMS_SUBSET.md). The
accepted v0.4 scenario is a noise-free behavioral Alexander CDR at 1 Gb/s over
4096 UI, with its explicit bridges and fixed comparison policy. It does not
establish full Verilog-AMS support, noise equivalence, unrestricted PLL
hierarchy behavior, or long-horizon BER/jitter behavior.

For contributing, see [CONTRIBUTING.md](../CONTRIBUTING.md). For security
reporting instructions and their current publication readiness, see
[SECURITY.md](../SECURITY.md).

## Default standalone Rust/ngspice worker

The standalone native worker is packaged independently of the Python base
distribution. Supported project-mixed simulation now requires this worker
by default (ADR-036). Install `amsforge-cosim-worker` on `PATH`, or set
`AMSFORGE_NATIVE_COSIM_WORKER` to its absolute executable path. It does not
require the PyO3 extension used by event-only execution. A source build uses:

```sh
rustup toolchain install 1.75.0 --profile minimal
export RUSTUP_TOOLCHAIN=1.75.0
cargo fetch --locked --manifest-path native/cosim-worker/Cargo.toml
python -m scripts.release.build_cosim_worker --output artifacts/native-worker
export PATH="$PWD/artifacts/native-worker:$PATH"
```

OpenVAF and the supported ngspice shared library must also be installed and
configured as described below. The Python base package still supports compilation
and saved-result verification without this executable. Explicit Python/hybrid
execution is retained only as a [frozen reference](REFERENCE_BACKEND_ARCHIVE.md).
 `docker/build-native-cosim-worker.sh` assembles a Python-free
runtime image using a verified worker package and pinned OpenVAF/ngspice
toolchain image. The current installed image runs as `1000:1000`; using the
unregistered UID `65532` caused an ngspice initialization crash. Input
preparation and independent verification remain outside the worker.

For required installed tests, set `AMSFORGE_REQUIRE_NATIVE_COSIM=1`,
`AMSFORGE_NATIVE_COSIM_IMAGE=sha256:<immutable-image-id>`,
`AMSFORGE_NATIVE_COSIM_REVISION=<40-character-source-commit>` and
`AMSFORGE_NATIVE_COSIM_ARTIFACTS=<existing-artifact-directory>`. Then run
`python3 -m pytest -q tests/integration/test_container_native_cosim.py
tests/release/test_native_cosim_install.py`. Set
`AMSFORGE_NATIVE_COSIM_LAUNCHER=podman` for Podman; rootless Podman uses
`--userns=keep-id` for the writable private execution directory.

On 2026-10-22, installed tests passed independently on Docker and Podman,
including zero- and sixteen-probe ordinary mixed runs, one real source-cross
fixture and the full 4096 UI native CDR profile with byte-identical reference
results. The public CLI also passed three CDR profiles per launcher and 4,230
precision checks. This does not qualify the full source-cross matrix, CP-PLL,
complete child-execution history or performance.

On 2026-10-23, the required install suite passed again using fresh Python-free
images built from the same worker package: Docker
`sha256:8a12b4835915f09b5d6f8e161a1eb6cac983ac5c008761f0ee5da398e7539451`
and Podman
`sha256:0910639d335c088277be092194f88229e5d75c1e88c74631c1b43047d3507e1c`.
Both installed images also passed two nominal and one 2 ps full 40 us CP-PLL
worker run with independent unchanged-policy verification and accepted
repeatability/refinement comparisons. Both images also passed the frozen nominal
4096 UI CDR profile across all six reference families and all six fixed installed
source-cross cases, with recording and without. A `strace -f` audit captured
every child `execve` in each source-cross worker tree and found no Python
executable. These checks do not qualify performance or default migration. See
`docs/acceptance/native-rust-ngspice-worker.md` for artifact identities and
retained evidence.

## Optional Rust event core

Adopted under ADR-030, the `amsforge-rust-runtime` 1.0.0 distribution is optional
and built separately with
`scripts/release/build_rust_runtime.py` (pinned Rust/cargo 1.75.0, locked inputs). The base
wheel stays pure Python. Under ADR-033, event-only simulation defaults to Rust;
a missing extension is an error, never a fallback. Use `--event-engine python`
to run with the base package alone. For measured performance and status see
[M7.3 acceptance](acceptance/m73-rust-event-core.md).

Python remains the reference implementation. ADR-030 adopted event-only IR 1.2-1.7 and the
recursively eligible legacy project IR 1.10 subset. ADR-032 adopts the M7.4
protocol-3 expansion for eligible event-only project IR 1.10/1.11, including
checked arithmetic/bitwise operations, computed delays, captured transport
updates, multi-term/change triggers and ADR-019 ownership. See the
[M7.4 acceptance record](acceptance/m74-rust-event-parity-adr031-20261019.md).
The current matching live interface is protocol 4. Explicit Rust mixed selection
adds existing project A2D/D2A, held-real samples and schema-1.12 source-cross
execution with ngspice through the frozen hybrid reference path. Project-mixed
execution now defaults to the standalone native worker under ADR-036. This scope has separate
qualification from M7.4 event-only results and makes no speedup claim. Unsupported
operations fail explicitly. Install the rebuilt optional wheel alongside its
matching base package, using `--force-reinstall --no-deps` when replacing an older
0.4.0/protocol-3 installation. Saved protocol 2/3/4 records remain inspectable
without the extension.
Base-package users do not need a Rust toolchain.

CLI engine omission and `event_engine=None` in `run_event_simulation` or
`run_project_simulation` select Rust for event-only inputs and Python for mixed
projects. Explicit `python` always selects the reference. For supported mixed
projects, add `--event-engine rust` to the existing project simulation command;
the native ngspice installation and capability requirements still apply. Pure
analog and legacy single-source mixed Rust selection remain unsupported. Selection does not test availability to choose a fallback:
install a matching runtime or explicitly choose Python. The low-level Python
`EventSession` and `execute_event_ir` reference APIs retain their existing behavior.

Container acceptance can reuse an existing Rust builder by setting
`AMSFORGE_RUST_BUILD_BASE_DOCKER` and `AMSFORGE_RUST_BUILD_BASE_PODMAN` to full
`sha256:` image IDs. The optional-runtime Dockerfile checks all four pinned
build-package versions before omitting APT installation. It clears earlier
source, virtual-environment, and wheel outputs before copying the current clean
profile and rebuilding the extension. Compiler and source identity checks still
apply. A builder missing any pinned package uses the authenticated Ubuntu
snapshot; incomplete package indexes fail before installation.


## ngspice Environment Inspection

Run the installed CLI in a Python-capable pinned CI/development environment with
its native toolchain present:

```sh
amsforge backend inspect ngspice \
  --library /opt/amsforge/tools/ngspice-storage/lib/libngspice.so \
  --output-dir /artifacts/ngspice-inspection --format json
```

Both `--library` and a new `--output-dir` are required. The output parent must
exist. Inspection resolves library symlinks, uses the selected installation's
explicit model paths, and never searches for another backend. The supported root
contains `tools/ngspice-storage`, `tools/openvaf/bin/openvaf`,
`toolchain-record.json`, `toolchain.lock.json` and `toolchain/ngspice-source.json`.
The wheel carries the inspection policy and the gain fixture. The Python-free
standalone worker image is not a complete CLI inspection environment.

The default text output lists checks. JSON stdout contains `report` and
`output_dir`; the saved `report.json` excludes the requested output directory.
Exit 0 means all required M8.1 checks passed. Exit 1 means inspection completed
with missing, incompatible or failed capabilities; its failed bundle is still
saved. Exit 2 means invalid arguments or an operational/publication failure.
Existing destinations, including symlinks, are never replaced. An interrupted
inspection does not publish a partial bundle.

`--probe-timeout SECONDS` defaults to 15 seconds per probe; `--timeout SECONDS`
defaults to 120 seconds overall. Both accept only positive finite numbers. Native
probes run in supervised child processes. Logs are limited to 1 MiB per stream,
results/metadata to 8 MiB, and observations to 100,000 per probe. A crash, timeout,
malformed result or exceeded limit is a failed check. Missing prerequisites mark
dependent checks `not-run`; they do not count as passes.

Report schema 1.0 records the inspection policy version/digest, resolved library,
header, build record/lock/source, model and patch identities, composition inputs,
required/optional checks, prerequisite IDs and relative artifact hashes. Check
statuses are `pass`, `fail`, `unavailable` and `not-run`. Optional unavailable
historical APIs remain visible without failing otherwise successful inspection.
The source build includes the pinned revision/archive/configure settings and four
patch identities. Generated decks, controlled initialization, bounded logs and
observations accompany the report. Compiler durations and private work paths are
normalized so repeated successful runs over the same installation agree.

All six installed code-model libraries receive file-identity checks. Only
`adc_bridge`, `dac_bridge` and `d_dff` receive model-level exercises. Lifecycle
checks load two distinct circuits in one initialized child; a separate fresh-child
ADC repeat checks isolation. A supported gain fixture exercises OSDI and XSPICE
in one circuit. Symbol presence, ABI exercise and observed model behavior are
separate evidence levels. This does not qualify native source mappings or change
M5.1's no-go result. It does not certify full Verilog-AMS semantics, arbitrary
models, whole-worker compatibility or performance.

Saved reports are observations, not permission to reuse a changed installation.
Execution retains its existing independent identity/capability checks. Hashes
establish file consistency and provenance, not publisher authenticity or
bit-identical builds across machines. Inspection neither installs tools nor
changes the simulation engine.

## Nix Environment (primary during development, ADR-037)

Until all roadmap milestones are complete the primary development environment
is Nix, not Docker or Podman. The repository `flake.nix` builds the pinned
patched ngspice 44.2, baseline ngspice and the FST helpers from the same locks
as the container build. Run commands with `scripts/nix-run`, for example
`scripts/nix-run python -m pytest -q`. `/nix` must be mounted (see
`../nix-env/README.md`). Results are labelled `environment: nix`; see
[the qualification handoff](handoffs/2026-12-19-nix-environment-qualification.md)
for coverage and limitations.

