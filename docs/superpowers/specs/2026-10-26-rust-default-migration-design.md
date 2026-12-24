# Rust Native Default and Reference Backend Archive

## Approved intent

The owner approved making Rust native the default after the completed development
performance comparison, and ending feature development of the Python and hybrid
execution backends. Development evidence is sufficient for this adoption decision;
this does not change the historical official qualification policy or verdicts.

## Approaches

Adopt Rust native and freeze explicit legacy reference execution (selected): this
preserves comparison reproducibility, saved-result readers, and independent
oracles without maintaining competing production engines. Removing all Python
runtime modules would also remove shared verification dependencies and is outside
this migration. Keeping Python as the mixed default conflicts with the decision.

## Execution contract

- Supported project-mixed CLI and public API calls with no selector choose
  `rust-native`; `--event-engine rust` also selects native ownership.
- Event-only defaults remain Rust. Pure analog and legacy single-source routes
  keep their existing supported boundaries.
- Native defaults consume the same prepared bundles and identity-checked,
  supervised publication path as explicit `--cosim-backend rust-native`.
- Missing, incompatible, or unsupported native workers fail clearly with no
  Python fallback. Deadlines, cleanup, source spans and numeric policy remain.
- Explicit `python` and `rust-hybrid` selectors remain frozen reference interfaces
  for historical tests and reproducibility. They receive no new execution
  features. Offline Python verification and the Python frontend/CLI stay active.
- Preserve the pre-migration tree at local Git tag
  `archive/python-hybrid-backends-20261026` (commit
  `6fc0fc7b58177690f76737024517b3ff41c90963`). No tag push is implied.

## Evidence and checks

The frozen development comparison audited 1,920 trials, zero issues, 320 complete
cells. Native case-ratio medians: Docker worker 0.420737, CLI 0.732995; Podman
worker 0.423027, CLI 0.740174. The single Docker CLI exception remains recorded.
Audit SHA-256: `d9b576222277040b7ed68dde4a3d42a817e57ef2483ba207f079d9a41f0ab1e3`.

Cover default and explicit selection, prepared routing without an explicit
selector, missing native cleanup, event-only and reference compatibility, CLI
help, and CI selection. Run focused and broader Python regression tests and
short pinned-container CLI executions using the default on both launchers.
No repeat of the long benchmark is required for a routing-only change.
