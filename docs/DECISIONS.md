# Architecture Decision Log

## ADR-001 --- Project Name

**Decision:** Use `AMSForge`.

## ADR-002 --- Do Not Implement Full Verilog-AMS Initially

**Decision:** Implement a documented, validated subset.

**Reason:** Full language/runtime compatibility would expand the MVP
beyond a tractable OSS project.

## ADR-003 --- Deterministic Compiler Semantics

**Decision:** AI agents may orchestrate and assist, but compiler/runtime
semantics must be deterministic code.

## ADR-004 --- Introduce AMS-IR

**Decision:** Do not translate source directly into ngspice text as the
primary architecture.

**Reason:** An IR enables validation, diagnostics, multiple backends,
explicit domain boundaries, and testability.

## ADR-005 --- Separate Analog and Event Domains

**Decision:** Use an analog backend plus a lightweight event-driven
runtime connected through an explicit co-simulation protocol.

## ADR-006 --- ngspice/VAF as Initial Backend

**Decision:** Target the ngspice-compatible Verilog-A/VAF path first
while keeping the front end backend-neutral.

## ADR-007 --- Analog CDR as First System Benchmark

**Decision:** Use a behavioral Alexander/bang-bang CDR as the first
end-to-end acceptance benchmark.

## ADR-008 --- Fail Loudly

**Decision:** Unsupported or ambiguous constructs must generate
diagnostics rather than silent approximations.

## ADR-009 --- Pinned Container Runtime Profiles

**Status:** Superseded for new required profiles by ADR-026; retained for historical acceptance.

**Decision:** Use thin AMSForge-derived development/reference and CI images
from the immutable upstream identity
`docker.io/hpretl/iic-osic-tools:2025.01@sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`.
Record both the human-readable tag and resolved digest with acceptance
artifacts. Do not use a floating tag for acceptance or release evidence.

The development/reference image is named `amsforge-dev`. The separate
automated profile is named `amsforge-ci`, is launched headlessly, and must not
depend on X11, VNC, noVNC, an interactive shell, or manual input. The profiles
currently use the same pinned upstream image to preserve backend tool identity;
the CI profile may become smaller only after compatible tool and semantic
behavior are validated.

**Reason:** A pinned base and recorded tool manifest make development,
reference, and CI evidence reproducible while keeping image drift visible.
Separating the profiles prevents optional graphical development facilities
from becoming CI prerequisites.

**Boundary:** IIC-OSIC-TOOLS, ngspice, OpenVAF, Docker, and Podman are
execution dependencies, not front-end semantic authorities. Front-end
semantics and AMS-IR remain backend-neutral; simulator-specific behavior stays
in adapters or lowering passes. Missing compiler functionality must fail
explicitly rather than be supplied by the image or an AI-generated
approximation.

**Consequences:** `/workspace` is the explicit source/input mount,
`/artifacts` is the explicit output mount, and `amsforge env` records image,
tool, source-revision, profile, and configuration provenance. Optional GUI or
VNC access is development-only and is not MVP acceptance evidence. Dependency,
tool, and PDK licenses remain independently applicable; the upstream
repository license is not an umbrella license for bundled contents.

## ADR-010 --- M3.1 Co-Simulation Time and Runtime Boundary

**Status:** Accepted for M3.1

**Decision:** Represent co-simulation physical time with exact rational
seconds in `fractions.Fraction`; convert event delays using an explicit
positive tick period. Keep event-time equality tolerance independent from
analog solver and waveform tolerances and default it to zero. At a boundary,
commit A2D values, drain DES phases and deltas, apply final mapped D2A values,
then reevaluate analog state at the same time. Bound same-time iterations
separately from DES dispatch. Run the coordinator, DES session, and analog
adapter in one pinned Docker or Podman container.

Tolerance-grouped same-boundary active events retain M2 phase behavior:
zero-delay continuations, NBA commits, and their edge activations inherit the
parent's nominal ordering bucket; NBA edge activations run in the next delta.
Positive delays calculate from effective execution time. Reject an adapter
arrival at the current time if it reports no changed A2D value.

**Reason:** Exact ordering and explicit adapter boundaries make the runtime
deterministic without granting an analog backend authority over frontend
semantics. A single container avoids adding container networking or host
scheduling to the synchronization contract.

**Boundary:** M3.1 validated the API with a deterministic test analog
adapter. M3.2 adds the backend adapter and RC fixture but does not add
mixed-domain IR, source bridge syntax, or full CDR co-simulation.

**Consequences:** Existing integer-tick event-only execution remains
compatible. Physical-mode traces encode rational nominal and effective
times. See ADR-011 for the accepted ngspice adapter boundary.

## ADR-011 --- M3.2 ngspice Shared-Library Adapter

**Status:** Accepted for M3.2

**Decision:** Implement the existing backend-neutral analog adapter contract
with the ngspice shared-library API from the pinned
`docker.io/hpretl/iic-osic-tools:2025.01` image (ngspice-44.2). Keep ctypes
ABI handling, transient stop/resume, external-source callbacks, and
backend-double endpoint normalization inside `backends/ngspice`. Report the
resolved shared-library path, required ABI exports, and SHA-256 through
`amsforge env`. Use programmatic bridge configuration and event-only schema
1.7 IR for M3.2; do not imply source-level bridge compilation or mixed-domain
IR/CLI.

**Reason:** The adapter can exercise physical feedback without assigning
ngspice authority over front-end or DES semantics. The ABI/hash record and
repeated pinned-container runs make the solver dependency reviewable.

**Acceptance:** The closed-loop RC fixture passes twice under Docker and
twice under Podman, with byte-identical synchronization, event, assignment,
and state artifacts within each launcher. The resolved pinned-library SHA-256
is `0b4faf30b8627d345e91fb46062ad05e4283dfe0b7b2a112de80c38d58507ac0`.

**Boundary:** M3.2 supports sampled Schmitt crossings and ideal D2A updates
for the documented capacitor-state RC subset. It rejects UIC decks and
direct observed-voltage feedthrough. At M3.2, source/configuration compilation and mixed-domain IR/CLI remained
v0.3 work. Full CDR and waveform correlation belong to v0.4 under ADR-012.

## Open Decisions

The implementation team must resolve and record: - parser technology, -
exact Verilog-A/VAF integration mechanism and executable-validated tool
versions, - process boundary/API between analog solver and DES runtime, -
event scheduling phases, - waveform format, - IR serialization schema, -
installable package and dependency-lock strategy, - distribution packaging,
and - per-component redistribution obligations.

## ADR-012 --- M3 and M4 Acceptance Scope

**Status:** Accepted through the user-approved M3.3 design

**Decision:** M3 / v0.3 completes source/configuration-to-CLI execution of small
mixed circuits, earliest-boundary synchronization, deterministic repeated traces,
and bounded zero-time failure. Complete behavioral CDR, independent reference
data, waveform correlation, and final MVP acceptance remain M4 / v0.4.

**Reason:** Align checkpoint descriptions with PRD sections 5.3/5.4 and ROADMAP
without dropping the CDR or correlation requirements. Historical M3.2 acceptance
does not itself demonstrate source-driven mixed compilation.

## ADR-013 --- OSDI Loading at the Shared-Library Boundary

**Status:** Accepted implementation ruling for the approved M3.3 design

**Decision:** Keep the existing pinned ngspice-44.2 shared library. Load the
compiled OpenVAF model with its `osdi` API command before circuit/transient
initialization. Validate the user deck's `pre_osdi model.osdi` binding but do
not pass that deck prefix as an API command. Use a temporary path without
spaces or quotes to load models located in arbitrary staging paths.

**Evidence:** Direct loading through the pinned library and a supported model
produced transient rows. `pre_osdi` is a deck directive, not a shared-library
command. No alternate solver build or semantic approximation is required.

**Consequences:** Library ABI/hash provenance remains the accepted M3.2
identity; M3.3 adds model loading behind the backend boundary. Physical
source-to-CLI acceptance remains mandatory.

## ADR-014 --- Limited LPF Input and Derivative Contract

**Status:** Accepted through the user-approved CP-PLL LPF design

**Decision:** Recognize the reserved built-in standard-header profile and
K/p real literal suffixes. Admit restricted, constant-scaled voltage time
derivatives in unconditional pure-analog current contributions using schema
1.9. Preserve derivative semantics through the ngspice/OpenVAF backend rather
than approximating them. Keep old/mixed schemas and input-port contribution
rejection unchanged.

**Boundary:** Arbitrary include search, macros, conditional compilation, mixed
derivatives, ddx, and full PLL execution remain unsupported. The upstream LPF
is tested only with an explicit input-to-inout port adaptation; original
equations/signs remain intact. This checkpoint does not complete M4.

## ADR-015 --- Adapted Noise-Free CP-PLL Project Execution

**Status:** Accepted through the user-approved 2026-09-27 design and plan;
implementation and adapted closed-loop compatibility acceptance are complete.

**Decision:** Elaborate explicit scalar source projects deterministically and
represent extended execution in schema 1.10. Preserve source and instance
origins, typed single-owner event connectivity, and explicit observation/drive
boundaries. Extend the ADR-014 restricted derivative grammar to validated
mixed analog projections in this schema; schemas 1.0-1.9 keep their accepted
contracts. Existing source-only mixed schema 1.8 still rejects derivatives.

**Boundary:** The initial CP-PLL benchmark is visibly adapted and noise-free.
Its sampled event VCO is a specified different model, not a compiler
approximation of idtmod. Project parsing/IR construction alone is not closed-loop
physical acceptance; the separate gate is recorded in
`acceptance/cp-pll-adapted-closed-loop.md`. Original upstream source, noise,
and final M4 CDR/verify/report acceptance are not claimed by this decision.

## ADR-016 --- Dedicated Patched ngspice Shared Library for Streamed Runs

**Status:** Accepted after the adapted CP-PLL physical acceptance.

**Decision:** Use a dedicated ngspice 44.2 shared-library build for streamed
project execution. Pin upstream revision
`80d22fc802557f8068d83637be905e1536e1c2a4`, source archive SHA-256
`bb906feedef965b08937d779c510d0db6a8a1cbcc28b3ea3e53db70ab520921d`, and
downstream patch SHA-256
`903de3574860deb8f2b27a7466ac38931ffbd2cda08abec211022a1be5537b03`.
The patch implements circuit-scoped `.save none` reset and clears the stale
`sourceinfo` tail after shared `quit`. Verify the adjacent capability manifest
and binary digest before selecting bounded storage. Keep the historical base
ngspice executable and library available for their existing roles.

**Supersession:** This decision supersedes only the shared-library build
choice in ADR-011 and ADR-013. Their backend-neutral adapter API, stop/resume
contract, OSDI loading boundary, synchronization ordering, and frontend/backend
separation remain in force.

**Reason:** The frozen 40 us adapted CP-PLL loop requires bounded native
observations across repeated pauses while later ordinary API sessions retain
their normal histories. The dedicated build makes that lifecycle explicit and
verifiable without changing frontend language semantics or solver equations.

**Evidence:** Task 5 passed all six required physical runs, three each in
Docker and Podman. Nominal traces matched byte-for-byte across repeated runs
and launchers; convergence, lock, correlation, wall-time, and RSS gates passed.
See `acceptance/cp-pll-adapted-closed-loop.md`.

**Licensing and limits:** ngspice source retains the license and notices in
its upstream `COPYING`; the recorded patch is a downstream modification to
four upstream files and is not covered by AMSForge's Apache-2.0 license.
Redistribution must preserve the applicable upstream license and notices.
Save-mode switching within one loaded circuit, UIC, unverified native builds,
original upstream PLL execution, noise equivalence, and final M4 CDR/MVP
acceptance remain outside this decision.

## ADR-019: Complementary Edge Ownership for Frozen CDR State

Accepted on 2026-09-30. The frozen Alexander detector writes `have_boundary`
from both recovered-clock polarities. Project schema 1.11 permits exactly two
writers on opposite binary edges of the same canonical clock only when every
shared write is blocking and precedes any possible delay on its path. A third
writer, another clock, the same polarity, an NBA, or a delayed shared write
fails ownership validation. Clock self-writes remain unsupported.

This exception does not resolve multiple hierarchy output drivers. Source
elaboration and independently loaded IR repeat the same ownership proof. The
existing scheduler determines edge activation and delta ordering; the compiler
neither rewrites the detector nor changes the frozen source. Legacy IR schemas
retain their single-process writer requirement.

## ADR-020: Zero-Origin Integral Lowering for Frozen CDR Execution

**Status:** Accepted and implemented on 2026-09-30. Generated-model and
repeated 4096 UI source execution qualification passed; see
[the measured execution record](acceptance/cdr-source-execution.md).

**Decision:** Preserve schema 1.11 circular-integral semantics and source
origins. The ngspice backend generates one zero-origin native analog integral
per admitted operation, adds its constant initial phase, and applies algebraic
modulo: `u=c+idt(f,0.0)` and `k=u-m*floor(u/m)`. Record the explicit strategy
`zero-origin-integral-modulo-v1` and generated-state origins. Reject dynamically
conditional state evaluation. This replaces only the native-operation
selection of the accepted CDR execution design, following failure of the
pinned native initial-phase and wrap gate.

**Boundary:** No frontend language expansion, event VCO substitution, automatic
fallback, frozen-input change, or budget widening. Retain native failure
characterization separately. Finite-horizon numerical and pause/resume
qualification plus the complete 4096 UI physical source gate are required
before execution acceptance. See the
[accepted correction design](superpowers/specs/2026-09-30-cdr-integral-backend-correction-design.md)
and its implementation plan.

## ADR-021: Explicit and Observed ngspice Solver Precision

**Status:** Accepted on 2026-09-30; implementation and physical qualification
are tracked separately in the solver precision acceptance record.

**Decision:** Project mixed-domain execution may take an independent strict
solver profile owning RELTOL, ABSTOL, and VNTOL. The ngspice backend applies
these values in its generated deck and observes current options after actual
transient initialization at time zero. Capture original profile bytes, actual
runtime deck, native readback, and their hashes. Saved-run verification checks
captured evidence without executing a native tool. Reports retain legacy
schema 1.0 compatibility and distinguish unrecorded precision.

**Boundary:** Preserve frozen sources, bridges, testbench, reference and
comparison policy, ADR-020 lowering, maximum step, and synchronization. The
nominal candidate and halved-tolerance refinement require analytic RC gates,
two repeated nominal full runs, and one refined full run. No implicit model
selection, budget widening, automatic tuning, native patch, or final MVP claim.
See the [approved design](superpowers/specs/2026-09-30-cdr-solver-precision-design.md).

## ADR-022: State-Preserving External-Input Discontinuity Notification

**Status:** Accepted on 2026-10-01. Implementation and complete CDR physical
qualification are separate gates.

**Decision:** The pinned ngspice backend provides the downstream no-argument
`ngSpice_NotifyExternalDiscontinuity()` shared API. It accepts only a stopped,
positive-time, incomplete transient at an accepted point. A circuit-scoped
pending flag coalesces repeated notifications. On the next resume, before
history rotation, it selects first-order integration with
`min(delta, max(0.1*delta, 2*CKTdelmin))`; an already active native breakpoint
keeps its existing startup handling. Invalid proposed steps fail explicitly.
Notification and pending consumption preserve accepted time, solution vectors,
and charge/integral history. Running solves, OP-only circuits, time zero,
completion, and restart cannot accept a pending notification.

The adapter validates whole D2A batches before mutation and compares final
source values against the last integrated values. Only changed positive-time
excitation before a later advance triggers one notification. Restored values,
empty updates, unchanged values, and time-zero initialization do not trigger it.
Notification failure closes the adapter terminally with boundary/bridge context.

**Evidence boundary:** D2A execution requires a strict, separate
`external-discontinuity-v1` binary capability binding both patches, upstream
source, configure arguments, and the native digest. New manifests retain
`ngspice_discontinuity_capability`; offline verification validates any present
block against the recorded native digest. Legacy absence is explicitly
`not recorded`, never inferred as qualified correction. Recorded capability
does not imply numerical acceptance.

**Scope:** No frontend or generic adapter/IR expansion, state reset, model
substitution, tolerance tuning, reference change, or synchronization change.
See the [approved design](superpowers/specs/2026-10-01-cdr-external-discontinuity-design.md)
and [measured qualification record](acceptance/cdr-external-discontinuity.md).


## ADR-023: Native Pre-Accept Model-Output Crossing Bracketing

**Status:** Implemented and qualified for the fixed CDR profile by the complete
Docker/Podman nominal-repeat and refined gates recorded in
`acceptance/cdr-clock-crossing.md`.

**Decision:** Proven model-output A2D uses circuit-scoped paused registration
of voltage trips and native pre-accept bisection to a 0.1 fs bracket. Rejected
trials use ordinary transient rejection/event backup and do not update accepted
baselines or callbacks. Accepted trips restore the earlier next-step candidate
within maximum step; normal native truncation remains active. Preserve actual
native arrival time, Schmitt behavior, external-input startup, generic event
ordering and source locations. Reject invalid/already-tripped registrations, more
than 64 monitors, unavailable capability and nonrepresentable steps clearly.

**Evidence:** A dedicated sidecar binds all three patch hashes, pinned source,
configure arguments and actual binary. Completed manifests record strategy,
resolution and endpoint inventory; publication binds it to captured bridges.
Optional saved evidence is validated offline; legacy absence is not recorded.
The [design](superpowers/specs/2026-10-03-cdr-clock-crossing-design.md) and
[measured record](acceptance/cdr-clock-crossing.md) separate capability and
numerical acceptance. No source/IR expansion, backdating, frozen-input change,
tolerance widening or final MVP claim is part of this decision.

## ADR-024: Exact Constant-Frequency Integral Conditioning

**Status:** Implemented and qualified for the fixed CDR profile by the complete
Docker/Podman nominal-repeat and refined gates recorded in
`acceptance/cdr-clock-crossing.md`.

**Decision:** Preserve ADR-020's continuous mathematical integral and modulo
relation. For an additive frequency with exactly one provably time-invariant
operand, emit constant frequency times generated `$abstime` plus one zero-origin
native integral of the remaining frequency. This changes ADR-020's native
expression selection through an exact algebraic identity. It reduces native
integral magnitude during fine clock refinement without approximating the model.
Other integrands retain their existing native expression.

Prove invariance from source literals/model parameters and arithmetic entirely
composed of them; never infer an analog local variable constant. Preserve
initialization, pause state, source identity and backend-neutral schema 1.11.
Record `constant-frequency-split-integral-modulo-v2` and its constant operand IR
ID. Validate saved v2 evidence by deterministic captured-IR lowering and retain
legacy v1 compatibility. Generated `$abstime` is not a new frontend construct.

**Boundary:** Preserve sources, bridges, solver profiles, maximum step,
comparison tolerances and budgets. Native numerical qualification remains
required. Independent constant-frequency tests reproduce the separate frozen
reference phase-clamping defect; the user explicitly approved correcting tracked reference code/data on
2026-10-03, preserving the old bundle and independently regenerating before
new DUT qualification. See [the diagnostic record](acceptance/cdr-clock-crossing.md).


## ADR-025: Approved Independent Reference Phase Repair

**Status:** Accepted by explicit user approval on 2026-10-03 and verified by
independent regeneration plus the production CDR gates in
`acceptance/cdr-clock-crossing.md`.

**Decision:** Correct the independently reproduced loss of continuous VCO phase
at accepted reference crossing brackets. Preserve the integrated phase remainder;
snap only roundoff just below the target. A feedback-free constant-frequency
analytic test must bound repeated crossing error by the declared bracket
resolution and conserve integrated phase. Regenerate nominal and both refined
RK4 references independently before new DUT qualification. Preserve the old
bundle with exact original bytes in `benchmarks/cdr/reference/history/`.

This is a reference algorithm correction demonstrated without DUT measurements,
not a scenario or tolerance change. Sources, stimulus, bridge configuration,
solver profiles, grouping policy, comparison limits and engineering caps remain
unchanged. Preserve the initial pre-DUT reference selection as historical
provenance. New provenance records `generation_context=approved_reference_repair`,
`generated_before_dut_cdr=false`, and `generated_before_qualification=true`;
it does not claim this repair preceded the original DUT diagnosis. Legacy
original pre-DUT bundles remain loadable. Numerical metric gates stay mandatory.

## ADR-026 --- Minimal Locked Native Runtime for M4.1

**Status:** Accepted design on 2026-10-04; measured migration qualification pending.

**Decision:** Build required AMSForge development and CI profiles from a shared
headless native runtime on immutable Ubuntu 24.04. Construct fixed OpenVAF
23.5.0 and baseline/production ngspice directly from hash-verified source;
IIC-OSIC-TOOLS is no longer a build input of new required profiles. Preserve
the fixed source commits, reference OpenVAF build portability patch, existing
ngspice patches/configuration/capabilities, Python 3.12.3 and dependency lock.
Separate construction tools from runtime assets using multi-stage builds.

**Reason:** Inspected reference-derived images are approximately 14 GB. A
focused runtime reduces pull/storage requirements and narrows the component
inventory while keeping simulation capabilities explicit and reproducible.

**Consequences:** Initial support is Linux amd64, final image budget is 2 GiB
per profile, native construction uses at most two jobs, and actual fresh-runner
peak storage must be measured. Both Docker and Podman must pass complete
CP-PLL/CDR/profile qualification using unchanged numerical criteria. Native
records bind current manifests to installed files and locked build inputs.
Historical verification and acceptance identities remain valid and unchanged.
Failure of capacity or compatibility keeps migration qualification incomplete;
a small final image alone cannot establish acceptance.

**Boundary:** Frontend/IR/runtime semantics retain their deterministic existing
contracts. Runtime paths, provenance and build dependencies are the migration
scope. Component license obligations and outstanding publication-rights
findings remain independently applicable.


## ADR-027 --- Optional External CP-PLL Benchmark

**Status:** Accepted by the owner on 2026-10-11.

**Decision:** Exclude copied upstream and adapted CP-PLL Verilog-AMS models from
the current tracked source tree and distributions. Retain AMSForge-authored
benchmark infrastructure, independent reference data, and historical provenance.
Select trusted, user-prepared adapted source through `AMSFORGE_CP_PLL_SOURCE_DIR`;
verify every source against the frozen SHA-256 inventory. Missing optional input
skips only explicitly declared source-dependent tests. Invalid configured input
or missing explicitly required input fails. No automatic model acquisition or
adaptation is introduced, and no Git submodule is used.

At adoption, required M4.1 qualification covered packages, broad regression,
Docker CDR, Podman CDR, and profiles. ADR-028 supersedes that gate definition.
CP-PLL is an optional external compatibility benchmark outside required gates.
This supersedes only ADR-026's requirement to include CP-PLL in minimal-container
qualification. Independent capacitor/derivative and native capability checks
remain required; existing language/runtime semantics, numerical criteria, and
historical acceptance records retain their contracts.

**Reason:** Public source redistribution of copied CP-PLL models lacks complete
copyright/permission notice evidence. Optional external input supports users
who have a prepared workspace without bundling those models or imposing an
expensive third-party benchmark on release qualification.

**Boundary:** Deleting current files does not remove copies in Git history.
Publication review must still establish rights for intended public refs or
exclude affected history from the initial public scope. No history rewrite,
visibility change, or release publication is authorized by this decision.


## ADR-028 --- Exclude CDR Tests from the M4.1 CI Gate

**Status:** Accepted by the owner on 2026-10-12.

**Decision:** No CI workflow runs CDR tests. Add `pytest -k "not cdr"` to
every CI pytest stage, and exclude the CDR-specific `tests/verification`
package from broad regression. The M4.1 release-qualification workflow keeps
three stages: packages, broad regression, and Docker/Podman profiles. Set
`AMSFORGE_PROFILE_PHYSICAL=0`; physical CDR jobs and the `run_cdr` dispatch
input remain removed. Final validation requires the three stage reports for
the exact candidate revision. CDR tests remain available for local execution.

**Reason:** CDR test execution makes CI take too long for routine validation.

**Boundary:** This changes CI test selection only. It does not remove CDR
tests, alter CDR behavior or numerical criteria, or invalidate historical CDR
acceptance records. Tests can still be run locally when CDR validation is
needed.

## ADR-029 --- Restricted Source Cross Events

**Status:** Accepted by the owner on 2026-10-13.

**Decision:** Partition the restricted direct analog-block cross subset into
OpenVAF/OSDI continuous equations, backend-neutral source descriptors and owned
state, qualified native ngspice accepted-observation monitors, and immediate
deterministic AMSForge event bodies. Emit IR 1.12 and use explicit configuration
1.1 model-output endpoints. Keep frontend semantics independent of ngspice.

**Reason:** OpenVAF does not implement this source event subset. Native ngspice
can locate accepted analog arrivals while the AMSForge runtime preserves source
assignment and synchronization semantics. Native model/control translations
require separate deterministic lowering and qualification; arbitrary unsupported
constructs must continue to fail.

**Boundary:** Only constant-threshold, one-node voltage cross with explicit
constant direction and immediate scalar bodies is supported. No inferred
endpoints, full analog event semantics, capacitor endpoints, source-first ties,
positive time grouping, or legacy single-source execution. Baseline at zero
does not fire; private strict-side history handles zero touches and plateaus.
Native bracket is 0.1 fs; demonstrated independent root and half-step budgets are
1 fs under the recorded precision profile, without a universal accuracy or
pulse-detection guarantee. Source runs require a numeric literal native stop;
the adapter extends that stop by max(maximum step, 256 ULP) while retaining the
original hard simulation bound, to preserve resumable horizon completion.
The M5.1 ADC/DAC/DFF no-go decision and ADR-028 CI selection remain unchanged.


## ADR-030 --- Adopt the Optional Rust Event Core

**Status:** Accepted by the owner on 2026-10-17 through the instruction to finish M7.3.

**Decision:** Adopt the explicitly selected optional Rust event engine for eligible
event-only IR 1.2-1.7 and the recursively eligible legacy project IR 1.10 subset.
Python remains the default and reference implementation; mixed and analog runs
continue on Python. An unavailable extension or unsupported Rust input fails
explicitly with no fallback. Keep frontend semantics independent of this engine.

**Reason:** The final measured code revision `bdabc0141e7b8d2bf4c6b2111af853b8e029a99c`
passed the frozen criteria in fresh Docker and Podman images: both primary wall
ratios were below 0.80, all 14 scenarios stayed within the 1.05 wall budget and
control RSS plus max(5%, 4 MiB), and all four 112-trial matrices succeeded.
Installed smoke, differential semantics, regression, FST, profile and independent
RC/synchronization gates passed after the reviewed correctness fixes. The final
[acceptance record](acceptance/m73-rust-event-core.md) binds results to image
identities, archive hashes and exact commands.

**Consequences:** Distribute the PyO3 extension separately from the pure Python
base wheel, with pinned Rust/cargo 1.75.0 and locked build inputs. Private protocol
2 renders canonical trace bytes from Python-derived templates and transfers only
watched commits, with batch bounds and continuity checked by the adapter.
Preserve deterministic artifacts, exact event ordering, source spans and explicit
unsupported-subset rejection. Future code changes require fresh qualification
before extending these timing claims.

**Boundary:** No Rust mixed/analog acceleration or universal speedup is claimed.
Five ordinary samples per scenario are descriptive, and process-tree RSS is
sampled. IR 1.11/1.12 and the unsupported operations listed in the acceptance
record remain outside the Rust subset. M7.2 remains unaccepted. This decision
does not authorize a release publication or remote push.

### M7.4 original qualification outcome: no extension of ADR-030

**Status:** The original frozen experiment was a measured no-go, recorded
2026-10-18. Its later ADR-031 re-qualification passed on 2026-10-19; see the
[re-qualification record](acceptance/m74-rust-event-parity-adr031-20261019.md).
That result was initially a qualification record only. The subsequent owner
instruction adopts the qualified extension under ADR-032 below.

Protocol-3 event compatibility is implemented and correctness-qualified as an
isolated candidate. Both launchers complete all 576 official trials and pass
the added-workload wall/RSS gates. Existing baseline wall gates miss in four
Docker and three Podman scenarios, so the unchanged whole-candidate policy
rejected adoption in that experiment. Dense speed targets and all RSS gates
passed; those partial successes did not override the misses. The ADR-031
re-qualification subsequently passed every baseline, compatibility and
shared-code regression gate in Docker and Podman.

Python remains the default/reference. Mixed/analog execution, IR 1.12 and default
migration remain outside this Rust extension. M7.2 stays unaccepted, and M7.3's
historical record remains unchanged. ADR-032 records the later adoption of the
qualified extension. See the [original M7.4 record](acceptance/m74-rust-event-parity.md)
and [ADR-031 re-qualification](acceptance/m74-rust-event-parity-adr031-20261019.md).

## ADR-031 --- Treat Mixed Engine-Policy Arms as Noise Controls

**Status:** Accepted by the owner on 2026-10-18 through the instruction to accept
the proposed ADR. It applies to qualification protocols frozen after acceptance,
including the M7.4 re-qualification recorded on 2026-10-19. The original M7.4
no-go remains the result of its original protocol and evidence.

**Decision:** In engine-policy qualification matrices, mixed scenarios run the same
Python code in both arms. Report their wall ratio as an A/A noise control and do not
use it as a pass/fail criterion. Mixed scenarios still require byte-identical
canonical outputs across arms (after the established engine-identity validation),
passing independent RC/synchronization checks, explicit engine-selection evidence,
and the unchanged RSS budget. Detect collateral regressions in shared code with a
before/current comparison of two clean wheels, Python in both arms, over a frozen
set of event and mixed scenarios. It uses the unchanged budgets (wall C <= 1.05 B,
RSS C <= B + max(0.05 B, 4194304) bytes) on ordinary medians per launcher.

Event-only scenarios keep their gates: wall at most 1.05 of the Python control,
and the dense primary scenarios at most 0.80.

**Reason:** A mixed A/A wall ratio cannot distinguish an engine, so it cannot detect
a Rust regression. It only reports timing noise: Docker `mixed-probes-0` measured
1.16 on identical code, and the fsync diagnosis in
`artifacts/m74-fsync-os-20261018/REPORT.md` attributes such variation to journal
commit waits rather than to the engine. The pass/fail check therefore carries no
engine information, while the before/current comparison tests the thing it was
meant to protect: unintended slowdowns of shared code.

**Consequences:** The change removes a criterion, which weakens the gate on its
face. The before/current comparison replaces its purpose and uses the same
formulas. The qualification protocol, wheel identities, scenario set, and the
A/A control reporting must be frozen before any timing, and no result may be used
to choose among them. Ordinary samples remain separate from instrumented and
profiled ones. Benchmarks should run with the same durable storage in both arms; a
controlled-I/O environment is recommended but not required by this decision.

**Boundary:** No threshold, tolerance, durability rule, default engine or supported
subset changes. This decision does not claim a mixed or analog speedup and does not
reinterpret existing M7.4 results.

## ADR-032 --- Adopt the M7.4 Rust Event Compatibility Expansion

**Status:** Accepted by the owner on 2026-10-19 through the instruction to push
the completed work and adopt Rust, after reviewing the ADR-031 qualification Go.
Its Python-default selection policy is superseded by ADR-033 below; the adopted
subset and historical qualification remain unchanged.

**Decision:** Adopt the qualified M7.4 expansion of the optional Rust event engine.
It extends ADR-030 to the eligible event-only project IR 1.10/1.11 subset under
private protocol 3: checked division/ceil and bitwise/shifts, computed delays,
captured transport updates, multi-term/change sensitivities, and ADR-019
complementary-edge ownership. Selection remains explicit with
`--event-engine rust`; Python remains the default/reference implementation.
Integrate the qualification fix, evidence record and adoption documentation into
`main` and push to the existing origin remote, as authorized by the owner.

**Reason:** Clean measured revision
`d4022576ed3ddf1b553ae4f3b61b24a6f23ed28d` has the same product tree as the
accepted candidate base `93ab6784af6bb48a17255f0d1f84a702c30ccd2b`.
Docker and Podman each passed all 14 baseline, four event-compatibility and six
two-wheel Python regression scenarios under the frozen ADR-031 policy. Dense
event wall ratios were below 0.80; all event wall-regression, RSS and trace
identity gates passed. Each independent evidence audit passed all six checks.
Installed focused suites passed 809 tests per launcher, with independent physical
RC/recording and synchronization evidence retained in the
[acceptance record](acceptance/m74-rust-event-parity-adr031-20261019.md).

**Consequences:** Distribute the optional extension separately from the pure
Python package with matching live protocol 3 and pinned build inputs. Preserve
source locations, deterministic canonical outputs, explicit subset validation,
and failure without fallback for unavailable or unsupported Rust execution.
Saved protocol 2/3 inspection remains independent of the live extension.
The original no-go and M7.3 evidence remain valid historical records; no old
sample is reinterpreted or replaced.

**Boundary:** This decision does not change the default engine, frontend or IR
semantics, numerical tolerances, durability, mixed/analog execution, or the
rejection of IR 1.12. It does not claim universal speedup or mixed/analog Rust
acceleration. M7.2 remains unaccepted. Deferred tooling and shared-runtime
limitations remain as documented in the acceptance records. Release publication
is separate from this adoption and source push.

## ADR-033 --- Default Event-Only Simulation to Rust

**Status:** Accepted by the owner on 2026-10-19 after requesting the Rust default
and approving the proposed domain-specific selection and explicit-error policy.

**Decision:** An omitted `--event-engine` selects Rust for single-source and
project event-only simulation. The public `run_event_simulation` and
`run_project_simulation` APIs use `event_engine=None` for the same domain default.
Mixed and analog execution remain on Python/ngspice. Explicit `python` selects
the Python reference; explicit `rust` continues to reject mixed/analog inputs.

Selection is based on the validated execution domain, never extension availability
or a trial execution. Missing/incompatible Rust and unsupported Rust input fail
clearly, with no automatic Python fallback. The Rust distribution remains a
separate installation; base-package users may select Python explicitly. Analysis,
compilation, saved-run inspection and low-level Python reference APIs do not
implicitly load or switch to Rust.

**Reason:** The owner chose the adopted M7.4 event runtime as the default following
ADR-032 and its complete ADR-031 qualification. Rust/ngspice mixed execution needs
separately designed external-commit, physical-time and synchronization support;
the current Rust event-only qualification does not establish that capability.

**Consequences:** Event-only commands that previously omitted the engine now need
the matching Rust extension, or `--event-engine python`. Installation guidance
and the pure-package smoke explicitly show Python selection. Reference tests
explicitly select Python; dedicated default-selection tests exercise both CLI
and public APIs, including actual Rust evidence, missing-runtime errors, cleanup
and Python overrides. Repository benchmarks retain explicit engine policies and
their historical default Python policy.

**Boundary:** This changes engine selection, not frontend/IR semantics, the native
protocol, Rust execution semantics, analog solver, numeric tolerances, durability
or mixed-domain synchronization. It introduces no new timing claim for this
revision; earlier matrices remain bound to their frozen source and inputs.
Python remains the semantic reference. Mixed/analog Rust acceleration, broader
Rust language support, M7.2 acceptance and release publication remain separate.

## ADR-034 --- Adopt Explicit Rust Mixed Execution

**Date:** 2026-10-20

**Decision:** Adopt explicitly selected Rust event execution with ngspice for
existing supported project mixed simulations, including A2D/D2A, held-real samples,
source `cross` bodies and repeated same-time work. This implements the owner-approved
[design](superpowers/specs/2026-10-19-rust-mixed-cosimulation-design.md) and
[plan](superpowers/plans/2026-10-19-rust-mixed-cosimulation.md). The
[qualification record](acceptance/rust-mixed-cosimulation-20261019.md) binds the
physical evidence to frozen source, optional packages and Docker/Podman images.

**Architecture:** Rust owns exact rational scheduling and shared event interpreter
state, external commits and cross activations. The existing Python coordinator
and ngspice adapter retain synchronization and analog integration. Matching live
base/native packages use protocol 4; saved protocol 2/3 evidence remains readable.
Job schema 1.3 captures engine policy and publication checks runtime identity.
Python replay independently verifies saved source-cross and recording evidence.

**Defaults and boundary:** ADR-033 event-only Rust defaults remain. Mixed and
analog defaults remain Python/ngspice. Explicit Python never loads Rust; explicit
Rust never falls back. Pure analog and legacy single-source mixed Rust execution
remain unsupported. No new frontend syntax, IR schema, solver tolerance, universal
crossing guarantee, speedup claim, M7.2 acceptance or release publication is implied.
The original ADR-033 explicit-mixed rejection is superseded only for this qualified
project scope; historical acceptance records retain their original meaning.


## ADR-035 --- Native Rust/ngspice Execution Worker

**Status:** Architecture and implementation plan accepted by the owner on
2026-10-21 through approval of the native/in-session migration. Implementation
and qualification are staged; acceptance of the architecture is not a speed or
production-adoption result.

**Qualification checkpoint (2026-10-22): NO-GO for default migration.**
The installed Python-free worker has passed short prepared mixed execution
with 0 and 16 probes in both Docker and Podman, with sampled runtime evidence
of the native worker, ngspice, and OpenVAF. Full 4096 UI CDR profiles passed
on both launchers, including nominal repeatability and the refined-solver
comparison with 4,230 existing checks per launcher. The hash-pinned external
CP-PLL source directory is unavailable, the complete source-cross matrix is
not run, and the partial frozen RC comparison has 252 scheduled observations
and zero measured. No native/Python performance claim is accepted. Keep Python
as the mixed default and retain explicit hybrid execution. The evidence,
blocked gates, separate correctness/performance verdicts, and subsequent
adoption conditions are documented in
[provisional native worker acceptance](acceptance/native-rust-ngspice-worker.md).

**Decision:** Replace Python helpers throughout the explicitly selected native
Rust/ngspice project mixed worker. Keep deterministic frontend/elaboration/lowering,
CLI, supervision/publication and independent offline verification shared in
Python. A versioned prepared input bundle carries captured semantic inputs to
both reference and native workers. The native executable links the event core
without PyO3 and owns direct ngspice callbacks, exact-time coordination, recording,
runtime validation and complete private results. It must not embed/load/call or
spawn Python. The existing hybrid path remains available during migration.

**Preserved contracts:** A2D/D2A, held-real, source cross, active/NBA/delta order,
same-time limits, accepted-only native observations, solver/crossing/discontinuity
capabilities, source spans, deterministic artifacts, passive probe identity,
durable recording and independent publication checks remain unchanged. Unsupported
inputs fail clearly. Native lowering eligibility must not narrow the Python
reference subset. No golden data, tolerance or deadline is relaxed.

**Comparison:** Qualify correctness before the frozen Python/hybrid/native
comparison. Report worker and complete CLI wall/CPU/RSS separately under equivalent
inputs, recording, numerical policy, native libraries and validation. Use the
approved plan's warmup/repetition policy, retain failed/cancelled/timed-out trials
and do not alter thresholds after results. Performance and architecture completion
are separate decisions.

**Boundary:** Event-only default remains Rust and mixed default remains Python.
No automatic fallback or default migration follows from this ADR. Initial native
qualification remains Linux x86_64 with the pinned toolchain; full supported
worker coverage and fresh Docker/Podman evidence are required before a completed
migration claim. The [prepared input contract](PREPARED_MIXED_PROTOCOL.md),
[approved design](superpowers/specs/2026-10-21-native-rust-ngspice-worker-design.md)
and [implementation plan](superpowers/plans/2026-10-21-native-rust-ngspice-worker.md)
define the staged delivery.

## ADR-036 --- Adopt Native Rust Defaults and Archive Reference Backends

**Date:** 2026-10-26

**Status:** Accepted by the owner after the completed development comparison.

**Decision:** Supported project-mixed CLI/public API calls select `rust-native`
when the backend is omitted, including explicit `--event-engine rust`. Rust
remains the event-only default. End feature development of Python and hybrid
execution backends; retain explicit reference selectors and independent Python
verification. Preserve the pre-migration source with the archive tag documented
in [reference backend archive](REFERENCE_BACKEND_ARCHIVE.md).

**Evidence:** Installed native source-cross/CDR/CP-PLL evidence and the frozen
Docker/Podman development comparison support adoption. The combined audit accepts
all 1,920 trials with zero issues. Native worker median ratios are approximately
0.421/0.423 and CLI ratios 0.733/0.740 for Docker/Podman. The original single
Docker CLI threshold miss remains recorded, with no causal attribution to load.
The owner explicitly accepts development-mode comparison for this unreleased
repository; the official performance gate is not an adoption requirement here.

**Consequences:** Default mixed execution requires the standalone executable and
uses the existing prepared bundle, identity, deadline, cleanup and publication
contracts. Missing or unsupported native execution fails without fallback.
The Python frontend/CLI and saved-evidence readers stay active. Explicit Python
and hybrid execution remain frozen reference compatibility interfaces.

**Supersedes:** Mixed default/adoption restrictions in ADR-033/034/035. Historical
qualification reports retain their original scope and verdicts. No new language
constructs, solver tolerances, pure analog/native route, or release publication
are introduced by this decision.

## ADR-037 --- Nix as the Primary Development Environment

**Date:** 2026-12-19

**Status:** Accepted by the owner.

**Decision:** Use the Nix environment (`../nix-env` store, with a flake and lock
committed in this repository) as the primary development, test and
qualification environment until all roadmap milestones are complete. Build the
pinned, patched ngspice 44.2 as a nix derivation from the existing
`docker/ngspice/source.json` and patches; do not substitute ngspice-45 or any
unpatched build. Resolve tool locations through `AMSFORGE_TOOLS`, defaulting to
`/opt/amsforge/tools`.

**Consequences:** Docker and Podman are not used during this period. Docker and
Podman gates required by earlier ADRs are suspended, not satisfied: results
obtained under nix are labelled `environment: nix` and do not count as
Docker/Podman results. The Dockerfiles and container documentation remain
unchanged. A full container requalification is required before any release.
Solver tolerances, golden data and language semantics are unchanged. OpenVAF-
dependent checks that cannot yet run under nix are reported as skipped.

**Supersedes:** Nothing. It temporarily defers the Docker/Podman acceptance
requirements in ADR-012, ADR-026 and later ADRs that cite them.

**Design:** [nix primary environment](superpowers/specs/2026-12-19-nix-primary-environment-design.md).

## ADR-038 --- Downstream OpenVAF Patch for `idt`/`idtmod` Initial Condition and Modulus Wrap

**Date:** 2026-12-19

**Status:** Accepted by the owner.

**Decision:** Add a third downstream OpenVAF 23.5.0 patch,
`docker/toolchain/openvaf-idt-initial-condition.patch`, pinned by
`openvaf.idt_patch_sha256` in `docker/toolchain.lock.json`, applied by the
container build and by `nix/openvaf.nix`, and bound into the native toolchain
record. It changes `lower_integral` in `openvaf/hir_lower/src/expr.rs` so that:
(1) while integration is disabled the reactive residual equals the unknown, so
the first transient step integrates from `ic`; (2) the implicit unknown of
`idtmod` is an unbounded integral and the modulus is applied only to the value
returned to the model, as `val - m*floor((val - offset)/m)`; (3) the offset form
reads the offset argument instead of the modulus argument.

**Consequences:** Raw native `idt`/`idtmod` now honours its initial condition and
wraps without the +/-1e12 divergence (investigation:
`docs/investigations/2026-12-19-openvaf-idt-initial-condition.md`). The unknown
grows without bound over long runs, the same finite-horizon caveat as ADR-020.
The ADR-020 backend lowering is unchanged and still the production path;
retiring it needs separate CDR acceptance evidence under this patch. Results
from toolchains without the patch are not equivalent. Container images must be
rebuilt before their record carries the patch; that rebuild is deferred under
ADR-037 and required before release. Solver tolerances, golden data and
`tests/backend/test_cdr_native_vco.py` are unchanged.

**Supersedes:** Nothing. It narrows the limitation recorded under ADR-020 and
`docs/acceptance/cdr-source-execution.md`.

## ADR-039 --- Retain ADR-020 Integral Lowering and Phase Conditioning

**Date:** 2026-12-19

**Status:** Accepted by the owner.

**Decision:** Keep the ADR-020 backend lowering (`u=c+idt(f,0.0)` with algebraic
modulo) and the constant-frequency split conditioning
(`constant-frequency-split-integral-modulo-v2`) as the production path for
circular integrals. Do not emit native `idtmod` for the frozen CDR source.

**Evidence:** With the ADR-038 OpenVAF patch, native `idtmod` runs the frozen
4096 UI gate to completion but fails the `control` family (748 of 4097 Vctrl
checks, maximum error 24.6 mV against a 1 mV limit) after a coincident-edge
decision flip at 2646 ns. The error is a systematic clock-phase offset of about
-0.8 fs x (t/us)^2, independent of solver tolerance, and the same lowering
without the constant split reproduces it. See
[the investigation](investigations/2026-12-19-native-idtmod-vctrl-divergence.md).

**Consequences:** Native `idt`/`idtmod` remains correct for models outside this
gate (ADR-038). Frozen references, tolerances, the strategy names and the
verification contract are unchanged. Revisiting this needs a design that passes
the full CDR gate unchanged, for example conditioning inside OpenVAF. The cause
of the phase error is not established.

**Supersedes:** Nothing. It confirms ADR-020 after ADR-038.

## ADR-040 --- M8.2 Boundary Measurement Gate Outcome

**Date:** 2026-12-19

**Status:** Recorded; adoption of any native mapping is not decided.

**Decision:** Retain the pre-declared M8.2 step 0 gate result as measured: halt/resume plus
callback time is 31.7% of simulation-loop time on the RC feedback workload (threshold 30%),
so a separate M8.2 design for a custom XSPICE code model or built-in composition is
authorized. Production execution stays on the Rust/ngspice worker (ADR-036), and the M5.1
no-go for direct built-in candidates is unchanged.

**Evidence:** [boundary measurement record](acceptance/m82-boundary-measurement.md). The gate
workload spends 3.8% of end-to-end time at the boundary, 92% of it in callbacks; the densest
scenario falls below the threshold (21.7%).

**Consequences:** The follow-up design must first separate callback overhead from the
worker's own observation work, address the M5.1 semantic blockers, and state a target that
is credible given the 3.8% end-to-end ceiling; it may conclude no-go. Diagnostic
instrumentation stays off unless `AMSFORGE_BOUNDARY_TIMING_FILE` is set.

**Supersedes:** Nothing.


## ADR-041 --- No-Go for a Native D2A Source Code Model (M8.2 Scope A)

**Date:** 2026-12-19

**Status:** Accepted by the owner.

**Decision:** Do not design or build a custom XSPICE code model for the D2A source
(M8.2 scope A). The M8.2 code-model track is closed as a measured no-go for speed.
ADR-036 remains the production baseline and the M5.1 no-go for direct built-in
candidates is unchanged. Scopes B (A2D bridge model) and C (event execution in ngspice)
are not selected and stay deferred.

**Evidence:** The [callback-kind addendum](acceptance/m82-boundary-measurement.md) shows that
the D2A external-source callback a native source model would replace is 3.0 ms of a 310 ms
loop (1% of loop time, about 0.1% end-to-end) on the gate workload. Callback time is 91%
`send_data`, the worker's own per-accepted-step processing at 15.7 us per call. The ADR-040
gate result was 31.7% in one run and 29.4% callback-only share in the next, so it is
sensitive to run-to-run variation.

**Consequences:** ADR-040's authorization of a code-model design is not exercised. The
remaining speed candidates are the internal cost of `send_data` and the time outside the
simulation loop; each needs its own measurement before any design. The boundary
instrumentation stays in the worker, off unless `AMSFORGE_BOUNDARY_TIMING_FILE` is set.

**Supersedes:** Nothing. It closes the follow-up that ADR-040 authorized.

## ADR-042 --- Shipped LALR Parser Tables, Verified by Canonical Form

**Date:** 2026-12-19

**Status:** Accepted by the owner.

**Decision:** Ship prebuilt Lark LALR tables for the two grammar start rules
(`compilation_unit`, `start`) as package data, and load them in `frontend/parser._parser`
instead of building them in every process. The tables are used only when the metadata format,
the installed Lark version, the grammar text hash and the blob hash all match; any mismatch or
load failure falls back to the previous build, so a stale, damaged or foreign file can cost
time but can never change parse behavior. Nothing is written at runtime.

**Why bytes are not compared:** `Lark.save()` output is not byte-reproducible. Lark numbers
tokens, LALR states and grammar-rule references in set-iteration order, which differs between
processes even with a fixed `PYTHONHASHSEED`. The automaton itself is deterministic, so
equivalence is checked on a canonical form (tokens by name, states breadth-first from the start
state with edges sorted by token name, reduce actions keyed by resolved rule content, plus the
resolved lexer configuration, rules and options). `tests/frontend/test_parser_tables.py` requires
the canonical hash of a fresh build, of the committed blob and of the recorded metadata to agree,
so editing `grammar.lark` without regenerating fails the suite.

**Consequences:**
- After any change to `grammar.lark` or a Lark upgrade, run `python -m scripts.parser_tables`
  (`--check` reports staleness without writing) and commit the regenerated files.
- Regenerated blobs differ in bytes even when the tables are equivalent; review relies on the
  canonical-hash test, not on the binary diff.
- The tables are a pickle shipped inside the package and are trusted exactly as the source is.
- `scripts/release` and the installed-package smoke require the files and reject an unusable
  set when the installed Lark version matches the recorded one.
- Lark's own `cache=` file and generated standalone parsers were rejected: hidden per-user
  state and code-execution exposure in a writable directory, and no verification gain.

**Evidence:** See the [parser tables addendum](acceptance/m82-boundary-measurement.md).

**Supersedes:** Nothing formally. It reverses the earlier decision, recorded in the
`prepare_mixed` addendum of the acceptance record, not to persist the parser.

## ADR-043 --- Deterministic Spec Check for Pure-Analog Transient Runs

**Date:** 2026-12-20

**Status:** Accepted by the owner (design approved 2026-12-20).

**Decision:** Add `amsforge check`, which evaluates a human-written, schema-1.0 spec check file
(rise and fall time, gain, final value, extremes, value-band waveform comparison) against the
saved output of a pure-analog `amsforge simulate` run and returns a canonical, hash-bound
verdict. Measurement semantics live in tested code; no CLI option can change a limit; the spec
file hash is recorded and can be pinned. Insufficient data is an error, never a pass.

**Evidence:** [design](superpowers/specs/2026-12-20-spec-check-design.md) and
[usage and definitions](SPEC_CHECK.md). Rejected alternatives: agent-computed scalars on top of
a stabilized waveform comparison, and user-defined measurement scripts.

**Consequences:** Mixed-signal runs and M6.2 recordings, AC analysis and a time-shift tolerance
are out of scope and remain unsupported. The manifest does not hash `trace.dat`, so the trace is
not bound to the run. The loop contract and schema policy, the agent skill and the compatibility
policy are separate v1.0 parts.

**Supersedes:** Nothing.

## ADR-044 --- Loop Contract Envelope for the Pure-Analog Verification Loop

**Date:** 2026-12-20

**Status:** Accepted by the owner (design approved 2026-12-20).

**Decision:** Add an opt-in `--format envelope` to `analyze`, `compile`, `simulate` and `check`.
Each prints one canonical JSON envelope with a shared status vocabulary (`ok`, `failed`,
`error`), structured diagnostics, artifacts with hashes and bounded tool-log excerpts, and
embeds the stage's unchanged native result. Default text output, exit codes and existing
schemas stay as they are. A failed `simulate` still publishes nothing; its log excerpts travel in
the envelope. Diagnostic codes are registered in `LOOP_CONTRACT.md` and never reused.

**Evidence:** [design](superpowers/specs/2026-12-20-loop-contract-design.md) and
[LOOP_CONTRACT.md](LOOP_CONTRACT.md). Rejected: per-stage native schemas with a mapping
document only, and one new schema replacing all stage outputs (a major change to the published
analysis schema).

**Consequences:** The loop is agent-driven; no orchestrating command exists. Mixed-signal flows
are outside the contract. `SimulationError` gained tool streams and a model-fault flag. Exit-code
inconsistencies of the text commands are documented, not fixed. The agent skill and the wider
compatibility policy remain separate v1.0 parts.

**Supersedes:** Nothing.

## ADR-045 --- Harness Agent Skill, Lock Enforcement and Packaged Skills

**Date:** 2026-12-20

**Status:** Accepted by the owner (design approved 2026-12-20).

**Decision:** Ship the agent skills inside the package (`amsforge.agent_skills`) and install them only
with an explicit `amsforge skill install --dest DIR`. Add the `amsforge-harness` skill whose
stdlib-only helper drives the loop-contract stages, records SHA-256 locks of the human-owned spec,
reference data and deck, enforces stage order and an attempt limit, and returns a deterministic
`next` action. The helper calls only the amsforge CLI and never becomes a source of measurement or
compiler semantics.

**Evidence:** [design](superpowers/specs/2026-12-20-agent-skill-design.md) and
[AGENT_SKILL.md](AGENT_SKILL.md). Rejected: documentation-only rules (violations are silent) and an
`amsforge harness` core command (moves agent policy into the compiler CLI; revisit if the helper
proves fragile).

**Consequences:** Changes to locked files are detected and stop the loop, but an agent with the same
file permissions as the human can still create a new session; real assurance needs the spec outside
the agent's writable area or an expected hash supplied by the human. `HAR-*` codes join the registry.
Mixed-signal flows stay outside the contract. The compatibility policy remains a separate v1.0 part.

**Supersedes:** Nothing.

## ADR-046 --- Compatibility Policy: Stability Tiers, Version Rules and Enforcement

**Date:** 2026-12-20

**Status:** Accepted by the owner (design approved 2026-12-20).

**Decision:** Publish one compatibility policy, [COMPATIBILITY.md](COMPATIBILITY.md), with three
tiers (stable, provisional, internal), a registry of every versioned public surface, package and
schema version rules, a deprecation rule (marked, kept for a full minor release, warned with the
reserved range `AF9xxx`, removed only in a major) and a migration-note rule. Only the pure-analog
verification loop, AMS-IR 1.0, 1.1 and 1.9, and the probe configuration and recording 1.0 are
stable at v1.0; mixed-signal, cosim, native, performance and evidence formats stay provisional.
Enforcement is in `tests/compat/`: a registry scan of every schema-version literal in `src/`,
hash-protected frozen fixtures, an additive-evolution check for output formats, and a snapshot of
the stable CLI options.

**Evidence:** [design](superpowers/specs/2026-12-20-compatibility-policy-design.md). Rejected:
declaring every format stable (unverifiable for mixed-signal formats) and covering only the agent
loop (the ROADMAP also names IR and probe/export formats).

**Consequences:** A new schema version cannot land without a registry row; a stable format cannot
change incompatibly without a major release; fixtures can be removed only through an ADR.
Nothing under `src/` changed in that work and exit codes 1 and 2 stay as documented. (The IR
reader's unknown-version message did not name the version then; a later change makes it do so.) The 1.0.0 version bump and release gates remain
separate.

**Supersedes:** Nothing.

## ADR-047 --- 1.0.0 Is the First Public Release; Release Gate and Loop Gate

**Date:** 2026-12-21

**Status:** Accepted by the owner (design approved 2026-12-21).

**Decision:** The first public release of AMSForge is 1.0.0, not 0.4.0. The M4.1 publication gates
are carried by 1.0.0. The release documents name 1.0.0 as a candidate while the package version
stays `0.4.0`; one later commit, made only on the owner's instruction after every gate has passed on
one exact candidate revision, bumps the version, and `tests/release/test_version_consistency.py`
guards both states. The checklist is split into agent-verifiable gates and owner actions. Two gates
are added to the existing qualification stages without a new CI job: `tests/compat` is a required
prefix of the `broad` stage and of pull-request CI, and the real-tool loop gate
(`tests/container/test_loop_gate.py`) runs the packaged harness loop with the real openvaf and
ngspice inside the `amsforge-ci` profile image, in the manual `profiles` stage only.

**Evidence:** [design](superpowers/specs/2026-12-21-release-gate-1-0-design.md),
[release notes](releases/1.0.0.md), [checklist](release/CHECKLIST.md) and
[COMPATIBILITY.md](COMPATIBILITY.md). Rejected: publishing 0.4.0 first (its candidate was never
published and the stability promise belongs to 1.0.0), a readiness-report script (deferred until the
checklist format settles) and documentation-only changes (no evidence for the central promise).

**Consequences:** Rights and license evidence, private vulnerability reporting, publication
authorization, the physical Docker/Podman runs and public CI remain human actions. The loop gate was
not run in a container during preparation; its first real run is the manual profiles stage. The
`amsforge-rust-runtime` distribution and cosim worker keep their own versions.

**Amendment (2026-12-21):** Qualification evidence is bound to one revision, so the final full
qualification runs on the version-bump revision, not before it. Earlier runs on `0.4.0` are
rehearsals. The workflows read the version from `pyproject.toml` instead of pinning it.

**Amendment (2026-12-21, optional skips):** A broad-stage skip is optional only when a standard
public runner cannot have the input: external CP-PLL sources, `nix`, explicitly selected images, or
locally sealed evidence. Tests that need the pinned ngspice header and libraries, OpenVAF, the FST
tools, the Rust runtime wheel or the cosim worker must run; the broad job builds the locked
toolchain image and copies its tools to the runner (`scripts/release/install_native_tools.sh`).
The CP-PLL acceptance tests therefore give no release evidence.

**Supersedes:** The 0.4.0 release target of M4.1.

## ADR-048 --- Fixed-Width Vectors Are Expanded to Scalars After Parsing

**Date:** 2026-12-30

**Status:** Accepted by the owner (design approved 2026-12-30).

**Decision:** A fixed-width vector is expanded to scalars named `name[index]` directly after parsing,
left bound first, for both the standalone and the project path. AMS-IR schemas, runtimes and bridge
semantics stay scalar; a bridge names one bit. Elaboration binds whole vectors from the left bound
and accepts positional connections. The terminal map is written to `model.cir` for a standalone
model with vectors, and to `backend_ports[].source` in a project's `origin-map.json`.

**Evidence:** [design](superpowers/specs/2026-12-30-vector-ports-design.md) and
`tests/integration/test_vector_ports.py`. OpenVAF 23.5.0 rejects vector ranges. `INP2N` in the locked
ngspice reads at most 20 nodes for one OSDI device. Rejected: vector types in AMS-IR (a new schema in
every consumer, still expanded for OpenVAF) and expansion only in the backend (bits would be invisible
to elaboration, bridges and the event runtime).

**Consequences:** Lowering more than 20 electrical ports now fails with `AF6001`, also for scalar
models, which ngspice rejected later. Models are not split automatically. A write to a discrete bit
that is not provably 0 or 1 is rejected, because truncation is not modeled. The parser tables changed.

**Supersedes:** Nothing.

## ADR-049 --- Analog State in Mixed Modules and Current Loads on Inputs

**Date:** 2027-01-01

**Status:** Proposed; accepted when the owner merges it.

**Decision:** The restricted `ddt` subset of ADR-014 is also admitted in the analog partition of a
mixed-signal module, with every restriction on operands and contexts unchanged. Mixed schema 1.8 keeps
its structure, and its analog view uses schema 1.9 when `ddt` occurs. An electrical `input` port may be
the target of a current contribution in every schema. A voltage contribution that names an input port
is still rejected. A model port bound to ngspice ground is not an observable capacitor state.

**Evidence:** public issue `Nexplico-Ltd/AMSForge#2` and
`tests/integration/test_mixed_analog_state.py`: the state follows both the analytic response and the
analog-only circuit across a bridged mode change, and 1 uA into a 1 kOhm input load gives 1 mV.

**Consequences:** Port direction describes the interface, not the absence of current. Passivity is not
proven. Releases up to 1.0.0 reject the newly admitted documents, so the next release is a minor one.
The unmodified upstream CP-PLL filter now compiles; the accepted evidence for the adapted copy is
unchanged. A new schema for mixed `ddt` was rejected: 1.8 is provisional and its structure is the same.

**Supersedes:** The mixed-derivative and input-port parts of ADR-014.
