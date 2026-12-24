# M7.4 Re-qualification Handoff

Written 2026-10-18 and updated 2026-10-19. The ADR-031 re-qualification is complete;
see `docs/acceptance/m74-rust-event-parity-adr031-20261019.md` and retained evidence at
`artifacts/m74-requalification-20261019/`.
Conversation language with the owner is Japanese; documents, comments and commits are
English (see `AGENTS.md`).

## Where things stand

- The qualification work is complete. The owner authorized Rust adoption and
  source push on 2026-10-19; ADR-032 records the accepted scope.
- Full suite on `93ab678`: 2850 passed, 334 skipped, 0 failed (container tests included,
  on a clean tree). The skipped tests were not inspected.
- The original M7.4 qualification no-go remains recorded in
  `docs/acceptance/m74-rust-event-parity.md`. The later ADR-031 re-qualification passed;
  ADR-032 adopts the qualified optional Rust extension. ADR-033 subsequently makes
  it the event-only default; Python remains the reference and mixed/analog engine.
- ADR-031 is **Accepted** (2026-10-18): mixed scenarios run Python in both arms, so their
  wall ratio is reported as a noise control instead of gated; shared-code regressions are
  checked by a two-wheel Python-versus-Python comparison. The new protocol was frozen
  before timing and completed on Docker and Podman.

## Why we are here

Diagnostics under `artifacts/m74-fsync-os-20261018/REPORT.md` show the large run-to-run
variation behind the earlier misses sits in final trace/recording `fsync` calls waiting
for ext4 journal commits (`jbd2_log_wait_commit`), identical in both engine arms. The
Rust engine is faster on event workloads (ratios 0.15 to 0.88 in ordinary runs) but
cannot beat Python on mixed scenarios, which execute Python in both arms. Short event
scenarios are dominated by fixed cost (startup, preparation), which limits the visible
Rust gain.

## Decisions taken (owner, 2026-10-18)

1. Candidate for the new qualification: **`main` at `93ab678`**, i.e. the M7.4 candidate
   (`c2b2f61`) plus single event-project preparation (`bce162e`) plus concurrent stream
   synchronization (durability unchanged). Rationale and caveat are in the design spec.
2. Noise handling: 15 ordinary samples per arm, interleaved arms with alternating order,
   unchanged gate formulas, record-only environment probe, no retries or replacements.
   Storage is the existing persistent ext4 device; no dedicated device is available.
3. Mixed scenarios do not gate on wall time (ADR-031). Dense `0.80` applies only to
   `event-delay-1` and `event-horizon-200000`.
4. A Go is only a qualification record. Adoption needs a separate decision like ADR-030.

## Documents to read

- Design: `docs/superpowers/specs/2026-10-18-m7-4-adr031-requalification-design.md`
- Plan (all code tasks done): `docs/superpowers/plans/2026-10-18-m7-4-adr031-requalification.md`
- ADR-031 and the M7.4 outcome note: `docs/DECISIONS.md`
- Tooling description: `docs/PERFORMANCE.md` ("M7.4 finalization cost reductions" and
  "M7.4 re-qualification tooling under ADR-031")

`docs/superpowers/` is git-ignored; new files there need `git add -f`.

## What was built (all under `scripts/performance/`)

`arms.py`, `loaded_code.py`, `runner.py --arms`, `baseline-adr031.json`,
`event-compat-adr031.json`, `regression-adr031.json`, `compare_adr031.py`,
`compare_regression.py`, `env_probe.py`, `freeze_adr031.py`, `qualify_adr031.py`,
`audit_adr031.py`; product-side `runtime/durable_sync.py` and the `seal`/`sync`/
`close_sealed` split of `TraceSink` and `RecordingSink`. Tests live in
`tests/performance/` and `tests/runtime/test_durable_sync.py`.

Evidence of the concurrent-synchronization benefit (development runs, not qualification):
quiet host, no difference (ratio about 0.995); with a competing `fsync` writer on the same
ext4 device, medians 0.67 to 0.83 of before on the host and 0.82 to 1.07 in containers
(effect depends on the environment). Never cite these as qualification evidence.

## Completed re-qualification

- Freeze revision `d4022576ed3ddf1b553ae4f3b61b24a6f23ed28d`; configuration freeze,
  wheels, images, tests, timing gates and audits are documented in the acceptance record.
- Docker and Podman passed all 14 baseline, four compatibility and six shared-code
  regression scenarios. Both independent audits passed all checks.
- Host focused suite: 589 passed, 237 skipped. Each launcher's installed focused suite:
  809 passed; independent physical suites: 4 passed, 1 optional skip.
- After the qualification Go, the owner authorized adoption and push; ADR-032
  records that separate decision. ADR-033 subsequently changes the event-only
  default; release publication remains separate.

## Follow-up boundary

The qualification work is complete. Any further performance experiment needs
an explicitly scoped proposal, a new freeze, and fresh evidence. ADR-032 authorizes
adoption and source push. ADR-033 selects Rust by default for event-only simulation;
mixed/analog execution remains Python/ngspice and release publication is separate.

## Verified facts and gotchas

- `pip install --no-deps --no-index --target /tmp/<role> WHEEL` works in the images with a
  read-only root and 256 MiB `/tmp` tmpfs for Docker and Podman (3.4 MB each); the images
  set no `PYTHONPATH`, working directory `/workspace`, user `1000:1000` (Podman rootless
  needs `--user 0:0`, handled by `qualify_rust.prepare`).
- The Rust extension is built for a specific protocol; an image from a different branch
  fails with "Rust event engine protocol is incompatible". Use images built from the
  freeze commit.
- `measured()` scopes use a `ContextVar`: new threads lose it unless the context is
  copied (`durable_sync.run_concurrently` does this; a test pins it).
- Do not run `pkill -f <pattern>` from the agent shell; it matches and kills the shell.
- Run full-suite runs without concurrent edits; the container tests need a clean tree.
- The interleaved runner stores `loaded-code.json` once per arm, not per trial, to keep
  trials inside the documented launch-to-exit timing boundary.

## Deferred minor findings (from the final review)

- The evidence root is mounted read-write at `/artifacts`, so a trial could alter arms,
  freeze or wheel files before hashing.
- `qualify_adr031` compares the checkout configuration with itself instead of with the
  frozen file hashes.
- Instrumented and profiled trials always run arm 0 first.
- A probe exception in the `finally` block could drop an execution row.
- `compare_regression` accepts trials without engine evidence.
- Arm labels `inputs` and `trials` are accepted.

## Remaining work

- Mixed/analog Rust acceleration requires separate scope.
- Deferred tooling findings above remain follow-up items.
