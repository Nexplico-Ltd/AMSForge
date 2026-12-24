# Rust Native Default Migration Verification

Date: 2026-10-26. Adoption policy: ADR-036.

## Implemented behavior

Supported project-mixed CLI and public API calls with no selector, and explicit
`--event-engine rust`, now use the native prepared worker. Explicit Python and
hybrid reference selectors remain compatible and receive no new execution
features. Event-only defaults, independent readers, deadlines and publication
validation remain intact. The pre-migration archive tag is documented in
[reference backend archive](../REFERENCE_BACKEND_ARCHIVE.md).

## Focused verification

- Final pre-commit default/selection/supervisor/native identity/CI/docs group: 91 passed.

- Initial selection/default/event compatibility group: 39 passed, 5 skipped.
- Documentation/prepared/identity/CI group: 156 passed, 2 skipped.
- Default selection, live installed native worker, discovery and CI contracts
  using a freshly built release package: 61 passed.
- PATH-only installed native CLI/API compiler-failure checks: 2 passed.
- Supervisor capture, deadline, parent-memory and cleanup checks: 6 passed.
- Host-side container/toolchain environment contracts: 109 passed.
- Installed mixed tests using the pinned optional wheel: 2 passed. They compare
  native default, explicit Rust, hybrid and Python scientific artifacts and
  verify native saved source-cross evidence without the optional extension.

These groups overlap; their counts must not be summed as distinct coverage.

The standalone package builder completed with Rust/cargo 1.75.0 in release mode,
locked dependency acquisition and the existing offline build/identity checks.
No Rust execution source, numeric tolerance or golden/reference file changed.

## Physical default routing

All four short CLI jobs completed without either `--cosim-backend` or
`--event-engine`: recorded RC and recorded source-cross in both Docker and
Podman. Each published manifest identifies `rust-native` and `native-worker`,
and the supervisor confirms descendant cleanup. Full result directories were
removed after retaining their manifest and compact execution record.

Image: `sha256:3c7eddea53b2dcfb632e6385af83e90c224b77919f5d79e3b174fada05bbe2d2`.
Local records: `artifacts/rust-default-smoke/default-{docker,podman}.json` and
`cross-default-{docker,podman}.json` in the migration worktree.
These checks establish routing and publication, not new performance measurements.

## Broad regression scope and environment limits

The completed runtime-container regression reported 3,366 passed, 135 skipped,
163 deselected, three failures and 39 setup errors. It excluded long CDR and
memory workloads, host-environment contract tests (run separately), and the
ngspice-header/native-build fixture files unavailable in the runtime image.
All migration-related failures from the earlier exploratory broad run were
corrected: the supervisor tests now inspect prepared bundles and the installed
mixed test distinguishes native identity from hybrid protocol 4.

The remaining completed-run failures were environmental: absent Rust compiler,
network-disabled package download, and a read-only source mount for wheel builds.
With the actual pinned Rust toolchain, an offline locked wheelhouse, writable
isolated sources, and independent nested-venv dependencies, five affected
compiler-identity/package/installed-verification cases passed. The other 37
native coordinator/output compile cases could not link because the runtime
image also lacks `cc`. Their failure is `linker cc not found`; the Rust source
is unchanged. The aggregate broad coverage is therefore 3,371 successful cases,
with 37 compiler-dependent cases still unverified in this migration environment.
The full suite is not claimed green.

Raw logs remain under `artifacts/rust-default-smoke/`, particularly
`broad-supported.log`, `environment-rechecks.log`, `installed-cross-cli.log`,
`native-build.log`, and `default-native-host.log`. No long benchmark was rerun.

## Review

An independent reviewer identified stale installed-CLI protocol expectations and
missing live-worker CI coverage. Both were addressed. CI builds the standalone
worker, puts it on PATH, and requires real default CLI/API execution through a
controlled compiler failure with verified cleanup. Positive physical defaults
are covered by the four Docker/Podman checks above. The installed test now uses
an isolated base-wheel environment rather than inheriting parent-venv packages.
