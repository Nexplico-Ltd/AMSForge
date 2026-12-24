# M6.1 probe selection and identity verification

## Scope and snapshot

The approved M6.1 design and implementation plan are in
`docs/superpowers/specs/2026-10-13-m6-1-probe-selection-identity-design.md`
and `docs/superpowers/plans/2026-10-13-m6-1-probe-selection-identity.md`.
The implementation branch is `feature/m6-1-probes`, based on `76fc9c3`.
The tested implementation snapshot is `a9e161cc0ff712584ce7eb0a2a20f860ded7276b`.
This record adds documentation only.

M6.1 implements deterministic signal inventory, hierarchical selectors,
strict YAML/JSON configuration, static adapter capabilities, validated probe
plans, content fingerprints, revalidation, and explicit approval through the
Python API and `probe list`, `probe validate`, and `probe approve` commands.
Recording and CSV/VCD export remain M6.2 work. Static validation does not
establish numerical or physical observability qualification.

## Regression evidence

The regression selection excludes `tests/verification` and tests matching
`cdr`, following the existing qualification boundary. The host used Python
3.13.5 with `requirements.lock` dependencies in a project virtual environment.
Container builds retained the pinned native recipes and Python 3.12.3.
No golden data, numeric tolerances, supervisor deadlines, or container recipes
were changed for qualification.

| Stage | Result |
| --- | --- |
| Unchanged supervisor tests in an isolated Linux PID namespace | 12 passed in 1.49 s |
| Broad selected host regression, with required Docker/Podman gates | 1,951 passed, 65 skipped, 136 deselected; two package failures and two package setup errors in 4,804.64 s |
| All package smoke tests in a disposable pinned development container | 6 passed in 76.70 s |
| Final probe suite completion gate | 89 passed in 27.68 s |

The package rerun includes both previously passing tests and all four failing
or erroring cases. Across the partitioned runs, all 1,967 selected, non-skipped
test cases passed. This is combined coverage evidence, not a claim that the
initial broad invocation returned success. Docker and Podman native mixed-signal
integration gates both passed in the broad run.

The supervisor partition isolates `/proc` from unrelated host processes.
The unchanged tests also passed 12/12 in a focused host run, but broad host
sampling could miss short-lived workers or exceed an accounting deadline.
Host-load accounting scalability therefore remains outside this evidence.

The four package problems came from the test environment: a child virtual
environment with `system_site_packages=True` sees the host base interpreter's
packages, not the parent virtual environment's dependencies; the parent uv
environment also lacked `pip`. The rerun mounted the checkout read-only in
`localhost/amsforge-m1.4:amsforge-dev-a9e161cc0ff7`, installed the exact lockfile
dependencies into that disposable container's base Python site-packages, and
ran the unchanged package tests. The actual wheel/sdist qualification tests
continued to use separate environments with `system_site_packages=False`.
The host Python installation was not modified.

The broad test environment used:

```sh
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH=src:.
export AMSFORGE_REQUIRE_CONTAINER=1
export AMSFORGE_REQUIRE_COSIM_CONTAINERS=1
export AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1
export AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1
unshare --user --map-current-user --pid --fork --mount-proc \
  .venv/bin/python -m pytest -q tests/backend/test_project_job_supervisor.py -ra
.venv/bin/python -m pytest tests -q --ignore=tests/verification \
  --ignore=tests/backend/test_project_job_supervisor.py -k 'not cdr' -ra
```

Skip reasons were: external CP-PLL sources not configured (23), host ngspice
shared library unavailable (1), native compiler/simulator unavailable for VCO
probes (23), legacy crossing negative-characterization binary not selected (2),
dedicated profile-image smoke deferred to its separate stage (6), explicit
native XSPICE image selection absent (8), and source-cross image selection
absent (2). This record does not claim those independent qualification gates.

## Final review and fixes

A fresh read-only reviewer examined `76fc9c3..1f8aa69` and reported six
Important findings, no Critical findings, and one documentation mismatch.
The six findings were reproduced with failing tests and fixed in one pass:

1. Native voltage and bridge remapping must require approval:
   `test_native_voltage_remapping_requires_approval` and
   `test_bridge_endpoint_remapping_requires_approval`.
2. Bridge capability requires static topology evidence:
   `test_sampled_bridge_requires_state_proof_without_feedthrough`,
   `test_d2a_bridge_requires_unique_external_source_of_declared_kind`, and
   `test_a2d_explicit_observation_topology`.
3. Pure analog designs must support voltage binding without an event partition:
   `test_pure_analog_voltage_static_binding`.
4. Invalid unrelated analog decks must not block event-only probes:
   `test_unrelated_invalid_analog_deck_does_not_block_event_probe`.
5. Malformed saved type discriminators must return validation diagnostics:
   `test_cli_rejects_wrong_saved_discriminator`.
6. Invalid Python selectors must aggregate diagnostics rather than crash:
   `test_invalid_python_requests_aggregate_diagnostics`.

Additional RED/GREEN checks cover deep saved JSON and structured internal CLI
errors. Positive capacitor, external-source, and supported A2D topology cases
guard against rejecting supported bindings. All these tests are in
`tests/probes/test_review_regressions.py` and passed in the selected regression.
The required `source_path` documentation mismatch was corrected to preserve
the engineering contract's documentation consistency. No minor findings remain
deferred. No second reviewer was dispatched.

## Execution ledger

The completed task ledger and all rulings are preserved below before removal
of this plan's ignored scratch workspace.

```text
# SDD ledger — plan: docs/superpowers/plans/2026-10-13-m6-1-probe-selection-identity.md

Execution: native, branch feature/m6-1-probes, base 76fc9c3.
Baseline: 68 elaboration/project IR tests passed (21.66s).
Tasks: 1 metadata; 2 inventory/selectors; 3 registry/resolution; 4 config;
5 capabilities; 6 validation/codecs; 7 revalidation; 8 approval; 9 CLI; 10 docs/regression.
Pre-flight 1 -> 2: source representative and port metadata consumed by inventory; compatible.
Pre-flight 2 -> 3/5/6: immutable inventory/context and canonical selectors; compatible.
Pre-flight 3/4 -> 6: ProbeConfig and registry shared; compatible.
Pre-flight 5 -> 6/7: environment logical bindings/fingerprints; compatible.
Pre-flight 6 -> 7/8/9: typed plan/result codecs; compatible.
Pre-flight 7 -> 8: pending proposal carries previous/candidate and diff; compatible.
Pre-flight 8 -> 9/10: explicit approval/check API; compatible.
Ruling: Native worktree service is unreachable; use ignored project-local git worktree — authorized plan isolation — no semantic cost.
Ruling: Subagent tools are now available; keep accepted native implementation, use fresh reviewer at end — skill requirement — review capability improves.
Task 1: complete (commits 76fc9c3..3e2dd4c, tests: .venv/bin/python -m pytest -q tests/frontend/test_elaboration.py tests/ir/test_project_ir.py → 71 passed in 22.39s)
Task 2: complete (commits 3e2dd4c..b19798d, tests: .venv/bin/python -m pytest -q tests/probes/test_selectors.py tests/probes/test_inventory.py tests/probes/test_canonical.py tests/frontend/test_elaboration.py → 49 passed in 9.69s)
Task 3: complete (commits b19798d..2ceb58d, tests: .venv/bin/python -m pytest -q tests/probes/test_operations.py tests/probes/test_resolution.py → 5 passed in 1.04s)
Task 4: complete (commits 2ceb58d..1c4cf2b, tests: .venv/bin/python -m pytest -q tests/probes/test_config.py → 11 passed in 0.08s)
Task 5: complete (commits 1c4cf2b..b420781, tests: .venv/bin/python -m pytest -q tests/probes/test_capability.py tests/backend/test_ngspice_cosim_config.py tests/bridges → 65 passed in 1.82s)
Task 6: complete (commits b420781..b018a64, tests: .venv/bin/python -m pytest -q tests/probes/test_fingerprints.py tests/probes/test_codec.py tests/probes/test_validation.py → 12 passed in 6.75s)
Task 7: complete (commits b018a64..2cd2781, tests: .venv/bin/python -m pytest -q tests/probes/test_revalidation.py → 4 passed in 2.31s)
Task 8: complete (commits 2cd2781..bb4b7a3, tests: .venv/bin/python -m pytest -q tests/probes/test_approval.py tests/probes/test_codec.py tests/probes/test_revalidation.py → 10 passed in 5.02s)
Task 9: complete (commits bb4b7a3..4cd674f, tests: .venv/bin/python -m pytest -q tests/probes tests/frontend/test_cli.py tests/integration/test_project_cli.py -k 'not cdr' → 104 passed, 3 deselected in 30.43s)
Task 10: Ruling: Commit the green public API/documentation snapshot before native regression gates — prepare-context rejects dirty input — final qualification evidence will identify this snapshot; cost if wrong: one corrective evidence commit.
Task 10: Ruling: Run final read-only review of the committed implementation alongside regression qualification — independent work on the same immutable snapshot — executor retains test-evidence gate; cost if wrong: reviewer lacks final test totals.
Final review: fresh reviewer Ptolemy, base 76fc9c3..1f8aa69; six Important findings accepted for one RED/GREEN fix pass.
Final: Ruling: Recording and CSV/VCD export remain M6.2 — explicitly accepted milestone boundary — cost if wrong: missing requested capture functionality.
Final: Ruling: Native numerical and physical qualification is not established by static probe validation — existing native gates retain independent scope — cost if wrong: overstated observability evidence.
Final: Ruling: Coherent artifact replacement authentication is excluded — accepted content-integrity contract provides no identity guarantee — cost if wrong: malicious replacement is not detected.
Final: Ruling: Correct the minor source_path documentation mismatch now — AGENTS requires documentation consistency — text-only correction, no semantic cost.
Task 10: Ruling: Partition broad regression by execution environment: unchanged supervisor lifetime tests in isolated Linux PID namespace, all remaining selected tests on host with required container flags and activated virtual environment — full host /proc sampling misses 50 ms workers while isolated and host focused runs both pass 12/12 — no skipped test or weakened deadline; cost if wrong: host-load accounting scalability remains unqualified.
Task 10: Ruling: Preserve the passing broad-test evidence and rerun only environment-failing package tests in a disposable pinned Python 3.12.3 development container, then close with the probe suite — unchanged source; missing host-base lark and virtualenv pip explain all four failures/errors; package suite passes 6/6 — cost if wrong: cross-environment interactions remain unqualified.
Task 10: complete (commits 4cd674f..a9e161c, tests: .venv/bin/python -m pytest -q tests/probes → 89 passed in 27.68s)
Final: fixed unapproved native remapping — test_native_voltage_remapping_requires_approval; test_bridge_endpoint_remapping_requires_approval RED→GREEN, selected regression 1967/1967 non-skipped cases across environment partitions; final probes 89/89.
Final: fixed unproven bridge capability — test_sampled_bridge_requires_state_proof_without_feedthrough; test_d2a_bridge_requires_unique_external_source_of_declared_kind; test_a2d_explicit_observation_topology RED→GREEN, selected regression 1967/1967 non-skipped cases across environment partitions; final probes 89/89.
Final: fixed pure analog partition rejection — test_pure_analog_voltage_static_binding RED→GREEN, selected regression 1967/1967 non-skipped cases across environment partitions; final probes 89/89.
Final: fixed unrelated invalid analog deck blocks event probes — test_unrelated_invalid_analog_deck_does_not_block_event_probe RED→GREEN, selected regression 1967/1967 non-skipped cases across environment partitions; final probes 89/89.
Final: fixed malformed saved discriminator crashes CLI — test_cli_rejects_wrong_saved_discriminator RED→GREEN, selected regression 1967/1967 non-skipped cases across environment partitions; final probes 89/89.
Final: fixed invalid Python selector crashes resolution — test_invalid_python_requests_aggregate_diagnostics RED→GREEN, selected regression 1967/1967 non-skipped cases across environment partitions; final probes 89/89.
Final review: all Important findings fixed; no deferred minors; documentation discrepancy corrected.
```
