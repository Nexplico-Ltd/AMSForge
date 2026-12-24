# Standalone mixed worker boundary

This crate reads prepared mixed schema 1.0 bundles without Python, PyO3 or
libpython. It shares the event core with default features disabled. The worker
validates captured assets and physical programs before a solver can be loaded.
`--identity` reports actual build inputs and compiler metadata without a supervisor.

The internal `run` invocation requires an inherited live supervisor pipe read end.
It assembles private results and emits a terminal record only after validation.
See the result integration checkpoint below for tested and pending scope. This
is not a qualified public backend and changes no default.

Build and test with the pinned Rust/cargo 1.75.0 toolchain:

```sh
cargo test --manifest-path native/cosim-worker/Cargo.toml --locked --offline
PYTHONPATH=src python3 -m scripts.release.build_cosim_worker --output artifacts/native-worker
```

The `ffi`, `ngspice_adapter` and `output` integration tests need the pinned
patched ngspice header and library. Without them they fail rather than skip
(`ngspice/sharedspice.h: No such file`, or `GLIBC_2.44 not found` when the
Nix-built library is loaded by a host-linked test binary). In the Nix
environment (ADR-037) run them inside `scripts/nix-run` and point the tests at
the pinned install with the two variables they read:

```sh
R=<pinned ngspice-storage root>   # contains include/ and lib/libngspice.so
scripts/nix-run bash -c "cd native/cosim-worker && \
  AMSFORGE_NGSPICE_INCLUDE=$R/include \
  AMSFORGE_TEST_NGSPICE_LIBRARY=$R/lib/libngspice.so \
  cargo test --locked --offline"
```

Use a separate `CARGO_TARGET_DIR` for runs inside `scripts/nix-run`, because a
target directory built by a different compiler fails with `E0786`. Without
`AMSFORGE_NGSPICE_INCLUDE` and `AMSFORGE_TEST_NGSPICE_LIBRARY` the tests default
to `/opt/amsforge/tools/ngspice-storage`, the container layout.

The Python release helper runs only at build time. It archives source, lockfiles,
license inventory, executable identity and ELF dependency evidence, and refuses
an existing output. It does not certify ngspice runtime compatibility.

The direct ngspice boundary owns callback state through native initialization,
foreground commands and teardown. Callback errors/panics are sticky; unexpected
threading or reentrancy cannot reach the observer. A successful controlled quit
acknowledgment is required to accept ngspice's nonzero quit return. Required
symbols must be ELF functions. Symbol availability alone never qualifies solver
behavior. The ABI tests compile a C shim against the installed pinned patched
`ngspice/sharedspice.h` and compare actual C sizes and offsets.

C-shim and real-library tests require the qualified tool image. The Python test
launcher uses `AMSFORGE_REQUIRE_NATIVE_COSIM_ABI=1` to forbid missing-header skips.
Its casefold table is generated from pinned CPython 3.12.3 / Unicode 15.0.0, with
the reference distribution notice in `UNICODE-NOTICE`. The table is compiled into
Rust and exhaustively compared with that reference during qualification.

The prepared reader requires Linux `/proc/self/fd` for inventory of owned directory
descriptors. Bundle directory nesting is limited to 128; source byte sizes have
no aggregate cap. Assets are streamed and retained as owned bytes before use.

The internal foreground adapter verifies required installed capability sidecars
against the actual open library descriptor before loading it. It owns external
source values, retained accepted voltages, Schmitt/source monitor histories,
thread and precision readbacks, exact requested stops and same-time sampling.
Callbacks consume one owned observation immediately, below the 1024-observation
batch bound; pending notifications retain the reference endpoint-based cap.
Qualified probe observations require verified storage identity and successful
`unset interp` before circuit loading. Requested samples must match the last
accepted arrival. The compiled-model qualification compares native callback
binary64 bits, rational times, notifications and runtime control bytes with the
Python reference. Installed Python-free execution, including full-horizon CDR,
is qualified only for the fixtures and frozen profiles listed in
`docs/acceptance/native-rust-ngspice-worker.md`.

The internal typed coordinator preserves arrival-first A2D ordering, active/NBA
coordinates, inclusive horizons, grouped nominal times and the supported
source-before-clock tie policy. D2A mapping checks read only bound source values;
unchanged numeric outputs do not cause another transfer. Observation-only stops
remain separate from execution stops. Observer failures terminate the event
session, and invalid notification batches are checked before any external commit.
Its native errors retain exact iteration counters and bridge/source context.
Source-cross and held-real coordination use accepted strict-side histories and
source-ordered activations. Identical observation replay is idempotent; changed
or stale identities fail. Held real inputs refresh once at each strict arrival,
before A2D, source activation and DES execution, and remain unchanged during
same-time reevaluation. Source-cross requires zero event-time grouping and
arrival-first ordering before solver setup. The shared core retains its legacy error wire, while native consumers
can distinguish a missing source location from fallback span index zero.

Native output uses borrowed typed scientific records and the shared core's
Python-compatible number renderer. Trace strings remain UTF-8; `state.json`
retains the reference ASCII-escape policy and declaration order. Per-stream
staging flushes at 1024 records or 1 MiB. An individually checked oversized
record bypasses staging. Writes, fsync and close must succeed before sealing;
rendering and I/O failures remain terminal. Shared observer handles reject
reentrant or poisoned borrows and retain one latest accepted observation.
The adapter explicitly confirms each stopped arrival, including its existing
native roundoff normalization, before a grid observation may use that snapshot.
The worker integration seals these output streams before the complete result
scan and terminal record. Independent parent validation and public publication
remain separate integration gates.

The internal passive recorder consumes the same typed observers as trace output.
It preserves initial/event/bridge/accepted/requested acquisition order, arbitrary
integer coordinates, signed zero, source references and canonical signal IDs.
Prepared probe plans are checked by typed field shape and recomputed semantic
fingerprints before creating a recording. The shared producer supplies normalized
selector ASTs; native recording rejects unnormalized string selectors explicitly.
Requested grids remain lazy and post-settle capture requires a confirmed native
arrival snapshot. No independent output-side endpoint normalization is applied.

Recording uses a 1 MiB buffer and record limit, gzip level 6/default strategy,
mtime zero, no filename and OS 255. Mandatory tests compare complete compressed
bytes, not only decoded rows, with the current Python writer, including an exact
1 MiB record. They compare runtime zlib version and actual shared-object SHA-256
with Python. Native recording closes/fsyncs gzip and metadata, then scans every
bounded row and gzip trailer, validates counts/policy/evidence and rehashes the
same stream descriptor before sealing. Metadata is limited to 16 MiB. Failed
outputs remain private and cannot produce a successful terminal record.

## Internal result integration checkpoint (2026-10-22)

The internal `run` path compiles captured model bytes, executes the typed Rust
coordinator against the direct ngspice adapter, seals scientific traces and
optional recordings, and emits the existing terminal schema only after an exact
artifact inventory/digest scan. The parent still owns public publication. A failed
compiler retains diagnostics inside the private result directory; supervisor
loss during compilation kills and reaps the compiler and never emits success.

Ordinary mixed/held-real and 16-probe fixtures have complete scientific byte
comparisons against a fresh Python reference worker. Source-cross baseline,
notifications, capability and source captures and explicit solver readback have
native worker integration tests. The historical internal-only checkpoint above
is superseded by the installed and public-CLI results in the acceptance record.

The public project CLI routes explicit native jobs through the supervised
standalone worker and validates executable/core identity, consumed bundle digest,
static build metadata, artifacts, recordings, capabilities and supervisor state
before publication. Rehashed identity substitutions are rejected. The current
installed evidence and unqualified gates are recorded in
[the acceptance record](../../docs/acceptance/native-rust-ngspice-worker.md) and
[the continuation checkpoint](../../docs/NATIVE_COSIM_HANDOFF.md).
