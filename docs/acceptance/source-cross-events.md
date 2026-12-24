# Restricted Source Cross Acceptance

## Scope

The source checkpoint partitions direct analog-block
`@(cross(V(node)-constant, direction))` into continuous OSDI equations,
qualified native accepted-observation monitors, and deterministic AMSForge
runtime bodies. It does not qualify full analog event semantics or promote
the M5.1 direct ADC/DAC/DFF candidates.

The supported grammar, IR 1.12 ownership, configuration 1.1 endpoint proof,
strict-side zero handling, arrival ordering, and captured offline audit are
specified in [the language subset](../VERILOG_AMS_SUBSET.md),
[IR](../AMS_IR_SPEC.md), [configuration](../MIXED_SIGNAL_CONFIGURATION.md),
and [protocol](../COSIM_PROTOCOL.md). ADR-029 records the partition.

## Required physical gate

Set `AMSFORGE_SOURCE_CROSS_IMAGE` to an explicitly built clean image,
`AMSFORGE_REQUIRE_SOURCE_CROSS=1`, and `AMSFORGE_SOURCE_CROSS_ARTIFACTS` to
an external artifact directory. Run:

```sh
PYTHONPATH=src:. pytest -q tests/integration/test_container_source_cross.py
```

Docker and Podman each execute two independent containers against the installed
application. The host mounts only the acceptance harness and artifacts. Native
qualification is checked against the installed toolchain record. Required
physical probes cover directions, known smooth roots, zero touches/plateaus,
forced boundaries, shared A2D/source fanout, discontinuity continuation, and
paired half maximum step. Optional historical negative controls are excluded
from this required selection; positive physical probes must have zero skips.

Public CLI cases cover cross-only execution, its half-step pair, and explicit
10 mV D2A feedback. All reach 4 ns, dispatch four rising source bodies, preserve
assignment identity and typed final state across repeats, and pass offline
`verify --source-cross`. Independent roots and half-step differences must each
remain within 1 fs. The precision profile is reltol 1e-9, abstol 1e-15,
vntol 1e-12; native refinement bracket is 0.1 fs. Raw sources, configuration,
decks, probes, compiled outputs, accepted observations, notifications, traces,
capability bytes, logs, and artifact hashes are retained outside Git.

## Known numerical and execution limits

The budgets above describe these fixtures, not universal continuous-time
accuracy or pulse detection. A 1 V ideal D2A change at the first refined source
root under this tight profile reproducibly aborts ngspice with timestep
8.54492e-24 below delmin 1e-23. The required harness retains this as a failed
execution with no published success directory; it does not weaken precision or
root budgets. Larger ideal discontinuities are not qualified by this checkpoint.

Source execution requires a numeric literal native transient stop. The saved
runtime deck extends native finalization by max(maximum step, 256 ULP), retaining
the original stop as a hard bound. Source monitors and A2D jointly have 64 native
slots, with source endpoint fanout sharing a slot. Legacy single-source execution,
capacitor endpoints, positive time grouping, source-first ordering, and broader
source bodies remain explicit refusals.

Offline verification checks evidence consistency and deterministic event replay;
it does not re-solve analog physics, establish external reference correlation,
or authenticate a coherently replaced artifact bundle. Existing `report` remains
CDR-specific. ADR-028 CI selection and historical M5.1 no-go records retain their
existing status.

## Candidate identity and results

**Accepted physical checkpoint:** Docker and Podman each completed two repeats.
Each repeat passed 21 required positive physical tests with zero skips, completed
three public source CLI cases and offline verification, and refused unsupported
body input and the documented large ideal discontinuity without publication.
All four runs retained identical assignment identities and typed final states.

- Clean reviewed semantic source revision: `896682378ccc07a5c23b96f59008bcdf98065b62`.
- Application image ID: `sha256:7a61f0f783d91c33f6d368930387065b5cd0c90ad0b9b4ac57b96f9b01a76295`.
- Native library SHA-256: `d080edd8c29fca2f28a4ab6256b7948c9bd82c2490d48cef785f242e6b9bbdb4`.
- Original source capability SHA-256: `49a91de2e60c15095515ceab660228bd13f8203312f1f378d655e89c2e2c69e3`.
- Acceptance harness SHA-256: `695eb0878cec7563535c8c08637c9551fa892a510ebc86ebb7896ff43e8b949c`.
- Maximum CLI independent root error: 0.047941 fs.
- Maximum paired CLI half-step difference: 0.013095 fs.

Raw evidence is retained locally under
`artifacts/source-cross-events/reviewed/` (ignored by Git), with per-launcher
acceptance JSON and per-repeat raw hash inventories. All 1260 inventoried raw
files were verified after copying, and all 12 saved CLI results passed offline
audit from their moved locations. The documentation commit follows the clean
semantic revision above; the gate did not mount uncommitted application code.

The reviewed candidate fixes four independently identified issues: conservative
refusal of unproven algebraic D2A feedthrough, complete coordinator trace replay,
explicit electrical declaration proof in runtime IR, and captured source identity
for normalized logical paths and internal symlinks. Earlier experimental source
evidence requires regeneration for the mandatory IR proof array and source
artifact namespace. Safe models needing additional topology or state proofs may
be refused until separately qualified.
