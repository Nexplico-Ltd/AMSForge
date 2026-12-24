# M7.3 closure handoff (2026-10-17)

## Status

M7.3 is complete. ADR-030 adopts the optional event-only Rust engine following the
owner's instruction to finish M7.3. Python remains the default and reference
implementation. Mixed and analog execution continue on Python. M7.2 remains
unaccepted and requires a separate qualifying candidate.

## Qualified code and evidence

Measured code: `bdabc0141e7b8d2bf4c6b2111af853b8e029a99c`. Closure changes only
documentation. Fresh Docker and Podman images passed both 112-trial engine arms
per launcher (448 successful trials total). Both comparisons were `success`;
all 14 scenarios met unchanged wall/RSS budgets. Primary wall ratios were
0.2261/0.2270 in Docker and 0.3495/0.3514 in Podman.

Focused: 608 passed, 5 skipped. Broad: 2557 passed, 77 skipped, 136 deselected under
ADR-028. Installed smoke: 8 passed. Profiles: 114 passed, 5 host-FST skips. Installed
FST: 7 passed. Independent RC/synchronization passed on both final images with
unchanged numerical policy and repeated byte-identical artifacts.

The authoritative results, limitations, image identities, exact commands and
archive hashes are in [the acceptance record](acceptance/m73-rust-event-core.md).
Machine-local evidence is retained under
`artifacts/m73-evidence/post-review-20261017/`, including verified archives,
comparison JSON, logs/XML, driver scripts and hash inventories. Historical failed
and superseded attempts remain intact. The two final official archives each have
4,307 verified files; raw copies were removed after archive verification.

## Future work

No M7.3 implementation or qualification work remains. Remote push and release
publication are separate operations. Future runtime code changes require new
clean-revision images and complete qualification before extending timing claims.
Keep explicit eligibility checks, no fallback, deterministic artifacts, source
spans and numerical tolerances. Do not claim mixed/analog Rust acceleration.

Reply in Japanese; repository documents, comments and commits use English.
