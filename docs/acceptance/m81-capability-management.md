# M8.1 Capability Management Qualification

Date: 2026-10-27.
Status: Complete for the documented pinned installation. Required installed
gates, reviewed fixes, evidence audit and practical regression passed. The Docker
validation-command limitation is resolved by the follow-up below. Release-wide
CI rebuilding and native source execution qualification are separate work.

## Scope

`amsforge backend inspect ngspice` manages evidence for a selected pinned
installation: shared-library/header/model identities, reproducible build records,
four downstream patch families, API symbols, ADC/DAC/DFF loading and observations,
same-child circuit lifecycle, fresh-child repetition and OSDI/XSPICE composition.
This does not qualify native source mappings. M5.1's direct-mapping no-go remains;
M8.2/M8.3 remain planned. Production execution and compiler semantics are unchanged.

## Frozen installed evidence

- Qualification source: `d0cb9867260dd0f957730690f3535dc4cdac579a`.
- Wheel SHA-256: `622f3b8675762b89067a5003e2a2dcc5d86843a874f2f420b40144d4a0d192d0`.
- Docker image: `sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f`.
- Podman image: `sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f`.
- Retained evidence: `artifacts/m81-reviewed-capabilities-20261027/` in the M8.1
  implementation worktree. Bulk evidence is local and is not published in Git.

Both launchers passed mandatory installed-wheel tests (2 passed, no skips):
package imports and packaged data were checked, full existing toolchain records
verified independently, inspection repeated with identical canonical reports per
installation, and deliberate copied-model/copied-sidecar corruption returned
exit 1 with failed evidence. Pristine installed files remained unchanged.

The final gates use the same immutable native image under both launchers.
Canonical report bytes match across launchers as well as within each launcher.
The acceptance-index SHA-256 is
`158ade3b7055f6c2e5b990b22452db588f41e105035ea1aa0111a3e3ea850be0`.
Earlier pre-review trials used different native builds and are retained separately;
they are not the final reviewed qualification. API/model/lifecycle probes remain
narrow capability evidence, not qualification of arbitrary source synchronization.

## Commands

Build a clean wheel from the exact qualified source using the repository's
packaging inputs, without build isolation or dependency installation. Set
`AMSFORGE_INSPECTION_WHEEL` to that wheel and select the explicit immutable images:

```sh
AMSFORGE_REQUIRE_INSPECTION=1 \
AMSFORGE_INSPECTION_DOCKER_IMAGE=sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f \
AMSFORGE_INSPECTION_PODMAN_IMAGE=sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f \
AMSFORGE_INSPECTION_WHEEL=/tmp/amsforge-m81-wheelhouse-reviewed/amsforge-0.4.0-py3-none-any.whl \
AMSFORGE_INSPECTION_ARTIFACTS=artifacts/m81-reviewed-capabilities-20261027 \
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. \
python3 -m pytest tests/integration/test_container_backend_inspection.py -q -p no:cacheprovider

PYTHONPATH=src:. python3 scripts/qualify-m81-inspection.py \
  --verify artifacts/m81-reviewed-capabilities-20261027
```

The strict acceptance index ties the source, wheel and images to all retained
artifact hashes and independently verifies the repeated reports, required probe
matrix, failed corruption cases and report-local artifact hashes. Altered evidence
is rejected. Missing required image selections cannot satisfy the gate by skips.

## Verification and limitations

- The reviewed inspection/backend suite passes 89 tests, including independent
  review reproductions for stalled passive reads, expired final inspection,
  overflowing child numbers, empty physical observations, time-zero-only
  lifecycle, consumed-input mismatch and saved UTF-8 log bounds.
- Installed Docker/Podman gates: 2 passed in 36.39 seconds, no prerequisite skips.
  The strengthened independent evidence audit passes and recomputes the actual
  wheel, packaged module, policy and fixture hashes; it also revalidates each
  raw probe's required observations and consumed inputs.
- Pinned Rust 1.75 builder
  `sha256:d315a3547ca440275c49915b2ef38a0d0d947a0e0cbec8b4f124d5d61f7782f1`:
  `cargo test --locked --manifest-path native/cosim-worker/Cargo.toml` passed
  72 tests with 15 explicitly ignored physical/qualification cases. The first
  host attempt lacked pinned headers; a subsequent offline builder attempt
  lacked cached packages. The terminal pinned run fetched locked dependencies
  without changing lockfiles. Logs are in `artifacts/m81-validation/cargo-pinned.log`.
- Podman existing independent synchronization: 21 passed, 3 legacy cases
  deselected, followed by successful RC co-simulation. Docker reports missing
  initial voltages in those archived adapter tests, including with the same
  native image; the failure also reproduces on the original unchanged checkout.
  Those initial failures are retained unchanged. The follow-up below establishes
  that the auxiliary command used a non-executable temporary mount; the corrected
  Docker validation passes all 21 probes and two deterministic RC runs.
  Runtime/shared adapter and Rust source trees are unchanged by M8.1.
- The initial broad command was interrupted after 4035 seconds: 1352 passed,
  127 skipped, 146 deselected and 12 failures. Failures were container rebuild
  timeouts or clean-checkout prerequisites while documentation was being edited.
  This is not a green full-suite result. Its terminal output is retained in
  `artifacts/m81-validation/initial-broad-interrupted.log`.
- Practical regression on the reviewed code excludes only fresh container-build
  gates and the existing ADR-028 CDR/verification exclusions. Final result: **3342 passed, 161 skipped, 146 deselected**, with no failures,
in 988.14 seconds. Skips are retained with explicit reasons in the full log: host
compiler/native-header prerequisites, optional FST/external models, or unselected
qualification/profile environments. None substitutes for M8.1 physical acceptance. The initial host-only practical attempt had 3022 passes,
472 skips and 9 failures: eight lacked the required matching Rust extension,
and one RSS sampler assertion passed in isolation. A private validation venv
contains the real version-matched Rust extension built with locked inputs; its
31 event-workload tests pass. This host extension is a validation dependency,
not a newly qualified or published runtime artifact. An unrestricted-process-view
run still missed the RSS observation for an 80 ms child; both isolated and full
regression passed in the normal restricted execution environment. No test or
measurement criterion was weakened. Pinned Rust qualification
remains the separate 1.75 run above.

```sh
AMSFORGE_PACKAGE_WHEELHOUSE=/tmp/amsforge-m81-release-dependencies \
AMSFORGE_PROFILE_PHYSICAL=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. \
/tmp/amsforge-m81-validation-venv/bin/python -m pytest tests -q --ignore=tests/verification \
  --ignore=tests/container/test_container_smoke.py \
  --ignore-glob='tests/integration/test_container_*.py' \
  -k 'not cdr' -p no:cacheprovider -rs
```

## Independent review and decisions

A fresh read-only whole-branch reviewer checked `6d1855b..488a41d`. Five important
findings were reproduced with failing tests and fixed in one implementation pass:
passive deadlines/nonregular metadata, binary64 overflow, required transient
observations, loaded-input identity matching and actual-wheel audit binding.
The saved-log byte-bound issue was elevated from minor to important because
post-decoding expansion violated the explicit 1 MiB resource contract; its
reproduction also failed before the fix and passes afterward. No minors remain
deferred. Revised tests, installed physical probes and evidence audit passed;
there was no second reviewer dispatch.

Execution rulings:

- Use installed host `python3` for unit tests because this worktree has no `.venv`;
  pinned installed gates cover environment-specific behavior. Wrong-call cost:
  host dependency differences, bounded by the separate installed checks.
- Supply the missing matching Rust extension through a private validation venv;
  do not change the default engine or install into the user environment.
  Wrong-call cost: host validation uses an unqualified local build, while the
  independently pinned worker regression remains the toolchain evidence.
- Use explicitly escalated exact-file staging for the managed worktree outside
  writable roots. Wrong-call cost: extra approval operations; unrelated files
  are not edited.
- Exclude fresh native-toolchain/container rebuilding from practical regression
  after measured timeouts; preserve the failed full-run record and qualify M8.1
  with explicitly selected installed images. Wrong-call cost: release/profile
  rebuild regressions remain unqualified; no full CI success is claimed.
- Historical ruling: keep the then-unexplained Docker validation failure out
  of adoption claims. The follow-up resolves this as a temporary-mount command
  error and passes the corrected gate. Production mapping semantics remain
  unchanged; the earlier failed evidence is preserved.
- Treat declared out-of-layout installations, Python-free standalone CLI use,
  arbitrary code-model isolation, publisher authenticity, bit-identical rebuilds,
  M8.2/M8.3 semantics and performance as unsupported claims, as the approved
  design states. Wrong-call cost: users needing them require separate work.
- The reviewer's independent physical rerun and final broader validation were
  deferred by the reviewer, not waived: the executor reran the revised mandatory
  physical gates and audit; Cargo and practical regression evidence are recorded
  above. Wrong-call cost: physical gate execution is executor-produced evidence.
- Retain the named implementation branch without merging or publishing, matching
  the approved plan. Wrong-call cost: integration remains a separate user action.

Metadata and observation sizes are bounded. The six installed `.cm` libraries
are inventoried; model-level behavior is exercised only for ADC/DAC/DFF. Generic
model parameter readback, arbitrary custom models, source-semantic native mapping
and performance qualification remain outside M8.1. Existing numerical budgets,
IR schemas, simulation manifests and Rust worker validation remain unchanged.


## Follow-up: Docker synchronization validation conditions

The [tmpfs investigation](docker-sync-tmpfs-investigation.md) resolves the earlier
Docker synchronization limitation as an auxiliary validation-command error.
The measured Docker `/tmp` mount was `noexec`; compiled OSDI objects could not be
loaded, and the missing initial-voltage exception was secondary. Explicit `exec`
on the temporary validation mount yields 21 passing physical probes and two
byte-identical RC runs. Conversely, explicit `noexec` reproduces the same failure
in Podman. The earlier diagnostic instrumentation also changed the generated
object directory to `/artifacts`, explaining its apparent change in behavior.
No runtime code, numeric criteria, original evidence, or M8.1 qualification
identity was changed. This follow-up does not establish full release/profile CI.


## Milestone closeout

M8.1 is complete; no implementation, review fix or required M8.1 qualification
remains pending. The completed implementation plan is
`docs/superpowers/plans/2026-10-27-m81-ngspice-capability-management.md`.

| M8.1 requirement | Completion evidence |
| --- | --- |
| Actual binary/API/model inventory | Versioned report binds the selected library, header, installed model files and required/optional API observations. |
| Reproducible build and downstream patches | Packaged build policy, installed lock/record and all four patch families are verified against actual files. |
| Loading, compatibility and lifecycle | Installed model probes, same-child reload, fresh-child repetition and OSDI/XSPICE composition pass in Docker and Podman. |
| Deterministic failure and evidence handling | Strict codecs, supervised deadlines, observation/input validation, atomic publication and corruption controls pass. |
| Review and regression | Review findings have reproducing tests and verified fixes; practical regression has 3342 passes, 161 skips and no failures. |
| Independent physical follow-up | Corrected Docker invocation passes 21 physical probes and two byte-identical RC runs; the opposite mount condition reproduces the loader failure in Podman. |

The existing acceptance index and source/wheel identities remain frozen. Local
branch integration, full release/profile rebuilding, M8.2 mapping feasibility and
M8.3 adoption are not unfinished M8.1 deliverables. No native source mapping or
simulator upgrade is adopted by closing this milestone.
