# CDR Public Verification and Measured Correlation

## Status and scope

Public saved-run `verify` and standalone `report` are implemented for
`cdr-nominal-4096ui-v1`, verification schema 1.0. The first complete physical
execution fails the frozen six-family correlation. This record does not
qualify CDR correlation, clean Docker/Podman final system acceptance, release
readiness, or the MVP. Reference sources, measurement code, policy, stimulus,
golden data, convergence, and reference provenance remain unchanged.

## Immutable physical execution

Execution revision: `cd502de7cb5df429314366544127c06aab11336a`, clean export
from `docker/prepare-context.sh`, unchanged pinned `docker/Dockerfile.ci`.

- Execution image: `localhost/amsforge-cdr:correlation-cd502de`.
- Local image ID: `sha256:87997e39d2e16f51e4615beabf4ae0c8f7c6605baced2caa8b149ca1753223d6`.
- Base: `docker.io/hpretl/iic-osic-tools:2025.01`, digest
  `sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`.
- OpenVAF 23.5.0; ngspice 44.2; one OpenMP thread.
- Native shared library SHA-256:
  `f33438a27e7688de961aa060cc24af885da2e1f57dc86cca9077ea2a2f9410aa`.
- Native storage capability: `circuit-scoped-save-none-v2`.
- Analog strategy: `zero-origin-integral-modulo-v1`, one source-mapped helper.
- Horizon: 4096 UI / 4.096 us; UI: 1 ns; maximum step: 1 ps;
  event-time tolerance: zero; simulation wall timeout: 1800 seconds.
- Source simulation elapsed: 446.269230 seconds; gate elapsed: 449.40 seconds;
  maximum resident set: 114724 KiB.
- Observations: 4097 Vctrl grid points and 4096 rising-clock decisions.
- `cdr-events.ndjson` SHA-256:
  `d32a0df0b5c4c58ad5ff76effdfd85fd69cac66806bfa8a26c2cbce8bad08abf`.
- `cdr-vctrl.ndjson` SHA-256:
  `5b9213ebe9d17e49243b648ef6fc74f739c34045c54316cfcf1800c54063f022`.

The mandatory command was `python3 -m pytest -q -p no:cacheprovider
tests/integration/test_cdr_physical.py --basetemp=/artifacts/physical`, inside
the read-only image with a writable evidence mount and
`AMSFORGE_REQUIRE_NGSPICE_COSIM=1`. The named gate
`test_cdr_physical_correlates_through_public_cli` failed at its first verify
assertion, initially with input error 2. Verification rebuilt bridge spans
with an invented configuration path. A test-first correction now preserves
the recorded diagnostic path without reading it. Another test-first correction
validates inclusive endpoint records but measures stimulus/recovery on the
frozen half-open interval. Neither correction changes the physical trace.
The second planned source simulation was not reached; repeated physical
correlation acceptance remains incomplete.

Raw evidence is retained, ignored by Git, under the worktree's
`.superpowers/sdd/2026-09-30-m4-cdr-correlation/physical-cd502de/`.
The original DUT is `physical/test_cdr_physical_correlates_t0/cdr-physical-0`.
Its saved source/configuration bytes substantiate execution hashes even when
the original `/opt/amsforge/source` checkout is absent.

## Measured six-family outcome

The corrected verification processing returns 1 and publishes a complete
failed result. These measurements use the unchanged physical trace and frozen
policy; the clean verifier identity and repeat evidence are recorded separately
below.

| Family | Measured evidence | Frozen limit | Outcome |
| --- | --- | --- | --- |
| Acquisition | DUT and reference: 128 ns; difference 0 | 128 ns difference | Passed |
| Frequency | DUT +43.4147317319 ppm; reference -67.9343524760 ppm; difference 111.349084208 ppm | 100 ppm | Failed |
| Phase | Peak difference 49.4552002174 ps; signed-bias difference 21.1383711393 ps | 50 ps each | Passed |
| Vctrl | Maximum absolute trajectory difference 50.4975774963 mV; 3756 points fail | Absolute + relative: 1 mV + 1%; engineering cap: 1 mV | Failed |
| Activity | Window [384,512) UI: UP 59 versus 48, DN 5 versus 16; count differences 11 and high-time differences 1.1 ns | 10 pulses and 1 ns per signal per window | Failed |
| Recovered data | Locked; 3968 compared postlock bits; 0 errors | At least 512 bits, 0 errors | Passed |

Every Vctrl point is tested against both limits. Activity is judged separately
for every window and signal; four checks fail in the cited window. All detailed
differences and limits are retained in `verification.json`. Execution success
does not convert this numerical failure to a pass.

## Diagnosis and next task

Independent exact RC integration driven by the DUT's own UP/DN events uses
`V(t+h) = V(t)*exp(-h/tau) + R*I*(-expm1(-h/tau))`, with the frozen R, C,
and current. It differs from saved Vctrl by up to 1.1582929211 mV. At 175 UI
the predicted voltage is 79.2694599923 mV versus observed 78.2636068357 mV.
This demonstrates analog evolution error even before comparing to the
independent reference's closed-loop trajectory.

A retained three-nanosecond probe uses the actual compiled OSDI model, a
100 ps DN pulse, and the adapter's forced-breakpoint/sync-step boundary
control. At standard native solver precision, final Vctrl differs from the
exact RC solution by -3.9407462763 uV (about 0.2001%). Diagnostic-only native
settings `reltol=1e-6 abstol=1e-12 vntol=1e-9` reduce that error to
3.8294757990e-13 V. A direct EXTERNAL current source at standard precision
agrees within 6.14e-13 V. These short probes isolate precision-sensitive
voltage-controlled current discontinuities; they do not establish that changed
solver settings would make the complete CDR pass. Probe scripts and logs stay
in the ignored ledger directory.

Next: design and test a native discontinuity/solver-precision contract for
the frozen execution profile, then rerun full-horizon correlation and repeated
physical acceptance. This checkpoint changes no solver controls, backend
integration semantics, frozen deck, reference, or acceptance budget. The raw
native `idtmod` defect remains separately characterized by ADR-020.

## Clean saved-run verifier validation

The final verifier code is clean revision
`2f2f03836337ac07bc02f21ef0ae03b65110cc1d`, exported using
`docker/prepare-context.sh` and built with unchanged `docker/Dockerfile.ci`,
`AMSFORGE_REVISION` set to that revision, and source dirty state `clean`.
Verifier image: `localhost/amsforge-cdr:correlation-2f2f038`; local image ID:
`sha256:664f877b592ae492c52ed0e93b0b5fadbcb792fe383dae6fc57d7315f263ea57`.
The physical execution revision remains `cd502de`; it is not replaced by the
verifier revision.

The retained `validate_saved_physical.py` executes the public commands twice
against the original immutable saved DUT, checks all six measured statuses,
renders text and Markdown, verifies one uninterrupted Markdown metric table,
compares every output byte, and checks DUT/reference hashes before and after.
Both verification calls return 1; all four report calls return 0. The wrapper
exits 0 because those expected failure-publication and rendering contracts
hold, not because physical correlation passed. No new analog simulation runs.

Raw validation is under the ledger's `final-verifier-2f2f038/`; the container
command and assertions are retained in `validate_saved_physical.py` and
`verify-2f2f038.log`. The run uses a read-only image, `/tmp` tmpfs, source-package
PYTHONPATH, and the ledger mounted at `/artifacts`. Repeated outputs have:

| Artifact | SHA-256, identical in both attempts |
| --- | --- |
| `verification.json` | `1e33c0ceb041c3b25c94145b8908c867d941186a0109f34a488429c4090d0d36` |
| Markdown report | `c9db541dd4c3e02ec14e6db937ad366d411bcc999c29fa327ab6314300d21d9b` |
| Text report | `c7d53d0d3d703de3b2f3b5372adb1a2b2841ec90747508f38e3a862ffb8d427d` |

Repeated verification of a saved run establishes deterministic processing,
not repeated physical correlation acceptance. The mandatory two-source-run
physical pass gate remains unmet.

## Host validation and review

The practical host regression command was:

```sh
PYTHONPATH=src:. python3 -m pytest -q --ignore=tests/backend/test_cdr_native_vco.py
```

It returned 1457 passed, 49 skipped in 1619.29 seconds. The excluded raw native
characterization remains a known independent failure. Optional native tools
and the reference generator's recorded interpreter cause host skips; these
are not physical acceptance. A fresh verification/documentation suite after
the physical-input corrections returned 132 passed in 72.76 seconds. The final
`PYTHONPATH=src:. python3 -m pytest -q tests/verification tests/docs` run,
including provenance types, malformed nested CLI input, and failed Markdown
table layout, returned 138 passed in 84.70 seconds. These confined input/report
corrections do not alter frontend, runtime, or native solver semantics.

Review was a separate self-review because no subagent reviewer is available.
It found and corrected missing bindings between embedded policy and its hash,
incomplete standalone native/source inventories, wrong provenance types,
malformed nested CLI inputs, and Markdown reasons breaking the metric table.
Synthetic golden-derived fixtures test deterministic measurement and public
commands; they are not presented as physical DUT evidence. Installed-wheel
smoke validation runs outside repository imports and starts no analog tool.

Floating activity-summary consistency allows at most 32 ULP around `math.fsum`
to accommodate Python 3.11/3.12 accumulation differences. This validates
serialization arithmetic only; correlation, solver, and event-time limits
remain unchanged. Hashes demonstrate consistency, not signed authenticity.
