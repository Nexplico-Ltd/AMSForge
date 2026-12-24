# Optional AMSForge Rust Event Runtime

ADR-032 adopts the M7.4 event runtime after the ADR-031 requalification.
ADR-033 makes Rust the event-only simulation default; Python remains the
reference and the mixed default. The base AMSForge wheel stays pure Python.
See the [M7.4 record](../../docs/acceptance/m74-rust-event-parity-adr031-20261019.md).

The current live interface requires matching protocol 4 in both Python and the
extension. It preserves event-only execution and adds exact rational physical
sessions, ordered external commits, held-real samples, source-cross bodies, and
same-time iteration behind the existing Python coordinator. Explicit Rust mixed
selection uses the project workflow. Mixed qualification is recorded separately
from historical M7.4 results; no mixed speedup or default change is claimed.
Unsupported input and unavailable or incompatible extensions fail without fallback.
Saved protocol 2/3/4 evidence can be inspected without the extension.

Build with the exact compiler in rust-toolchain.toml and locked Cargo inputs.
Use maturin 1.8.3 and the extension-module feature for wheels; run cargo tests
without that feature to retain Python embedding linkage. The default `python`
feature preserves the binding API. Native consumers can disable default features
to link the core without PyO3 or libpython; `physical_program::create_session`
constructs the same validated physical session for either consumer.

Native consumers can use `PhysicalObserver` and typed `NativeUpdate` values with
`drain_native_at`, `initialize_native`, `commit_native_batch` and
`sample_native_batch`. Delivery uses the same interpreter and commit/edge logic
without constructing physical frames or JSON input values. Observers receive all
commits, including unwatched declarations, and can filter for their own consumers.
Callbacks are immediate; no typed output queue or repeated state snapshot is
created. A callback failure makes the session terminal. Invalid input batches
are rejected before mutation. Dispatch budgets bound drains; exact `BigUint`
coordinates and rational physical seconds remain unchanged. `DrainState` reports
an empty queue separately from a fully drained inclusive horizon.

```bash
cargo test --locked --offline --no-default-features
```

This is the native-worker foundation under ADR-035, not a claim that complete
Rust/ngspice coordination has migrated yet. Install rebuilt matching
wheels with `--force-reinstall` when replacing an older 0.4.0/protocol-3 build.
Rebuild tests compare like-for-like outputs from the same extracted sdist.

Build compatibility references:
- https://pyo3.rs/v0.23.5/ (Rust >=1.63 and CPython >=3.7)
- https://www.maturin.rs/changelog.html
- https://docs.rs/num-bigint/0.4.6/num_bigint/

Qualification is limited to Linux x86_64 and Python 3.12.3 with Rust/cargo 1.75.0.
Development with a newer compiler does not establish pinned qualification.
