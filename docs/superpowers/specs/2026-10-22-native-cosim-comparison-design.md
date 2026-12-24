# Native Co-Simulation Comparison Infrastructure

Date: 2026-10-22

Status: Written specification approved by the owner on 2026-10-22.
Implementation-plan review and execution-method selection remain required.
This document authorizes no official timing by itself.

## Intent and authority

Complete the comparison infrastructure required by Task 15 of the
[approved migration plan](../plans/2026-10-21-native-rust-ngspice-worker.md).
The owner selected a fresh implementation of the comparison infrastructure,
rather than integration of the saved draft at `7ab3f70`.

Success means an executable, independently auditable comparison covering all
16 fixed workloads, Python/hybrid/native execution, original shipping-Python
before/after controls, and separate worker and CLI measurement boundaries.
A speedup is an experimental outcome, not an implementation requirement.

The [migration design](2026-10-21-native-rust-ngspice-worker-design.md), approved
plan, accepted decisions, PRD and scientific specifications remain authoritative.
This specification refines comparison orchestration; it does not change compiler
semantics, numerical policies, default backends or migration acceptance criteria.
The [latest handoff](../../handoffs/2026-10-22-native-cosim.md) identifies the
remaining physical prerequisites and quarantined historical observations.

## Scope and boundaries

Implement new comparison control, capture, freeze, scheduling, trial recording
and audit code. Use the draft only as a checklist of requirements and known
defects. Do not cherry-pick it as the implementation starting point.

Reuse production CLI and worker entry points, process supervision/resource
measurement, and existing scientific validators. Reuse does not extend to the
old comparison runner or its aggregate qualification logic. Preserve historical
`trial.py` behavior and existing RC record readers and quarantine handling.
New complete comparisons have a distinct, explicitly versioned format and
entry points. Never reinterpret old partial RC records as complete comparisons.

Excluded work: completing Task 14 physical qualification, running official
timing, changing defaults, retiring hybrid execution, changing goldens, adapting
external models, and changing solver settings or engineering tolerances.
Integration smoke runs are correctness evidence, not official timing samples.

## Components and data flow

The pipeline is capture -> freeze -> single trial -> sequential runner -> audit.
Each component has one responsibility and a strict versioned input contract.
Implementation module names and command spelling belong in the implementation
plan; these responsibilities and boundaries are fixed by this specification.

### Capture

Materialize original inputs, matching prepared/raw bundles, exact tracked Python
package snapshots including grammar/data files, and scientific fixture inventories.
Use existing deterministic preparation APIs without launching a simulation.
Validate external CP-PLL files against the existing inventory before accepting
them. Keep those models in ignored local artifacts under ADR-027.

Capture the shipping-Python before and after revisions as explicit commit IDs,
not moving branch names. They are required freeze inputs, rather than defaults
chosen by the harness. Record full package inventories and dependency identities.
Reject unavailable, modified, unsupported or incompatible snapshots explicitly.
Both shipping controls execute their original raw-worker/CLI routes, preserving
their own production behavior instead of routing through prepared helpers.

### Freeze

Publish a new immutable manifest with a distinct format version, without
overwriting an existing experiment. Bind code, harness and validator identities,
package/dependency inventories, raw and prepared bundle hashes, source/deck/
bridge/probe/policy bytes, executable/build flags, toolchain/library identities,
immutable image IDs, commands, environment, thread count, cache policy, resource
units, deadlines, validation budget and the entire ordered schedule.

Validate case metadata against decoded bundle values, including production
deadlines, horizon, physical time settings and numerical policies. The metadata
cannot override the actual job. Outer CLI supervision and post-run validation
have separately named, frozen budgets; neither extends production worker limits.

An official freeze requires identity-bound evidence that implementation, reviews,
tests, release builds and required physical gates have finished. Missing evidence
blocks official execution. Test fixtures and development smoke runs use an
explicit nonqualifying mode that audit cannot promote to official acceptance.

### Single trial

Execute exactly one scheduled invocation in a new private directory. Check
identities before launch and after execution. Use existing process supervision
for cancellation, deadlines, descendant cleanup and sampled CPU/RSS evidence.
Keep worker and CLI commands separate; never derive one boundary by subtraction.

Persist process outcome, logs, raw resource evidence, available RSS even on
unsuccessful attempts, output inventory, actual observed backend/build identity,
and independent verification evidence. Nonfinite or malformed metrics produce
a retained failure record, never a serialization failure that erases the attempt.
Structured records use strict JSON with finite numbers; preserve invalid metric
details as diagnostic text with the affected field identified.

Time production execution through process exit. Keep production validation,
durability and publication inside the CLI boundary. Perform benchmark-only
verification, result hashing and aggregate comparison outside measured execution.

Seal original output before independent verification. Pass validators private
copies of required artifacts, without hard links or writable aliases to originals.
Check the complete original inventory in a finally path, including validator
exceptions and validation timeouts. Retain verification failures and any detected
mutation; neither can yield a successful trial.

### Sequential runner

Execute only the frozen schedule, one launcher environment at a time. Use an
exclusive experiment journal and unique trial directories to prevent resume,
retry, overwrite or replacement of observations. Durably record each attempt
before starting the next. A crash leaves explicit missing or interrupted trials;
audit never treats them as successful or silently reruns them.

Ordinary execution failures remain recorded. Cancellation, unsafe descendant
cleanup or identity/protocol violations stop further launches. Preserve remaining
scheduled rows as unobserved, with the stop reason. Reject any observed off-schedule
trial, duplicate identity or altered command/input inventory.

Docker and Podman run sequentially, without concurrent tests, builds, profiles or
other comparison trials. Record protocol deviations and suppress qualification.
Do not claim that a local lock proves the absence of unrelated host activity.

### Independent audit

Read the frozen manifest, original retained results, journal and raw evidence.
Reconstruct the expected schedule and recheck identities and scientific results;
do not trust a trial's success flag or its stored oracle verdict alone. Audit
creates separate verification copies and does not mutate trial evidence.

Account for every scheduled attempt and distinguish missing, execution failure,
timeout, cancellation, cleanup failure, invalid metrics, identity mismatch and
scientific failure. A cell with any failed or missing required trial cannot
qualify using the median of its successful subset. Warmups are excluded from
ordinary distributions but remain required, validated, recorded attempts.

Compare canonical scientific artifacts and required recordings, including full
gzip bytes where required. Validate backend-specific provenance independently;
do not demand byte equality of legitimately different backend identity manifests.
Report medians, ranges, paired ratios, completion counts, CPU, concurrent
process-tree RSS and output counts/bytes with sampling limitations explicit.
Report shipping-Python before/after controls separately from prepared P/H/N,
using shipping-before as their reference. Do not invent an additional acceptance
threshold for these controls or use prepared P to conceal a shipping regression.

## Fixed workload and measurement policy

The 16 cases are seven approved RC rows, one analog-dominated RC control,
six source-cross cases, one full nominal CDR and one full nominal CP-PLL:

| Family | Fixed cases |
| --- | --- |
| RC | Horizon/delay/probes: `(4000000,10000,1)`, `(4000000,1000,1)`, `(4000000,100000,1)`, `(4000000,10000,0)`, `(4000000,10000,16)`, `(4000000,1000,16)`, `(8000000,10000,1)` |
| Analog-dominated RC | `(4000000,4000000,0)`; retain and report actual DES activity |
| Source cross | Existing cross-only, half-step and feedback fixtures, each plain and recorded |
| CDR | Existing nominal 4096 UI profile |
| CP-PLL | Existing nominal 40 us, 10 ps profile with exact external inputs |

Refinement and repeat correctness profiles remain physical prerequisites; they
are not additional nominal performance workloads. Use existing independent RC
analytic checks, saved source-cross replay and recording checks, CDR reference
families, and CP-PLL closed-loop checks with unchanged references and tolerances.

For each launcher and boundary, schedule one excluded warmup and five ordinary
observations per workload and arm. P/H/N ordinary orders are PHN, HNP, NPH, NHP,
PNH, rotated by scenario index. Shipping controls use one excluded warmup per
revision and five before/after pairs with alternating order, rotated by scenario
index. Within each launcher, visit worker then CLI boundaries and cases in the
table order; visit source-cross variants in cross-only, half-step, feedback order,
plain before recorded. For each case, run its complete P/H/N block followed by
its shipping-control block. Freeze this complete ordering before execution.
This yields 960 attempts per launcher, 1,920 across both launchers, including
warmups and shipping controls.

P/H/N workers consume the same immutable prepared inputs. Shipping workers use
equivalent captured raw jobs. All CLI arms start from the same original input
bytes. Worker time includes model compilation, execution, recording, runtime
checks, durable private output and terminal publication. CLI time includes
preparation, parent supervision, production validation and public publication.

Keep approved RC numerical limits `1e-6` absolute and `1e-4` relative, 32 scalar
candidates, 1 ns tick, maximum step 1 us and 90-second production budget.
Keep full CDR/CP-PLL policies and 1800-second production budgets, including the
CP-PLL 512 MiB cap and its existing owned-process resource scopes. Record any
outer supervisor envelope separately. Keep `OMP_NUM_THREADS=1`.

Native/Python median wall ratios must be <=1.05 per cell for both boundaries;
the two delay-1000 RC worker cells must be <=0.80. Dense CLI cells retain 1.05.
Concurrent tree RSS must be <=Python + max(5% of Python, 4 MiB), alongside existing
absolute engineering caps. CPU has no new threshold. Never pool diagnostic
profiling, instrumented trials, worker and CLI distributions, or launcher results.

## Verification and completion

Inspect existing product and historical comparison tests first. Add focused tests
for strict schemas, complete schedules and counts, distinct timing boundaries,
decoded-bundle disagreement, modified snapshots/tools/fixtures, output mutation,
nonfinite metrics, retained failure RSS, actual oracle exceptions, validation
timeouts, cancellation, descendant failure, journal interruption, missing and
duplicate observations, and quarantine/nonqualifying-mode rejection.

Use synthetic clocks/processes for orchestration contracts and corruption tests
for independent audit. Add real process and pinned-environment smoke coverage to
prove production routing and oracle integration; mocks alone cannot establish it.
Run focused tests followed by practical broader performance, supervision,
publication, documentation and release regressions. Record environment-dependent
failures and skips explicitly. Never weaken an existing required physical gate.

Infrastructure completion requires working capture/freeze/trial/runner/audit
interfaces, passing relevant tests, immutable failure evidence and consistent
documentation. It does not imply Task 14 completion or performance acceptance.
Keep architecture, full correctness and performance verdicts separate. Preserve
all invalid-protocol RC history; no observation from it enters a new experiment.

## Review handoff

The owner must review this written specification before implementation planning.
After approval, use writing-plans to produce the concrete module/API/schema
contracts, tasks, commands and execution-method handoff. Official timing remains
blocked until the required later physical gates and a new official freeze pass.
