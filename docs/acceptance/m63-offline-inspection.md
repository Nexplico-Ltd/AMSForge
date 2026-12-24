# M6.3 Offline Inspection Acceptance

Status: Implemented and qualified for the documented supported subset
Date: 2026-10-15
Qualified implementation revision: `c263464`
Interpreter: pinned CPython 3.12.3 with `requirements.lock`

## Scope and outcome

Single-run headless inspection of completed M6.2 event-only and mixed project
recordings is qualified. `amsforge probe inspect` provides text and JSON schema
1.0, exact timeline coordinates, initialization and unchanged writes, saved
assignment/bridge evidence, bounded indexing/rendering and atomic no-replace
file publication. See [PROBES.md](../PROBES.md) for commands and contracts.
Inspection changes no compiler, scheduler, bridge or native acquisition semantics.

## Executed qualification

| Gate | Result | Revision / evidence |
|---|---|---|
| Focused probe/project/package/docs regression | 283 passed, 1 deselected; 424.11 s | Pre-review implementation; `/tmp/m63-focused.xml` |
| Final generated project/mixed/docs checks | 18 passed; 2.74 s | Pre-review implementation; `/tmp/m63-integration-final.log` |
| Review fixes and affected inspection/project tests | 80 passed; 46.40 s | Corrected implementation; `/tmp/m63-review-fixed.xml` |
| Required pinned broad regression | 2185 passed, 67 skipped, 136 deselected; 1542.24 s | `c263464`; `/tmp/m63-final-broad.xml` |
| Docker/Podman development and CI profiles | 22 passed, no skips; 271.06 s | `c263464`; `/tmp/m63-final-profiles.xml` |
| Required M6.3 installed event/mixed checks in both launchers | 4 passed, no skips | Included in final broad XML; `test_container_probe_inspection` |

The broad gate includes the complete new inspection suite and the four required
M6.3 launcher cases, so a second standalone run of those same cases is unnecessary.
Earlier standalone container checks passed 4 tests in 95.03 s and profiles passed
22 tests in 231.27 s at `f00f951`; final evidence above uses the corrected revision.
Documentation-only completion commits follow the qualified code revision.

## Behavioral evidence

- A generated event project retains `[null, 0, 0, 1, 0]`, including initialization,
  unchanged writes and NBA execution. Four commits match saved assignments, with
  saved IR/target/origin checks and source statement locations.
- Deleting original source/project inputs leaves inspection available and output
  reproducible. Saved-run artifacts are unchanged by inspection.
- A deterministic analog test adapter generates sampled-real transfers and
  requested snapshots through real coordinator/recorder hooks. This tests offline
  interpretation, not physical accuracy of that adapter.
- Installed pinned ngspice recordings in both launchers exercise accepted analog
  samples, requested snapshots, event commits and sampled-real bridge transfers.
  Requested snapshots retain exact requested coordinates and native hexadecimal
  timestamps separately; matching assignments and transfers remain inspectable.
- The same captured event recording produces byte-identical JSON in Docker and
  Podman. Blocking native library loading and subprocess startup does not affect
  inspection. A wheel rebuilt from sdist works outside the checkout; all ten
  inspection Python modules ship without generated database/spool/waveform files.
- Storage tests process 10,000 and 100,000 same-coordinate observations/evidence
  with Python traced peak below 16 MiB and child-process RSS growth below 64 MiB.
  Render checks stream 20,000 ambiguous candidate references and 10,001 equal-time
  observations under the same Python ceiling.
- Input corruption beyond filters/limits, unselected contradictory assignments,
  changed optional inventory, symlink/non-regular inputs, publication races,
  storage/render failures and interruption are exercised without successful
  partial file publication. A real closed stdout pipe returns exit 1 without a
  shutdown exception; transport-level partial bytes remain possible.

## Independent review and fixes

One independent whole-branch review of `f00f951` identified five Important
categories and one limit-overflow finding initially labeled Minor. The limit
finding was treated as Important because a valid positive limit must not crash.
All six categories were fixed with reproductions observed failing before fixes:

1. Assignment time mode must match both observation and recording mode; equal
   numeric ticks and seconds cannot establish a match.
2. Human-facing text and diagnostics escape terminal and bidirectional controls.
3. Stdout delivery is flushed before success and broken-pipe shutdown does not
   replace exit 1 with Python's exit 120.
4. Malformed synchronization operations and nominal-time references produce
   located input diagnostics instead of unhandled exceptions.
5. Saved origin records are validated and must agree with saved IR when present.
6. Large positive display limits are bounded by actual matched rows before SQL.

Additional failing tests establish that mode/reference checks also apply when
supplemental files are unavailable. The final targeted suite and complete broad
suite pass. No second independent review was dispatched; no minor finding is
left deferred. The reviewer's deferred judgment on pending gate outcomes is
resolved by the final executed results above.

## Skip inventory and exclusions

The 136 deselections preserve ADR-028's CDR exclusion. Required M6.3 cases
are not skipped. Optional external/native characterization boundaries remain
explicit; no solver/numerical tolerance or golden data was changed.

| Recorded broad skip reason | Count |
|---|---|
| external CP-PLL sources are not configured | 23 |
| legacy crossing binary selected only for negative characterization | 2 |
| native XSPICE experiment requires explicit pinned image selection | 8 |
| native compiler/simulator unavailable | 24 |
| ngspice shared library is unavailable | 1 |
| pinned shared library unavailable | 1 |
| profile image smoke is run in the dedicated profiles stage | 6 |
| source-cross image selection is missing | 2 |

## Qualified profile image identities

These image identities describe the actual final profile runs; native inputs
remain locked by the existing toolchain contract.

| Launcher/profile | Image ID |
|---|---|
| docker/amsforge-ci | `sha256:8510a37df39db714bba6030aa34a68502bd31d865087012fbad1791c6ae6455c` |
| docker/amsforge-dev | `sha256:034e1e2f71240fbaa38b2e40d1e8ea43fbdbe4ef10e4d6f882a126b61f9b6e38` |
| podman/amsforge-ci | `755d3a1c91a3283140757d1bd47e266b034396e56fbb16a64cf594d2bccbfbc3` |
| podman/amsforge-dev | `cd92cf08263b60045424effaa837b0b1dd39e0243de60f844c5a042da86dfab3` |

## Reproduction

Place the pinned CPython 3.12.3 bin directory first in PATH, use the locked Python
dependencies, and set `AMSFORGE_FST_TOOL_DIR` to the pinned M6.2 helper bin path
with `AMSFORGE_REQUIRE_FST_TOOLS=1`. Start with a clean committed worktree.

```sh
AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 \
AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE=1 \
PYTHONPATH=src:. python -m pytest tests -q -r s \
  --ignore=tests/verification -k 'not cdr' -p no:cacheprovider \
  --junitxml=/tmp/m63-final-broad.xml
AMSFORGE_REQUIRE_CONTAINER=1 AMSFORGE_PROFILE_PHYSICAL=0 PYTHONPATH=src:. \
  python -m pytest tests/container/test_container_smoke.py \
  tests/integration/test_container_simulate.py -k 'not cdr' -q \
  -p no:cacheprovider --junitxml=/tmp/m63-final-profiles.xml
```

For a standalone M6.3 launcher-only run, select
`tests/integration/test_container_probe_inspection.py` with
`AMSFORGE_REQUIRE_CONTAINER=1`.

## Supported boundary and limitations

Optional missing evidence remains unavailable; incomplete linkage remains
unresolved. Ambiguous transfers retain indexed candidate references. Historical
supplemental traces may have no original recording hash binding: content is
checked without authentication. Native analog samples acquire no invented DES
phases. Requested and native coordinates can differ under the recorded endpoint
policy; their distinction is preserved. No interpolation, carried-forward query
state, legacy waveform reconstruction, two-run comparison, plot/HTML/GUI or public
Python inspection API is qualified. Temporary disk usage grows with consumed
evidence despite bounded memory. Existing M6.2 capture restrictions still apply.
