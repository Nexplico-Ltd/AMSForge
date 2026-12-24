# CDR Solver Precision and Physical Correlation Qualification

## Intent, approval stage, and success

The user requested correction of the frozen CDR's physical qualification
failure, selected an explicit solver precision profile, and approved the
in-chat input/application boundary, validation strategy, and provenance/error
contract. This written specification makes those sections concrete. It still
requires written-spec review before implementation planning and plan review
before implementation.

The intended outcome is two reproducible complete CDR physical runs that pass
all six frozen correlation families, supported by analytic pulse-response and
solver precision refinement evidence. Preserve the frozen six sources, project,
bridge configuration, original testbench, stimulus, independent measurement
and reference generation code, golden data, reference provenance, and numerical
comparison policy. No reference regeneration, budget widening, oscillator
substitution, frontend language expansion, or synchronization approximation is
authorized by this design.

Relevant requirements are PRD 5.4 FR-17/18/19 and the numerical integrity
requirements, CDR_BENCHMARK Sections 6-8, and ADR-019/020. This is physical
correlation qualification for the frozen nominal finite scenario. Final clean
Docker/Podman system acceptance, release readiness, noise equivalence, and the
remaining MVP criteria stay separate.

## Evidence and selected approach

The retained physical run at execution revision `cd502de` passes acquisition,
phase, and recovery but fails frequency, Vctrl, and activity. Frequency differs
by 111.349084208 ppm against a 100 ppm budget. Maximum Vctrl difference is
50.4975774963 mV against the 1 mV engineering cap. Window [384,512) UI has
11-pulse and 1.1 ns activity differences against 10-pulse and 1 ns budgets.
See [the failure record](../../acceptance/cdr-correlation.md).

Exact RC integration driven by that DUT's own pulses disagrees with observed
Vctrl by up to 1.1582929211 mV. A short compiled-OSDI pulse probe has about
3.94 uV error at standard precision and less than 4e-13 V with the candidate
settings. This establishes precision sensitivity in the short experiment;
it does not establish full CDR qualification or the complete native root cause.

First make solver settings explicit, auditable, and physically tested. If
analytic or full-horizon refinement/correlation fails, preserve the failure
and investigate native discontinuity handling under a separately reviewed
design. Do not automatically change integration method, maximum step,
breakpoint logic, tolerances, or native library build in search of a pass.

## Public input and scope

Add `--solver-profile FILE` to the existing project mixed-domain `simulate`
command. Example:

```sh
amsforge simulate --project benchmarks/cdr/project.json \
  --bridges benchmarks/cdr/bridges.json \
  --testbench benchmarks/cdr/testbench.cir \
  --solver-profile benchmarks/cdr/execution/solver-nominal.json \
  --until-tick 4096000000 --output-dir artifacts/cdr-nominal
```

The flag requires `--project`, `--bridges`, `--testbench`, and mixed-domain
execution. Reject its use for analysis, compilation, event-only projects,
analog-only projects, and single-source flows. The ngspice backend's Python
configuration gains an optional immutable precision value; frontend and
generic co-simulation interfaces do not change. Existing calls without the
flag retain their current execution behavior and native options.

Profile schema 1.0 has exactly these fields:

```json
{
  "schema_version": "1.0",
  "backend": "ngspice",
  "options": {
    "reltol": 0.000001,
    "abstol": 0.000000000001,
    "vntol": 0.000000001
  }
}
```

Require all three option keys and reject unknown fields, duplicate JSON keys,
unknown versions/backends, numeric strings, booleans, nonfinite/overflowing
numbers, `reltol` outside `0 < reltol < 1`, and nonpositive absolute tolerances.
`reltol` is dimensionless, `abstol` is in amperes, and `vntol` is in volts.
Only these options are configurable by this profile. Read profile bytes once,
parse that snapshot, and hash/save those exact bytes. Paths containing spaces
or non-ASCII characters are valid; they never become native command fragments.

Add execution profiles as new, non-reference inputs under
`benchmarks/cdr/execution/`. Do not edit the frozen bundle's existing files.

| Execution role | RELTOL | ABSTOL (A) | VNTOL (V) |
| --- | --- | --- | --- |
| Nominal candidate | 1e-6 | 1e-12 | 1e-9 |
| Precision refinement | 5e-7 | 5e-13 | 5e-10 |

Both retain 1 ps maximum step, 1 fs event tick, zero event-time tolerance,
4096 UI / 4.096 us horizon, one configured OpenMP thread, the existing 1800 s
simulation timeout, and ADR-020 integral lowering. No implicit selection by
CDR model name or source hash is added.

## Application and native evidence

The ngspice adapter applies the typed options to its generated transient
control deck before circuit loading and transient initialization. Render
managed values in deterministic round-trip numeric form and fixed key order;
never concatenate caller-provided option names or expressions. Retain original
testbench bytes separately. Extract only the focused deterministic deck
preparation logic needed for execution and saved-evidence validation; do not
refactor unrelated parsing or scheduling.

When a profile is explicit, the original deck cannot also define any managed
option. Reject duplicate ownership even if values agree. Recognize supported
`.option`/`.options` spellings, case variation, whitespace, and continuation
lines. Reject ambiguous option abbreviations in profiled decks rather than
letting native parsing silently bypass the conflict check. Preserve unrelated
deck options. Existing control-section/dependency restrictions still apply.

After the existing transient initializes and pauses at time zero, request the
native current-option listing with the read-only `option` command. Capture
that command's complete message response separately from bounded log tails.
Parse the three managed values and require a unique, finite reading equal to
the requested values. Missing, ambiguous, or mismatched readings fail
initialization; requested settings alone are not described as observed values.
The audit must not reset/restart the circuit or advance time. Demonstrate
readback behavior and sufficient numeric display precision in pinned ngspice
44.2 tests before the expensive full-horizon gate. If native output cannot
substantiate a requested value, reject that profiled execution explicitly.

The [ngspice 44 manual](https://ngspice.sourceforge.io/docs/ngspice-44-manual.pdf),
Sections 11.1.2 and 13.5.55, describes the tolerance roles and current-option
listing. Options changed for a future analysis are distinct from current
options, which is why the audit follows actual transient initialization.
The existing forced breakpoints, sync-step limiter, external-source update
contract, callback filtering, and endpoint normalization remain unchanged.

## Saved-run and verification contract

Profiled project runs atomically publish these additional artifacts:

- `inputs/solver-profile.json`: exact original profile bytes, included in the
  existing `cdr_input_evidence` hash inventory for CDR runs.
- `ngspice-runtime.cir`: the exact generated control deck loaded by the adapter,
  including solver options, storage selection, and transient controls.
- `ngspice-solver-options.txt`: native readback response captured at time zero,
  with stable newline encoding and no added timestamps or temporary paths.

Add optional manifest block `ngspice_solver`, schema 1.0, containing
`mode: "explicit"`, `requested_options`, `observed_options`, and artifact
SHA-256 records for those three logical paths. Record readback method
`current-options-after-time-zero-v1`. Keep the run manifest and CDR input
inventory schema versions at 1.0: this is optional additive evidence, not
a reinterpretation of existing required fields. The native shared-library,
storage, execution revision, and environment identities remain separately
mandatory.

The verifier validates all new bytes and hashes, parses the captured profile
and native listing, checks their values against manifest fields, and rebuilds
the expected runtime control deck from captured original inputs and the shared
deterministic preparation helper. Reject changed controls, conflicts, or an
explicit solver block without complete matching evidence. Never read original
profile/deck paths or start a native tool during verification.

The nominal CDR comparison profile and all six numerical comparison rules stay
unchanged. Profiled CDR verification admits the two declared precision tuples;
other tuples fail with an unsupported-execution-profile diagnostic. Existing
unprofiled saved CDR runs with sufficient original input evidence remain
verifiable. They do not acquire a precision qualification claim.

New verification results use schema 1.1 and retain existing measurements and
checks, plus exact profile bytes and the solver block in provenance. Bind
embedded profile bytes to their artifact hash just as the saved comparison
policy is bound to its hash. Include runtime-deck and native-listing hashes.
Standalone validation checks embedded profile bytes against requested options,
requested against recorded observed options, and artifact hash bindings against
inventories without accessing original inputs. It cannot reparse a native
listing or rebuild a runtime deck whose bytes are absent. Those two checks
belong to saved-run verification. Native raw-listing content and runtime deck
need not be embedded: their hashes describe saved evidence, not signed
attestation.

`report` accepts both result schemas 1.0 and 1.1. Its 1.0 validation contract
remains intact. Schema 1.1 with no recorded solver block represents precision
as `unrecorded`, with no fabricated values or artifact hashes. Reports show
requested and observed tolerances with units for explicit profiles and
`unrecorded` for legacy/default evidence. Unknown result schemas are rejected.
Identical saved inputs and verifier identity still produce identical results
and reports. Output destination paths, timestamps, and elapsed verification
time are excluded from canonical results.

## Analytic pulse validation and fixed precision budgets

Before full CDR execution, test the real compiled source-generated model's
control voltage against an independent analytic RC oracle under prescribed
UP/DN voltage changes. Cover UP only, DN only, simultaneous high states,
overlapping pulses, release to zero current, repeated stop/resume boundaries,
and boundaries followed by multiple accepted native samples. Use the frozen
100 ps pulse width and voltage mapping; initialize the capacitor to the
observed frozen zero-voltage baseline without introducing UIC.

The oracle uses frozen R, C, and pump current and exact rational pulse times:

```text
tau = R*C
V(t+h) = V(t)*exp(-h/tau) + R*I*(-expm1(-h/tau))
I = +Icp for UP only, -Icp for DN only, and 0 otherwise
```

Here `I` is current charging the capacitor, opposite to the generated
outward-positive node contribution. Stable `expm1` evaluation avoids
cancellation; compare every retained native control sample, including
switching boundaries and final samples, at its actual time. Do not resample.
Oracle code belongs to physical validation, not compiler/runtime semantics.

Nominal and refined pulse tests must each have maximum absolute error at most
1e-6 V. This is one thousandth of the frozen 1 mV control engineering budget;
the oracle's floating evaluation error is included within this budget, not
added afterward. Establish oracle correctness with independent closed-form
single-pulse checks and exact-time clipping tests. Retain default-precision
failure characterization to demonstrate the original defect, but do not make
an optional diagnostic into a qualification pass.

Compare nominal candidate and refined full-CDR measurements using the fixed
qualification-only limits below. These measure execution precision stability;
they do not modify frozen reference comparison budgets or lock definitions.

| Refinement quantity | Required bound |
| --- | --- |
| Acquisition | Both locked; same 128 UI acquisition window |
| Steady frequency error difference | At most 10 ppm |
| Steady phase peak difference | At most 5 ps |
| Signed steady phase bias difference | At most 5 ps |
| Every corresponding Vctrl grid sample | Absolute difference at most 100 uV |
| UP/DN counts, separately in each window | Difference at most 1 pulse |
| UP/DN high times, separately in each window | Difference at most 100 ps |
| Recovered data | Each compares at least 512 postlock bits with zero errors |

Frequency, phase, control, and activity refinement limits are one tenth of
their frozen comparison limits. Acquisition is a discrete reporting window,
so its label must remain stable. Recovery retains exact correctness rather
than introducing an artificial fractional error budget. Counts need not equal
reference recovery counts. Use rational trace times for per-window high-time
refinement comparisons so decimal serialization cannot decide a 100 ps
boundary. Other numeric limits are inclusive with no extra comparison slack.
Do not add global edge-by-edge equality between different precision runs.

## Physical qualification sequence

Use an isolated implementation worktree and a clean committed snapshot in
the unchanged pinned CI Docker image. Required tools must fail the gate if
unavailable. Check frozen hashes before and after each physical execution.
Run the short analytic/native audit gates first, then:

1. Run the complete frozen source project with the nominal candidate profile,
   using public `simulate`, `verify`, and `report`.
2. Repeat independently with the same nominal profile and environment. Both
   runs must pass all six frozen families. Event and fixed-grid Vctrl
   observation files must be byte-identical between these two physical runs.
3. Run the complete source project once with the refined profile. It must
   independently pass all six frozen families and every precision-stability
   condition above against the first nominal run.

Require complete input evidence, 4097 actual Vctrl samples, source-mapped
events, meaningful tool/library/image/revision provenance, and public command
success for all three qualifying runs. Re-verify the same saved run twice to
prove canonical result/report determinism; different physical-run manifests
need not have identical hashes. Do not reuse the old default-precision DUT as
one of these profiled physical runs.

Retain every complete numerical failure and its native execution evidence.
The new precision comparison is a deterministic physical test/acceptance
helper with a machine-readable evidence summary, not a new public `verify`
mode or a seventh frozen family. Record per-check limits/differences and all
three profile/input/observation/result identities. Preserve evidence under
the new plan's ignored workspace; never delete earlier failure evidence.

Qualification requires all analytic, audit, repeat, frozen-correlation, and
refinement gates to pass. A gate failure is not permission to tune profiles
or budgets after observing results. Diagnose it, retain exact values, and
return for a focused design revision if a native integration change or new
precision settings are needed.

## Error handling, tests, and documentation

Profile validation and deck conflict detection precede OpenVAF/ngspice startup.
CLI usage errors use existing argparse exit 2. Project configuration,
initialization, and simulation failures retain the existing project exit 1
and staged-output cleanup contract. Verification remains 0 for all-family
pass, 1 for published numerical failure, and 2 for invalid/unverifiable input
or processing/publication failure. Reporting remains 0 for successful rendering
of either pass or fail and 2 on error.

Inspect existing CLI, project capture/publication, adapter, storage/shared
library, verification, and physical CDR tests before implementing changes.
Use test-first cases for strict profile parsing, flag scope, round-trip
rendering, managed-option conflicts/continuations, and unchanged unprofiled
execution. Test native listing capture separately from streaming log tails,
duplicate/missing/mismatched readback, and no time advance or circuit reset.
Test read-once ownership, relocated paths, missing artifacts, corrupt hashes,
runtime-deck changes, profile/listing/manifest disagreement, and schema 1.0/1.1
standalone validation. Include malformed nested JSON and finite numeric
boundaries. Maintain installed-wheel verification/report smoke tests outside
repository imports.

Add meaningful analytic and physical synchronization tests, qualification
boundary tests, nominal-repeat observation comparison, and the third refined
full-horizon run. Run focused tests and the practical broader regression;
record host optional-tool skips separately from mandatory physical outcomes.
Retain the known raw native `idtmod` failure characterization separately.

Update README, mixed-signal configuration and architecture documentation,
CDR benchmark status, PRD/ROADMAP checkpoints, and development handoff. Record
the accepted precision/application boundary in DECISIONS only after written
approval. Add a new physical qualification record containing exact profiles,
native readings, library/image/revision identities, commands, all six values,
refinement differences/limits, elapsed time, and maximum resident memory for
all three full runs. Preserve the earlier failed-correlation record as history.
Do not claim final MVP or Docker/Podman system acceptance from this gate.

## Risks and implementation handoff

Tighter convergence may leave clock-sampling or discontinuity errors visible,
and closed-loop pulse decisions may expose sensitivity beyond the fixed
refinement budgets. Native option output may differ across builds or lack
sufficient precision. Restrict readback qualification to the pinned tested
native contract and reject unprovable explicit settings. Runtime overhead may
rise; measure it and preserve the existing timeout rather than silently
extending it. No general native reset, interpolation, source-ramp workaround,
model retuning, or native patch is included.

The next stage after the user approves this written specification is
`superpowers:writing-plans`. The implementation plan must preserve these
interfaces, numeric thresholds, three-run evidence sequence, and failure
boundaries. Review that written plan and select its execution method before
any implementation action.
