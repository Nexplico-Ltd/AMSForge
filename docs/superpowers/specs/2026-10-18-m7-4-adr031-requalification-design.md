# M7.4 Re-qualification Under ADR-031 Design

Status: Draft for owner review. No tooling change, freeze or timing has been done.

## Purpose

Define a new, prospectively frozen qualification of the M7.4 Rust event runtime
compatibility expansion. The recorded M7.4 qualification no-go
(`docs/acceptance/m74-rust-event-parity.md`) stands until this qualification records
a result. Diagnostics under `artifacts/m74-fsync-os-20261018` attribute the large
run-to-run variation behind the earlier misses to final-trace and recording `fsync`
waits for ext4 journal commits, shared by both engine arms, and show that mixed
scenarios compare Python against Python. ADR-031 (accepted 2026-10-18 on `main`)
removes the mixed wall ratio as a pass/fail criterion and requires a before/current
regression comparison instead. This design applies ADR-031 and reduces the effect of
timing noise without weakening any threshold.

No gate formula, tolerance, durability rule, supported subset or default engine
changes. Python remains the default and reference engine. A Go result is a
qualification record only; adoption needs a separate owner decision in the manner of
ADR-030.

## Inputs and constraints

- Candidate product code is `main` at the integration commit `93ab678`, which contains
  the M7.4 candidate (`c2b2f61`) plus two behavior-preserving cost reductions: a single
  event-project preparation (`bce162e`) and concurrent synchronization of staged streams
  with unchanged durability. The owner chose this candidate on 2026-10-18 over measuring
  `c2b2f61` alone. The recorded M7.4 no-go measured `9d24c2f`, which has neither the
  later cost reductions nor the concurrent synchronization, so this qualification does
  not rely on those earlier samples. `src/` and `native/` stay byte-identical to
  `93ab678`. The measured revision is a later freeze commit that adds only measurement
  tooling, configuration and documentation; the freeze records an automated
  `src/`/`native/` diff against `93ab678` proving no product change.
- `scripts/performance/qualify_rust.py` requires the image revision to equal the clean
  checkout HEAD, so images are rebuilt from the freeze commit.
- Storage is the existing ext4 device (`/dev/sdc3`). No dedicated device is available.
  Noise is handled by design (interleaving, more samples) and by recording the
  environment, not by retrying or by changing durability.
- No retries, replacement samples, outlier removal, pooling of launchers or modes, or
  use of historical samples. Ordinary, instrumented and profiled results stay separate.
- Documents, comments and commits are English.

## Tooling changes (`scripts/performance/`)

1. **Interleaved arms.** `runner.py` gains an optional `--arms <json>`. Each arm has a
   label, a `PYTHONPATH` and an event engine. With arms, each scenario runs its warmups
   and ordinary repetitions alternating between arms (even repetitions A then B, odd B
   then A); instrumented and profiled trials run once per arm as before. Each arm
   writes the existing report tree (`control/`, `candidate/`), so current comparators
   work unchanged. Without `--arms` behavior is identical.
2. **Frozen configurations.** New `baseline-adr031.json` and `event-compat-adr031.json`
   copy the existing scenarios with `repetitions: 15`. The existing configurations and
   their hashes are untouched.
3. **Comparator.** New `compare_adr031.py`. Event scenarios use the existing formulas.
   Mixed scenarios do not gate on wall time; their wall ratios and per-pair ratio
   distribution are reported. Output identity, independent RC/synchronization checks,
   engine-selection evidence and the RSS budget remain gates for mixed scenarios. A
   regression test shows verdict equality with the current comparator on the recorded
   M7.4 event data.
4. **Regression comparison.** The M7.3 accepted wheel (`bdabc01`) and the candidate
   wheel are installed side by side and run with the Python engine as two arms over six
   frozen scenarios: `event-center`, `event-delay-100`, `event-compat-computed`,
   `mixed-center`, `mixed-probes-0`, `mixed-horizon-2000000`. Budgets are wall
   `C <= 1.05 B` and RSS `C <= B + max(0.05 B, 4194304)` on ordinary medians per
   launcher.
5. **Environment probe.** New `env_probe.py` runs on the host before and after each
   container execution and records PSI (io, cpu), `/dev/sdc3` diskstats, load, and a
   small `fsync` latency sample on the benchmark mount. It is record-only.
6. **Driver.** `qualify_rust.py` performs one container execution per launcher and
   configuration for both arms, runs the probe around it, writes the freeze and
   evidence inventory, and leaves status `failed` if anything is incomplete.

## Gates

Per launcher, all of the following must hold, and both Docker and Podman must pass.

| Gate | Requirement |
|---|---|
| G1 correctness | Existing correctness suites (native, installed, FST, synchronization, independent RC and recording) pass on the freeze revision. |
| G2 engine, event | Baseline event and four compatibility scenarios: wall median `<= 1.05` of Python; RSS `<= B + max(5%, 4 MiB)`; primary dense scenarios (`event-delay-1`, `event-horizon-200000`) `<= 0.80`. Compatibility scenarios need no minimum speedup. |
| G3 mixed (ADR-031) | Byte-identical canonical outputs after the established engine-identity validation, independent checks, engine-selection evidence, RSS budget. Wall ratio reported, not gated. |
| G4 regression | The six-scenario `bdabc01`/candidate comparison stays within budget. |
| G5 integrity | All trials succeed, no retry, replacement or exclusion, audit script verifies every canonical hash, freeze commit precedes timing. |

Ordinary: one excluded warmup and fifteen samples per arm, alternating order,
one instrumented and one profiled trial per arm. Supplementary, non-gating output:
per-pair ratio median and a Mann-Whitney comparison.

## Results and reporting

A miss in any gate is a No-go and is reported per gate and per scenario with
distributions; environment probe data may be cited as context but never invalidates a
result. A Go is recorded in a new acceptance record. The old record is not edited
except for a pointer to the new one. Expected duration is about 3 to 3.5 hours for both
launchers (estimate from the earlier 40 minutes per launcher for five samples).

## Testing

Tests precede implementation: arm schedule order and counts, arm configuration
validation, comparator behavior (mixed excluded from wall gating, event verdict
parity), probe parsers against fixture files, and the driver with a fake launcher in
the style of the existing qualification tests. Existing performance tests must keep
passing without `--arms`.

## Risks and open items

- With a shared device, noise on more than half of the runs can still move the
  median past the budget and produce another No-go.
- Whether the `bdabc01` wheel can be rebuilt reproducibly is unverified. If it cannot,
  the owner chooses another accepted revision before the freeze.
- `src/` and `native/` equality with `93ab678` is checked at freeze time, not before.
- The concurrent stream synchronization is part of the candidate. Its benefit was measured
  only in development runs (quiet host: no difference; competing writer: lower medians);
  a Go result therefore says nothing about that change on a quiet device beyond the
  correctness suites, and a No-go cannot be attributed to the Rust engine alone.
- Image rebuilds for the freeze revision are required for both launchers.

## Work sequence

Written plan, then test-driven tooling changes on branch `m74-adr031-requalification`,
then freeze and image build, then measurement and audit, then the acceptance record.
