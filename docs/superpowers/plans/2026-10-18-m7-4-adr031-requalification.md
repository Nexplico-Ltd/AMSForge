# M7.4 Re-qualification Under ADR-031 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the measurement tooling, frozen configurations and freeze procedure for a new M7.4 qualification under ADR-031, without changing product code.

**Architecture:** Extend `scripts/performance/` so one runner invocation executes two arms interleaved and writes the existing per-arm report trees; add an ADR-031 comparator, a two-wheel regression comparator, a record-only host environment probe, a freeze builder and a driver. Existing configurations, comparators and the old driver stay untouched.

**Tech Stack:** Python 3.12 (pinned container), pytest, Docker and Podman, existing `amsforge.performance` codec/model modules.

**Spec:** `docs/superpowers/specs/2026-10-18-m7-4-adr031-requalification-design.md`

## Global Constraints

- `src/` and `native/` stay byte-identical to `93ab678` (the candidate base; `freeze_adr031 --candidate-base 93ab678`); only `scripts/performance/`, `tests/performance/` and `docs/` change.
- Existing `baseline.json` (sha256 `86a42a48165e716e250d2744167b394b2611a8fd4bf2b136aa8d88ee918bdc18`) and `event-compat.json` (sha256 `6eb0b79a78b27d0780a079af34ca6799acd3f9ed25b79e83ae458e67d465d3a8`) are not edited.
- Gate formulas unchanged: wall `C <= 1.05 B`; dense (`event-delay-1`, `event-horizon-200000`) `C <= 0.80 B`; RSS `C <= B + max(0.05 B, 4194304)`.
- Ordinary protocol: 1 excluded warmup, 15 samples per arm, alternating arm order, 1 instrumented and 1 profiled trial per arm.
- No retries, replacement samples, outlier removal, pooling of launchers or modes; the environment probe never gates.
- Comments, documents and commits are English; commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_011ZoFxv35p5yF88m7ASqUuS`.
- Run tests with `PYTHONPATH=src:. python -m pytest ...` from the worktree root `.worktrees/m74-adr031-requalification`.
- Mixed scenarios resolve to the Python engine in both arms (`scripts/performance/engine_policy.py::scenario_engine`).

## Review Focus

1. A trial fails in the middle of an interleaved schedule: no retry, the failure is recorded, the schedule still completes or retains its private stage (Task 4).
2. Malformed arm files: duplicate labels, three arms, unknown engine, relative `pythonpath`, unknown fields are rejected before any trial runs (Task 3).
3. A mixed scenario whose RSS exceeds budget or whose engine evidence is wrong must still fail even though its wall ratio is not gated (Task 5).
4. Dense `0.80` targets must apply only to the two baseline scenarios, never to compatibility scenarios (Task 5).
5. PSI disabled or `/proc/diskstats` row missing is recorded as unavailable with a reason, never as zero (Task 7); a freeze with changed `src/` or `native/` is refused (Task 9).

---

### Task 1: Compare reader accepts the configured repetition count

**Files:**
- Modify: `scripts/performance/compare.py:29-64` (`_read`)
- Test: `tests/performance/test_compare.py`

**Interfaces:**
- Produces: `_read(root, *, frozen_config=None)` validates `config.repetitions` ordinary samples and `required_repetitions == config.repetitions` instead of the constant 5.

- [ ] **Step 1: Write failing tests** in `tests/performance/test_compare.py`, reusing its existing matrix-building helper (read it first; add a `repetitions` parameter defaulting to 5): `test_read_accepts_configured_fifteen_repetitions` builds a matrix from a config with `repetitions: 15` and asserts `_read(root, frozen_config=cfg)` returns 15 ordinary rows per scenario; `test_read_rejects_missing_ordinary_sample` removes one ordinary row and asserts `ValueError`.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python -m pytest tests/performance/test_compare.py -q` — expect the two new tests to fail.
- [ ] **Step 3: Replace** `range(5)` with `range(config.repetitions)` and `required_repetitions=5` with `required_repetitions=config.repetitions` in `_read`.
- [ ] **Step 4: Run** the whole `tests/performance` directory — all pass (existing five-repetition tests unchanged).
- [ ] **Step 5: Commit** `test: let the comparison reader follow configured repetitions`.

### Task 2: Frozen ADR-031 configurations

**Files:**
- Create: `scripts/performance/baseline-adr031.json`, `scripts/performance/event-compat-adr031.json`, `scripts/performance/regression-adr031.json`
- Test: `tests/performance/test_adr031_config.py`

**Interfaces:**
- Produces: three configs parseable by `amsforge.performance.codec.parse_config`, all with `warmups: 1`, `repetitions: 15`, `sample_interval_seconds: 0.01`, `timeout_seconds: 300`. The first two copy the scenarios of `baseline.json` / `event-compat.json`. `regression-adr031.json` holds exactly `event-center`, `event-delay-100`, `event-compat-computed`, `mixed-center`, `mixed-probes-0`, `mixed-horizon-2000000` with the parameters they have in their source configs.

- [ ] **Step 1: Write tests**: `test_scenarios_match_source_configs` (scenario tuples equal the originals, only `repetitions` differs), `test_regression_scenarios_are_the_frozen_six` (ids in the order above, each equal to its source scenario), `test_original_configs_are_unchanged` (sha256 of `baseline.json` and `event-compat.json` equal the values in Global Constraints).
- [ ] **Step 2: Run** the new test file — fails (files missing).
- [ ] **Step 3: Create** the three JSON files by copying scenarios from the sources and setting `repetitions` to 15.
- [ ] **Step 4: Run** the test file — passes.
- [ ] **Step 5: Commit** `perf: freeze ADR-031 qualification configurations`.

### Task 3: Arm definitions and interleaved schedule

**Files:**
- Create: `scripts/performance/arms.py`
- Test: `tests/performance/test_arms.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Arm: label: str; pythonpath: str | None; event_engine: str`
  - `parse_arms(data: bytes) -> tuple[Arm, Arm]` — JSON `{"schema_version":"1.0","arms":[{"label","pythonpath","event_engine"},{...}]}`; exactly two arms; labels unique and matching `[a-z][a-z0-9-]{0,31}`; `event_engine` in `python|rust`; `pythonpath` null or an absolute path string; unknown fields rejected; failures raise `ValueError`.
  - `interleaved_schedule(config: BenchmarkConfig, arms: tuple[Arm, Arm]) -> list[tuple[Scenario, str, int, bool, int]]` — items `(scenario, mode, repetition, warmup, arm_index)`.

- [ ] **Step 1: Write tests**: parse accepts the valid file; rejects duplicate labels, one arm, three arms, engine `go`, relative `pythonpath`, extra key. Schedule with `warmups=1, repetitions=3` for one scenario returns exactly `[(warmup0: arm0, arm1), (rep0: arm0, arm1), (rep1: arm1, arm0), (rep2: arm0, arm1), (instrumented0: arm0, arm1), (profiled0: arm0, arm1)]`; for the real 15-repetition config the count is `scenarios * 2 * (1 + 15 + 2)`, and over any two consecutive repetitions each arm runs first once.
- [ ] **Step 2: Run** — fails (module missing).
- [ ] **Step 3: Implement** `arms.py`; use `amsforge.performance.codec.require/shape/loads` for validation like `scripts/performance/trial.py`. The warmup index uses the same alternation rule as repetitions (warmup 0 follows the even rule).
- [ ] **Step 4: Run** — passes.
- [ ] **Step 5: Commit** `perf: define interleaved benchmark arms`.

### Task 4: Runner executes arms and trials record loaded code

**Files:**
- Create: `scripts/performance/loaded_code.py`
- Modify: `scripts/performance/runner.py` (`execute`, `run_trial`, `main`), `scripts/performance/trial.py`
- Test: `tests/performance/test_runner_arms.py`, `tests/performance/test_loaded_code.py`

**Interfaces:**
- Consumes: `parse_arms`, `interleaved_schedule` (Task 3).
- Produces:
  - `loaded_code.identity(package_dir: Path | None = None) -> dict` returning `{"package_path": str, "sha256": str}` where `sha256` hashes the sorted `(relative path, file sha256)` pairs of every `.py` file in the `amsforge` package directory (default: the imported `amsforge` package).
  - `execute(..., env: dict[str, str] | None = None)` passes `{**os.environ, **env}` to `Popen` when `env` is given.
  - `run_trial(..., environment: dict[str, str] | None = None)` forwards it to `execute`.
  - `trial.main` writes `loaded-code.json` (output of `identity()`) into the trial directory before the handshake release.
  - CLI: `--arms PATH` (mutually exclusive with an explicit `--event-engine`; `--event-engine` default becomes `None`, resolved to `python`). With arms, `--output-dir` becomes a directory containing one complete report tree per arm label, each identical in structure to a single-arm output (`environment.json` carries that arm's `event_engine_policy`). Trials execute in `interleaved_schedule` order; an arm's `pythonpath` becomes `PYTHONPATH` for its trial processes.

- [ ] **Step 1: Write tests**: `test_loaded_code_identity_hashes_package_files` (temporary package directory; changing a file changes `sha256`; renaming changes it; non-`.py` files ignored). In `test_runner_arms.py`, monkeypatch `run_trial` with a recorder: `test_arms_run_in_interleaved_order` asserts the call sequence equals the schedule for a two-repetition tiny config; `test_arms_layout` asserts `output/control/summary.json` and `output/candidate/summary.json` exist and each `environment.json` has the arm's engine; `test_failed_trial_is_retained_without_retry` makes one call return a `semantic_failure` record, asserts each key is called exactly once, the exit code is 1 and the failed trial appears in that arm's summary; `test_arms_conflicts_with_event_engine` asserts exit code 2. Existing `tests/performance/test_runner.py` must pass unchanged.
- [ ] **Step 2: Run** the new tests — fail.
- [ ] **Step 3: Implement** the interfaces above; refactor `main` only as far as needed to build one stage per arm and publish each stage to `output/<label>` through `_publish_new_directory`, reusing the existing summary/report code per arm.
- [ ] **Step 4: Run** `tests/performance` — all pass.
- [ ] **Step 5: Commit** `perf: run interleaved arms and record loaded code per trial`.

### Task 5: ADR-031 engine comparator

**Files:**
- Create: `scripts/performance/compare_adr031.py`
- Test: `tests/performance/test_compare_adr031.py`

**Interfaces:**
- Consumes: `_read(root, *, frozen_config)` (Task 1), `compare_rust._engines`, `engine_policy.scenario_engine`.
- Produces: `compare_runs(control: Path, candidate: Path, *, config: Path) -> dict` returning the same top-level shape as `compare_rust.compare_runs` plus, per scenario: `gated_wall: bool` (False for ids starting `mixed-`), `pair_ratios: list[float]` (candidate/control wall per ordinary repetition), `pair_ratio_median: float`, `mann_whitney_p: float`. For mixed scenarios `passed` depends on RSS only (plus the output identity below). Every scenario also records `output_identity: bool`: for ordinary repetition 0 of both arms, each of `events.ndjson`, `assignments.ndjson`, `synchronization.ndjson`, `sampled-voltages.ndjson`, `voltages.ndjson` and `probe-observations.ndjson.gz` that exists in either arm must exist in both with identical sha256; `manifest.json` and `probe-recording.json` are excluded because they carry the engine identity and are covered by the G1 suites. A false value makes `passed` false. Dense targets apply only when `config.name == 'baseline-adr031.json'` and the scenario is `event-delay-1` or `event-horizon-200000`. Also `mann_whitney_p(less: list[float], greater: list[float]) -> float` (one-sided, normal approximation with tie correction, non-gating) and a CLI `--control --candidate --config --output` writing the report exclusively like `compare_rust.main`.

- [ ] **Step 1: Write tests** using the fixture builder of `tests/performance/test_compare_rust.py` (read it first): `test_event_verdict_matches_compare_rust` builds a five-repetition matrix with the old frozen config and asserts the event scenarios' `passed`, `ratio` and dense target results equal `compare_rust.compare_runs` output; `test_mixed_wall_miss_is_reported_not_gated` makes a mixed scenario's candidate wall 1.5x control and asserts `passed is True`, `gated_wall is False`, ratio recorded; `test_mixed_rss_miss_fails`; `test_mixed_engine_evidence_mismatch_raises` (candidate mixed trial claiming Rust actual engine raises `ValueError`); `test_output_identity_mismatch_fails_even_for_mixed` (change one byte of `events.ndjson` in the candidate trial directory) and `test_output_identity_ignores_manifest` (differing `manifest.json` still passes); `test_dense_targets_not_applied_to_compat_config`; `test_mann_whitney_p_separated_and_identical` (two completely separated 15-element lists give `p < 0.001`, identical lists give `p > 0.4`).
- [ ] **Step 2: Run** — fails.
- [ ] **Step 3: Implement** by following `compare_event_compat.compare_runs` structure with the parameterized config and the mixed rule; derive `pair_ratios` from the `trials` rows of `summary.json` sorted by repetition, excluding warmups.
- [ ] **Step 4: Run** `tests/performance` — passes.
- [ ] **Step 5: Commit** `perf: compare engine matrices under ADR-031`.

### Task 6: Two-wheel regression comparator

**Files:**
- Create: `scripts/performance/compare_regression.py`
- Test: `tests/performance/test_compare_regression.py`

**Interfaces:**
- Consumes: Task 4 output layout and `loaded-code.json`; `regression-adr031.json` (Task 2).
- Produces: `compare_regression(before: Path, after: Path, *, expected: dict[str, str]) -> dict` where `expected = {"before": <loaded-code sha256>, "after": <loaded-code sha256>}`. It requires the six frozen scenarios, every trial `status == "success"`, every trial's `loaded-code.json` `sha256` equal to the expected value of its arm, both arms on the Python engine, and reports per scenario wall/RSS medians, ratio, limit and pass using the Global Constraints formulas. Status `success` only if all pass. CLI `--before --after --expected-json --output`.

- [ ] **Step 1: Write tests** building a synthetic pair of arm trees: `test_within_budget_passes`, `test_wall_regression_fails_with_ratio_reported`, `test_rss_regression_fails`, `test_wrong_loaded_code_digest_raises` (one trial digest differs from `expected`), `test_missing_scenario_raises`, `test_failed_trial_raises`.
- [ ] **Step 2: Run** — fails.
- [ ] **Step 3: Implement**, reading `summary.json` groups the same way `compare_event_compat` does.
- [ ] **Step 4: Run** — passes.
- [ ] **Step 5: Commit** `perf: compare two wheels for shared-code regressions`.

### Task 7: Record-only environment probe

**Files:**
- Create: `scripts/performance/env_probe.py`
- Test: `tests/performance/test_env_probe.py`, fixtures under `tests/performance/fixtures/env_probe/`

**Interfaces:**
- Produces:
  - `parse_pressure(text: str) -> dict` for `/proc/pressure/*` lines (`some`/`full` with `avg10/avg60/avg300/total`).
  - `parse_diskstats(text: str, device: str) -> dict | None` returning the named fields of the row for `device` (including flush fields), `None` if the row is absent.
  - `snapshot(mount: Path, *, device: str, proc: Path = Path('/proc'), fsync_samples: int = 50) -> dict` returning `{"pressure": {...}, "diskstats": ..., "loadavg": [...], "fsync_ms": [...]}`; any unreadable source becomes `{"available": false, "reason": str}`; the fsync sample writes 4 KiB to a new file under `mount`, times `os.fsync`, removes the file, and records `fsync_samples` durations in milliseconds.
  - CLI `--mount --device --output` (exclusive create).

- [ ] **Step 1: Write tests**: parser tests on fixture text (PSI sample, diskstats with and without the row), `test_snapshot_marks_missing_pressure_unavailable` (proc directory without `pressure`), `test_snapshot_fsync_sample_count_and_cleanup` (50 samples, no leftover file).
- [ ] **Step 2: Run** — fails.
- [ ] **Step 3: Implement** the module; no values are synthesized when a source is missing.
- [ ] **Step 4: Run** — passes.
- [ ] **Step 5: Commit** `perf: record host storage and pressure before measurements`.

### Task 8: Freeze builder

**Files:**
- Create: `scripts/performance/freeze_adr031.py`
- Test: `tests/performance/test_freeze_adr031.py`

**Interfaces:**
- Consumes: `loaded_code.identity` (Task 4).
- Produces: `build_freeze(repo: Path, candidate_base: str, wheels: dict[str, Path], files: list[Path]) -> dict` returning `{"revision", "candidate_base", "product_tree_equal": true, "wheels": {role: {"sha256", "loaded_code_sha256"}}, "files": {relative path: sha256}}`. It raises `ValueError` if the tree is dirty, `HEAD` is not a descendant of `candidate_base`, or `git diff --name-only <candidate_base> HEAD -- src native` is non-empty. `loaded_code_sha256` is computed by extracting the wheel to a temporary directory and calling `identity()` on its `amsforge` directory. CLI writes `freeze.json` exclusively.

- [ ] **Step 1: Write tests** in a temporary git repository: `test_equal_product_tree_is_accepted`, `test_changed_src_is_refused`, `test_changed_native_is_refused`, `test_dirty_tree_is_refused`, `test_wheel_digest_matches_directory_identity` (build a tiny wheel zip containing `amsforge/a.py`).
- [ ] **Step 2: Run** — fails.
- [ ] **Step 3: Implement** with `subprocess` git calls and `zipfile`.
- [ ] **Step 4: Run** — passes.
- [ ] **Step 5: Commit** `perf: freeze the re-qualification inputs`.

### Task 9: Qualification driver

**Files:**
- Create: `scripts/performance/qualify_adr031.py`
- Test: `tests/performance/test_qualify_adr031.py`

**Interfaces:**
- Consumes: `qualify_rust.prepare`, `qualify_rust.hash_evidence`, `qualify_rust.check_hashes`, `qualify_rust._launch`, `qualify_rust._capture`, `qualify_rust._cleanup` (reuse), `env_probe.snapshot` (Task 7), arm file format (Task 3).
- Produces: `run_qualification(launcher: str, image: str, evidence_root: Path, *, freeze: Path, wheels: dict[str, Path], device: str) -> dict`. Per launcher it makes three container executions in this order: baseline matrix (`baseline-adr031.json`, arms `control` Python / `candidate` Rust, no `pythonpath`), compatibility matrix (`event-compat-adr031.json`, same arms), regression (`regression-adr031.json`, arms `before` `/tmp/before` Python and `after` `/tmp/current` Python, wheels mounted read-only at `/wheels/<role>` and installed offline with `pip install --no-deps --no-index --target /tmp/<role>` before the runner starts). Arm files are written under `evidence_root` and visible in the container at `/artifacts/arms-<name>.json`. `env_probe.snapshot` runs on the host before and after each execution and is stored under `evidence_root/probes/`. The report has `status` `executed` only if all exit codes are 0, and is followed by `sha256.json` and `check_hashes`. Failures are retained, never retried. CLI mirrors `qualify_rust.main` plus `--freeze --wheel-before --wheel-after --device`.

- [ ] **Step 1: Write tests** in the style of `tests/performance/test_qualify_rust.py` (monkeypatch `_capture`, `_launch`, and the probe): `test_three_executions_in_frozen_order_with_arm_files`, `test_probes_wrap_every_execution`, `test_failed_execution_marks_report_failed_and_keeps_logs`, `test_existing_evidence_root_is_refused`, `test_hashes_detect_modification`.
- [ ] **Step 2: Run** — fails.
- [ ] **Step 3: Implement** the driver.
- [ ] **Step 4: Run** `tests/performance` — passes.
- [ ] **Step 5: Commit** `perf: drive the ADR-031 qualification matrices`.

### Task 10: Documentation

**Files:**
- Modify: `docs/PERFORMANCE.md`

- [ ] **Step 1: Append** a "M7.4 re-qualification under ADR-031" section: arms file format, interleaved schedule, the three comparators with example commands, the probe being record-only, the freeze requirement, and that the old driver and comparators remain for historical records.
- [ ] **Step 2: Run** `PYTHONPATH=src:. python -m pytest tests/performance -q` — passes.
- [ ] **Step 3: Commit** `docs: describe the ADR-031 re-qualification tooling`.

---

## After the code tasks (operations; each needs owner go-ahead)

1. Run the full suite on the clean branch (`PYTHONPATH=src:. python -m pytest tests -q`).
2. Build wheels with `pip wheel --no-deps --wheel-dir <dir> <checkout>` for the freeze commit and for `bdabc01` (checkout in a temporary worktree). If the `bdabc01` build cannot be reproduced, stop and ask the owner for another accepted revision.
3. Run `freeze_adr031.py`; commit `freeze.json` and the wheels' hashes before any timing.
4. Rebuild the runtime images from the freeze commit for Docker and Podman using the container build procedure of the M7.4 qualification (not yet verified for this revision).
5. Run `qualify_adr031` for Docker then Podman sequentially with no other builds or tests running; expect about 3 to 3.5 hours.
6. Run `compare_adr031` (baseline and compatibility) and `compare_regression` per launcher; run the correctness suites (G1) on the freeze revision.
7. Write the acceptance record and add a pointer from `docs/acceptance/m74-rust-event-parity.md`. A Go does not adopt Rust; adoption needs a separate decision.
