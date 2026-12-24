# Reference Backend Archive

ADR-036 adopts Rust native for supported project-mixed execution. Rust event
execution remains the event-only default. New execution features and performance
work target Rust; Python and hybrid execution backends are frozen references.

## Preserved source and compatibility

The pre-migration state is commit
`6fc0fc7b58177690f76737024517b3ff41c90963`, preserved by local annotated tag
`archive/python-hybrid-backends-20261026`. Publishing this tag requires a separate
push. The tag preserves the exact Python/hybrid implementation, tests and
comparison harness; no copied runtime tree is maintained.

Explicit `--cosim-backend python`, `--cosim-backend rust-hybrid`, and
`--event-engine python` remain reference compatibility interfaces. They are not
automatic fallbacks. Existing reference and parity tests may use them explicitly;
new runtime features are implemented in Rust only. The Python worker,
`prepared_mixed/python_worker.py`, and Python coordination implementations remain
in place because historical reproduction and independent verification share
their modules. They receive no new execution capabilities.

The Python compiler, CLI, prepared-input builder, supervision/publication,
source-cross replay, artifact readers and independent reference models remain
actively supported. Their language does not determine the production worker's
execution ownership. Old saved evidence remains readable. No golden files,
reference data, numeric tolerance or language subset changes in this migration.

## Development comparison supporting adoption

Each launcher completed 960 trials: 16 cases, two boundaries, five arms, one
warmup and five measured repetitions. The combined audit found 1,920 valid
trials, 320 complete cells and zero issues. Each ratio below is the median of
16 per-case ratios; each per-case ratio divides the Rust median wall time by
the prepared Python median wall time. Shipping-Python controls were separate.

| Backend | Boundary | Docker | Podman |
|---|---|---:|---:|
| Native | Worker | 0.420737 | 0.423027 |
| Native | CLI | 0.732995 | 0.740174 |
| Hybrid | Worker | 1.095792 | 1.092283 |
| Hybrid | CLI | 1.061653 | 1.068144 |

Native passed 16/16 worker cases on each launcher and 16/16 Podman CLI cases.
The Docker CLI `source-cross-cross-only-recorded` ratio was 1.103790, exceeding
its unchanged 1.05 threshold. Separate Docker diagnostics did not reproduce
that slowdown (ratio 0.933230); the Podman frozen ratio was 0.919641. The original
sample remains part of the result. Transient load/I/O is possible but unproven.

The owner accepted this development evidence for default adoption. This is not
an official qualification claim; the historical comparison policy and its
`performance_accepted=false` remain intact. Scientific outputs were independently
validated before deletion; compact evidence retains identities, measurements,
validation receipts and scientific digests, not raw-result replay.

Frozen manifest SHA-256:
`9fc727838a97bf478ba0f4d55d2c1caf14e891cd6a8b3a6607fd4b0ef4bcc721`.
Combined audit SHA-256:
`d9b576222277040b7ed68dde4a3d42a817e57ef2483ba207f079d9a41f0ab1e3`.
Local detailed records are under
`artifacts/native-rust-python-comparison-20261024/comparison-summary.md` and
`comparison-details.csv`; benchmark artifacts are intentionally not committed.
