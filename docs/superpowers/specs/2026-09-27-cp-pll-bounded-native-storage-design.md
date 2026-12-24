# CP-PLL Bounded Native Storage Follow-Up Design

**Status:** Written specification approved by the user on 2026-09-27
**Scope:** Completion of the approved adapted CP-PLL compatibility checkpoint
**Baseline:** `527771ecefbeb1fd71afc97137911918a133b9da`

## Goal and Relationship to Existing Acceptance

Complete the previously approved adapted noise-free CP-PLL closed-loop
checkpoint without changing model equations, event timing, reference data,
comparison tolerances, or resource budgets. ADR-012 remains authoritative:
M3 synchronization acceptance is already complete. This follow-up does not
claim M4 CDR acceptance or full upstream Verilog-AMS compatibility.

The existing closed-loop design, implementation plan, numerical policy,
reference provenance, and acceptance harness remain binding. The remaining
work is Task 12 physical loop acceptance and Task 13 final regression,
documentation, and review. This document supplements their storage strategy.

The latest recorded regression has 1212 passes, two closed-loop resource
failures, and one optional skip. The nominal runs exceeded the 512 MiB
parent-process RSS ceiling before completing 40 us. Neither failure proves
that native plot retention is the only cause. Active-plot destruction caused
native resume failures; INTERP failed the crossing contract. Both experiments
were reverted and are excluded from this design.

## Selected Architecture

Keep the existing Python event runtime, shared-library adapter, callback
observation path, and streamed project publication. Do not add a process
boundary or restart transient analyses. First measure retained Python and
native data at increasing simulation times to establish the source of growth.
Use bounded diagnostic sampling; do not retain per-callback profiling history.
Measure process RSS and native vector length, Python retained allocations,
and callback/accepted-point counts where available. Record profiling overhead
and distinguish diagnostic runs from acceptance runs.

Evaluate shared ngspice's supported `save none` mode as the native storage
strategy for streamed project execution. The ngspice-44.2 `outitf.c` source
sets vector storage length to one and overwrites the latest value in this
mode. The shared callback reads the latest vector value. This is a feasibility
basis, not proof that all existing stop/resume behavior is preserved.

Sources:

- https://github.com/imr/ngspice/blob/ngspice-44.2/src/frontend/outitf.c
- https://github.com/imr/ngspice/blob/ngspice-44.2/src/sharedspice.c
- https://ngspice.sourceforge.io/docs/ngspice-44-manual.pdf

`save none` also enables native collection of all eligible vectors rather
than restricting it to the existing selected nodes. Native storage should
therefore be bounded by circuit size, while the Python callback filter keeps
only explicitly configured observations, A2D endpoints, and sampled state
nodes. Do not describe this mode as selective native collection.

## Contracts and Isolation

Apply the new storage mode only to streamed project execution. Preserve the
existing default API's history and deck save behavior. No frontend construct,
IR schema, bridge configuration, physical equation, or public CLI option is
added by this follow-up. Storage belongs in the ngspice backend.

Before making this the default streamed path, demonstrate that initialization,
accepted-point callbacks, A2D threshold stops, exact requested DES boundaries,
D2A updates, paused resume, and immutable arrival snapshots behave as before.
Test repeated pauses and both signs of binary64 endpoint representation error.
A regressing callback must not be classified as a rejected trial merely from
its timestamp; establish its native origin before relying on such filtering.

The native `savenone` flag is static in the inspected version. Determine its
lifetime and isolation across sequential adapters before implementation
approval of the concrete plan. A streamed run must not silently change a
later default-history API run. If the existing native library lifecycle cannot
provide isolation without an architectural extension, report that blocker
and revise this design rather than silently changing API behavior.

Missing observed vectors, nonfinite samples, missed crossings, early returns,
or time overruns remain errors. Do not fall back to history retention in a
run advertised as bounded. Continue atomic failure cleanup and bounded
message tails. Do not destroy the active plot, enable INTERP, use UIC,
restart from partial capacitor state, or relax event grouping tolerance.

## Verification and Acceptance Gates

1. Establish a diagnostic baseline and identify retained allocations. Confirm
   the selected pinned library version and capture the measurements outside
   tracked source. Separate native allocations from file-cache accounting.
2. Add meaningful adapter tests for streamed storage selection, observation
   filtering, default-history preservation, repeated pauses, exact boundary
   handling, and sequential-library lifecycle where applicable.
3. Run short native Docker and Podman checks exercising RC A2D/D2A feedback,
   sampled-real voltages, and multiple stop/resume cycles. Compare observations
   against independent expected values and the existing numerical budgets.
   Confirm that native vector length remains bounded as callbacks continue.
4. Repeat the required physical CP, LPF, and VCO block acceptance. Run focused
   backend/runtime/project regressions before expensive loop acceptance.
5. Complete two nominal 40 us runs and one 2 ps maximum-step convergence run
   per pinned launcher. Nominal maximum step remains 10 ps; the tick is 1 fs,
   event grouping tolerance is zero, timeout is 1800 s per run, dispatch
   ceiling is 10000 per boundary, and nominal parent RSS is at most 512 MiB.
   Report container peak memory separately. Existing correlation, lock,
   acquisition, artifact-repeatability, and convergence checks remain intact.
6. Run the full regression from a clean committed checkout. Update acceptance
   evidence and public storage documentation only to match demonstrated
   behavior. Require review before declaring the checkpoint complete.

A short diagnostic run never substitutes for the fixed 40 us acceptance.
Do not regenerate golden files or widen numerical/resource budgets. If bounded
storage passes but correlation fails, diagnose that failure under the original
policy; resource success alone is not checkpoint completion.

## Likely Files and Completion Evidence

Changes are expected in `src/amsforge/backends/ngspice/cosim_adapter.py`,
`shared.py` only if a demonstrated lifecycle requirement needs it, focused
backend tests, and native integration tests. Documentation will cover the
actual backend storage contract in `docs/ARCHITECTURE.md`, benchmark guidance,
and acceptance evidence. Avoid unrelated refactoring.

Record the final source revision, pinned tool versions and image identities,
commands and outcomes, RSS measurements, unchanged policy/reference hashes,
remaining unsupported assumptions, and the final review. Generated traces,
profiling output, and build artifacts remain outside Git.

## Review and Planning Gate

The user selected option 1: resolve memory retention in the existing
architecture using measured evidence and the supported native storage mode.
This written specification requires user review. After written-spec approval,
use writing-plans to define exact diagnostics, lifecycle isolation, tests,
implementation steps, and execution method. No product changes are authorized
by conversational direction alone under the invoked brainstorming workflow.
