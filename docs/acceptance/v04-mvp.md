# v0.4 Final MVP Acceptance

**Status:** Accepted on 2026-10-04.
**Contract:** [PRD Section 8](../PRD.md#8-final-mvp-acceptance-criteria).
**Scope:** The documented supported subset and noise-free six-source CDR at
1 Gb/s over 4096 UI, using explicit bridges and the unchanged numerical policy.
The v0.4 milestone label is distinct from the development package version
`0.1.0.dev0`; public release versioning belongs to M4.1.

## Acceptance matrix

This audits all ten PRD Section 8 criteria. Earlier checkpoint records are
cumulative evidence; historical failures are retained as diagnosis history.

| Criterion | Status | Requirement and evidence |
| --- | --- | --- |
| 1 | Passed | Cumulative v0.1-v0.4 contracts: [PRD](../PRD.md), [roadmap](../ROADMAP.md), [M3 acceptance](m3-3.md), the six-run [CDR qualification](cdr-clock-crossing.md) and full regression. |
| 2 | Passed | Benchmark admission and construct tests: [supported subset](../VERILOG_AMS_SUBSET.md), [project parsing](../../tests/frontend/test_project_parser.py), [support rejection](../../tests/frontend/test_support.py), [CDR backend tests](../../tests/backend/test_cdr_lowered_vco.py). |
| 3 | Passed | Deterministic, versioned, backend-neutral IR and mappings: [IR specification](../AMS_IR_SPEC.md), [project IR tests](../../tests/ir/test_project_ir.py), [codec tests](../../tests/ir/test_codec.py), matching clean-run artifacts. |
| 4 | Passed | Analog/event/bridge artifact generation and explicit unsupported failures: [architecture](../ARCHITECTURE.md), [mixed partition tests](../../tests/ir/test_mixed_partition.py), [public project CLI tests](../../tests/integration/test_project_cli.py). |
| 5 | Passed | Ordered synchronization and bounded same-time failure: [protocol](../COSIM_PROTOCOL.md), [runtime contracts](../../tests/runtime/test_cosim_contracts.py), [error tests](../../tests/runtime/test_cosim_errors.py), complete physical CDR runs. |
| 6 | Passed | Repeated nominal and refined clean runs under Docker/Podman produce equivalent artifacts and observations: [CDR qualification](cdr-clock-crossing.md), [physical CLI gate](../../tests/integration/test_cdr_physical.py). |
| 7 | Passed | All six required metric families pass against the independently repaired reference at unchanged limits: [CDR qualification](cdr-clock-crossing.md), [benchmark policy](../../benchmarks/cdr/policy.json). |
| 8 | Passed | Actionable source-located unsupported/invalid diagnostics: [frontend reporting](../../tests/frontend/test_report.py), [support tests](../../tests/frontend/test_support.py), [project input tests](../../tests/frontend/test_project_inputs.py), runtime error gates. |
| 9 | Passed | Captured source/stimulus/reference/configuration/toolchain/image/revision provenance, JSON verification and text/Markdown reports: [input validation tests](../../tests/verification/test_inputs.py), [reference tests](../../tests/verification/test_reference.py), [public physical CLI gate](../../tests/integration/test_cdr_physical.py). |
| 10 | Passed | Installed public analyze/compile/simulate/verify/report in pinned headless images, network disabled and no host Python dependency. [Profile contract](../CONTAINER_RUNTIME.md), exact [dependency lock](../../requirements.lock), matching development/CI native capabilities. |

## Numerical and cumulative evidence

The repaired reference is independently regenerated under recorded Python
3.12.3 and passes 10/5/2.5 ps convergence. Its archived original bundle and
explicit user-approved phase correction are recorded in
[the CDR repair record](cdr-clock-crossing.md). Sources, stimulus, bridges,
solver controls, budgets and comparison tolerances are unchanged.

Installed revision `a0091cc` passed nominal-1, nominal-2 and refined under each
launcher: all six families, byte-identical nominal repeats, matching
cross-launcher observations and 4,230 precision checks per launcher. Maximum
Vctrl difference is `2.6405229391901486e-10 V` nominal and
`2.6148824772143087e-10 V` refined. Recovery compares 3,968 post-acquisition bits
with zero errors. The accepted 128 ns acquisition, frequency, phase and UP/DN
activity limits are in the unchanged policy and per-run verification JSON.

The local main fast-forward to `239b419` changed only documentation after
`a0091cc`. Its required-container broad regression passed `1825 passed,
25 skipped` in `1771.44 s`, excluding the two separately executed primary
CDR/CP-PLL physical gates. The complete CP-PLL compatibility gate previously
passed all six runs (`7 passed` in `5654.44 s`); it is supporting compatibility
evidence, not the CDR acceptance oracle.

## Closing the profile contract

The final audit found two deployment gaps: no exact dependency lock, and the
development image did not build the current native capabilities. Commit
`31354ab` installs exact build/runtime/transitive test versions from
`requirements.lock`, disables subsequent dependency resolution/build isolation,
and makes both profiles build the same pinned native source and patches.
The locked lark version `1.3.1` matches the previously qualified installed
compiler. Container contract tests went RED on the missing lock, then GREEN;
container/documentation focused tests passed 70 tests.

## Final installed-profile qualification

Clean revision `3019ad271e9aaa35af0d84f255687243f21afb06` passed nine
commands per environment: isolated installed-package/pin checks, `env`,
`analyze`, IR compile, backend compile, full 4096 UI `simulate`, `verify`,
text report and Markdown report. All containers ran with networking disabled,
a read-only root/source and bounded writable artifacts/tmpfs. All four
`env` manifests report `validation_status: complete`; isolated Python resolves
AMSForge from `/opt/amsforge/venv/`, not host or checkout source. Python is
3.12.3 and lark is 1.3.1. Every exact dependency pin is checked at runtime.

The SHA-256 of `requirements.lock` is `b7cbf4fa5800834c0049efa8ad4936f962fb0d1781b34a4cc7b11d8857631a91`.

| Launcher | Profile | Image ID | Native library SHA-256 | Simulation wall time |
| --- | --- | --- | --- | --- |
| docker | ci | `sha256:b828dc56a043c19239cd3035004d256826995b64785883f35d87a2e0ec62f400` | `370f14762e976a7701c775bb1b0e3a8a340af9ab20b2b8aaa02a048b623fb024` | 220.20 s |
| docker | dev | `sha256:7a4e35bf7706c75c527bbf9aa13d8b76b4493ffdb947f3bb7cbb0f48afe0b563` | `c301705a7fb5590f7191303e6b71d15424f54ffee30f91003cb4cd5bd9ecebb0` | 219.52 s |
| podman | ci | `25aefaa05ef7a7b03d7f3ca853f47c2a17907def9f6a4d3f2ff528e96a6320d6` | `e5f1fe6a6fbc5dc6dd27eea43496b56a2d47157dbf0decadefd104bf4a941317` | 212.54 s |
| podman | dev | `fd970dbb565f5ed1c45c36b103d661a4c35106b774e738bf57c005409842d70d` | `d864accf399b12229e04336b95a43cf4f327258d8c504feb8efa70cc456448ff` | 215.59 s |

Image tags are `localhost/amsforge-v04-{ci|dev}:{docker|podman}-3019ad271e9a`.
Native binary identities can differ between builds; source/settings are pinned
and numerical observations agree. All six families pass in each profile.
Event, Vctrl, IR and source mapping artifacts are byte-identical across the four
profiles and match the prior accepted nominal CDR run.

| Artifact | SHA-256 |
| --- | --- |
| `cdr-events.ndjson` | `184b81611448975e4dc9b3c9b762ab48ee2fb7a6b81bc1d9591e9806462ddfc7` |
| `cdr-vctrl.ndjson` | `3c58db508939f6d50b816bc2abde26dac049b80ee7db04072e6ae8fce28d3f70` |
| `model.ir.json` | `700dc4e4a9538cfaf2794d85544796eb7fcfa1dc005b567c652a374b1783951d` |
| `origin-map.json` | `fcaaa7e9d51c840938bea48190974deb3ce6c9d96a7ae001578bb7d764cb71d3` |

Native compiled equality/rearm, near-event clock ordering, discontinuity, short
VCO and shared pause/feedback tests pass `16 passed, 3 skipped, 1 deselected`
in each environment. The three skips are optional old-library cases. The
deselected test is the redundant raw ngspice VCO full-horizon probe; its initial
Docker CI attempt was explicitly interrupted with SIGTERM after 354.21 s and
is retained as interrupted evidence, not a passing result. Full horizon
acceptance comes from the completed physical CDR workflows and the earlier
repeat/refinement qualification.

## Post-change regression and source continuity

The required-container broad regression at clean `3019ad2` completed with
`1 failed, 1826 passed, 25 skipped in 2284.01s (0:38:04)`.
It sets `AMSFORGE_REQUIRE_CONTAINER`, `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS`,
`AMSFORGE_REQUIRE_COSIM_CONTAINERS` and
`AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS` to `1`, then runs `pytest tests -q`.
Only `tests/integration/test_container_cp_pll_closed_loop.py` and
`tests/integration/test_cdr_physical.py` are excluded because their primary
physical gates are recorded separately above. Optional unavailable host/legacy
capabilities account for skips; required remaining container gates execute.

The sole failure is the pre-existing CPU accounting test: its worker slept
only 50 ms and could finish before two accounting samples on a loaded host.
A controlled 100 ms sampling delay reproduces the failure (one sample, 11 s
injected CPU rather than the expected 12 s). An isolated test copy went RED
with the original fixture (`1 failed, 11 passed`) and GREEN (`12 passed`)
with a worker handshake. The final test-only repair keeps the worker alive
until its second sample, and covers both immediate and delayed sampling.
Product resource accounting and all compiler/runtime sources are unchanged.
A second existing signal test used an 80 ms timer before worker readiness.
Controlled 100 ms startup reproduces its missing-marker failure; observing
a complete worker PID before sending the real signal passes both signal
cases, including intentionally delayed marker writes.
Commit `58431816e92432def4527eb885a4e0548cd309d0` repairs these test-only
scheduling assumptions. The corrected tracked supervisor suite passes
`12 passed` on the host (1.68 s) and installed pinned Docker CI (1.32 s).
The failed broad run and corrected focused run are distinct cumulative
evidence. The broad invocation is not represented as entirely passing.

After the final status updates, documentation, container-contract and corrected
supervisor checks pass `83 passed in 9.98s`. The focused command is
`PYTHONPATH=src:. python -m pytest tests/docs tests/container/test_container_contract.py tests/backend/test_project_job_supervisor.py -q`.

`git diff a0091cc..3019ad2 -- src benchmarks/cdr docker/ngspice` is empty.
The compiler/runtime, benchmark inputs and native patch sources therefore
retain their prior repeat/refinement qualification. The new pinned parser
version also matches the previously qualified installed parser. Final commits
following `3019ad2` change the test-only scheduling fixture
and documentation, receiving corrected supervisor and focused
documentation/container-contract checks; they do not redefine the measured
revision. This is cumulative acceptance evidence, not a claim that every
physical gate ran in one pytest invocation.

## Reproduce the headless workflow

Build a clean exported source context using the Docker/Podman commands in
[the container guide](../../docker/README.md). Mount source at `/workspace:ro`,
outputs at `/artifacts`, and an executable bounded `/tmp` tmpfs. Run every
command below with the image's `amsforge` entrypoint, `--network none` and a
read-only root filesystem:

```sh
amsforge env
amsforge analyze --project /workspace/benchmarks/cdr/project.json --bridges /workspace/benchmarks/cdr/bridges.json --format json
amsforge compile --project /workspace/benchmarks/cdr/project.json --bridges /workspace/benchmarks/cdr/bridges.json --emit-ir /artifacts/model.ir.json
amsforge compile --project /workspace/benchmarks/cdr/project.json --bridges /workspace/benchmarks/cdr/bridges.json --backend ngspice --output-dir /artifacts/compiled
amsforge simulate --project /workspace/benchmarks/cdr/project.json --bridges /workspace/benchmarks/cdr/bridges.json --testbench /workspace/benchmarks/cdr/testbench.cir --solver-profile /workspace/benchmarks/cdr/execution/solver-nominal.json --until-tick 4096000000 --output-dir /artifacts/run
amsforge verify /artifacts/run --reference /workspace/benchmarks/cdr --output-dir /artifacts/verification
amsforge report /artifacts/verification --format text --output /artifacts/report.txt
amsforge report /artifacts/verification --format markdown --output /artifacts/report.md
```

## Evidence retention and boundaries

Raw audit evidence is retained in the existing worktree's ignored
`.superpowers/sdd/2026-10-04-v04-acceptance/`; prior physical evidence remains in
`.superpowers/sdd/2026-10-03-cdr-clock-crossing/`. Git transfers tracked records
and the archived reference bundle, not ignored raw run directories.

Acceptance covers the specified subset and benchmark scenario. Full Verilog-AMS,
arbitrary mixed-domain models, noise equivalence, long-horizon BER and jitter
transfer remain outside this MVP. M4.1 follows acceptance with publication and
redistribution review, installation/release documentation, versioning and public
CI; v0.5 then introduces the agent skill.
