# AMSForge

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

**AMSForge** is an open-source framework for translating a practical
subset of Verilog-AMS into models and runtime components executable with
open-source analog and discrete-event simulation infrastructure.

> Project status: v0.4 / MVP is accepted for the documented supported subset
> and noise-free six-source CDR over 4096 UI. All ten PRD acceptance criteria
> are mapped to qualification evidence in the
> [final MVP record](docs/acceptance/v04-mvp.md). Docker and Podman development
> and CI profiles pass the installed headless workflow with pinned dependencies.
> The first public release is planned as `1.0.0` (GitHub source release, wheel/sdist, and
> public CI). The 1.0.0 documentation is in
> [docs/releases/1.0.0.md](docs/releases/1.0.0.md); publication and its public
> CI gate are not yet complete.

For a clean installed package example, test setup, and version limitations,
see [Installation](docs/INSTALLATION.md). Security reporting readiness is
tracked in [SECURITY.md](SECURITY.md).

For a clean checkout on another machine and post-MVP work, see the
[development handoff](docs/DEVELOPMENT_HANDOFF.md).

M6.1 adds passive project signal discovery and static probe-plan validation:
`amsforge probe list`, `amsforge probe validate`, and `amsforge probe approve`.
See [Probe selection and identity](docs/PROBES.md) for the Python API, YAML/JSON
configuration, supported adapter bindings, and explicit saved-plan approval.
M6.2 adds bounded compressed recording and offline CSV/FST export.
Use paired `simulate --probe-plan PLAN --recording-policy POLICY` options with
a project, then `amsforge probe export --run RUN --format csv --output-dir DIR`.
Inspect saved observations and assignment/bridge evidence with
`amsforge probe inspect --run RUN`, or add `--format json --all` for automation.
Binary event FST export uses pinned libfst directly; event-only runs require an
exact `--tick-period`, for example `0.000000001`. See [PROBES.md](docs/PROBES.md).

The agent skills (`amsforge-diagnostics` to explain analysis reports and `amsforge-harness` to iterate a
model against a locked spec) ship inside the package; install them into a directory you choose with
`amsforge skill install --dest DIR`. See the [AMSForge Agent Skill guide](docs/AGENT_SKILL.md).

For repository performance workloads, resource measurement and worker profiling,
see [Performance Engineering](docs/PERFORMANCE.md). Ordinary benchmarks and
instrumented/profiled trials are separate; qualification is tracked in the
[M7.1 acceptance record](docs/acceptance/m71-performance-baseline.md).

Rust is the default for event-only simulation (ADR-033) and supported
project-mixed simulation (ADR-036). Event-only execution requires the matching
Rust extension; project-mixed execution uses the standalone
`amsforge-cosim-worker` with ngspice. Missing or unsupported Rust execution
fails without automatic fallback. Python and hybrid execution backends are
frozen references; new execution features and performance work target Rust.
The Python compiler, CLI and independent verification remain actively supported.
See [Installation](docs/INSTALLATION.md), the
[M7.4 acceptance record](docs/acceptance/m74-rust-event-parity-adr031-20261019.md)
and the [reference backend archive](docs/REFERENCE_BACKEND_ARCHIVE.md).

## ngspice Environment Inspection

M8.1 adds `amsforge backend inspect ngspice --library PATH --output-dir DIR`.
It checks the selected pinned binary, code-model inventory, APIs, patch sidecars,
model loading, circuit lifecycle and OSDI/XSPICE composition. It saves both passing
and failing inspection evidence. See [Installation](docs/INSTALLATION.md#ngspice-environment-inspection)
and the [M8.1 qualification record](docs/acceptance/m81-capability-management.md).
Inspection does not qualify native source mappings; M8.2 is closed as a measured no-go (ADR-041) and M8.3 has no candidate to qualify.

## Vision

AMSForge is **not** initially intended to be a complete Verilog-AMS
simulator or a full IEEE Verilog-AMS implementation. Its first goal is
to provide a deterministic, validated compatibility layer for useful
mixed-signal behavioral models.

The initial execution architecture is:

``` text
Verilog-AMS source
        |
        v
 Parser / Front End
        |
        v
      AMS-IR
      /    \
     v      v
Analog      Event
Lowering    Lowering
  |           |
  v           v
Verilog-A/   DES Runtime
VAF/ngspice   |
     \       /
      v     v
   Co-simulation
       Runtime
          |
          v
 Results + Correlation
```

The first reference benchmark is a behavioral **analog CDR** using an
Alexander/bang-bang phase detector, charge pump, loop filter, VCO,
slicer, and A2D/D2A boundaries.

## Design Principles

1.  Deterministic compiler first; AI agent second.
2.  Explicit supported-subset contract.
3.  Unsupported constructs must fail loudly rather than be silently
    approximated.
4.  Mixed-signal semantics are represented in an intermediate
    representation (AMS-IR).
5.  Analog and event-driven execution are separate domains with an
    explicit synchronization protocol.
6.  Commercial AMS simulation may be used as a golden reference for
    correlation, but is never required to run AMSForge.
7.  Every supported construct requires regression tests.
8.  Backends should remain replaceable; ngspice/VAF is the initial
    backend, not the architecture boundary.

## Initial Repository Layout

``` text
amsforge/
├── README.md
├── AGENTS.md
├── CONTRIBUTING.md
├── docs/
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── VERILOG_AMS_SUBSET.md
│   ├── AMS_IR_SPEC.md
│   ├── COSIM_PROTOCOL.md
│   ├── CDR_BENCHMARK.md
│   ├── ROADMAP.md
│   └── DECISIONS.md
├── src/
│   ├── frontend/
│   ├── ir/
│   ├── lowering/
│   ├── runtime/
│   ├── backends/
│   └── cli/
├── tests/
│   ├── unit/
│   ├── constructs/
│   ├── integration/
│   └── regression/
├── benchmarks/
│   └── analog_cdr/
└── (agent skills ship in src/amsforge/agent_skills/)
```

## Proposed CLI

``` bash
amsforge analyze model.vams
amsforge compile model.vams --backend ngspice
amsforge simulate model.vams --testbench model.cir --output-dir artifacts/model-run
amsforge verify artifacts/cdr-run --reference benchmarks/cdr --output-dir artifacts/cdr-verification
amsforge report artifacts/cdr-verification --format markdown --output artifacts/cdr-report.md
```

The implemented analysis command is:

```bash
amsforge analyze design.vams
amsforge analyze design.vams --format json
```

Analysis reports frontend recognition, semantic validity, deferred work, and
unsupported constructs. Supported/deferred reports exit successfully;
unsupported/invalid reports return non-zero. This is not a claim of compile
or simulation support. Install the source package with `python3 -m pip install .`
to use the `amsforge` command.

M1.2 adds an IR-only compile mode:

```bash
amsforge compile design.vams --emit-ir build/design.ir.json
```

`--emit-ir OUTPUT` emits canonical, newline-terminated AMS-IR JSON with schema
version `1.1` to the requested output path. The source must be eligible for the
pure-analog M1.2 IR subset. Deferred event processes, unsupported constructs,
invalid semantics, unreadable input, or an invalid/unwritable output destination
return non-zero and emit a diagnostic on stderr.

The IR reader remains compatible with schema `1.0`. Legacy documents retain
their original schema version and declaration fields when rendered again;
port directions are never inferred for schema `1.0`.

The IR artifact is published atomically. AMSForge completes frontend analysis,
IR construction, validation, and canonical rendering before creating a
temporary file in `OUTPUT`'s parent directory. It then replaces `OUTPUT` with
the completed file. On failure, any pre-existing output is preserved and the
temporary file created by that invocation is removed.

M1.3 adds the ngspice backend mode:

```bash
amsforge compile design.vams --backend ngspice --output-dir build/design
```

The backend mode emits exactly `model.va` and `model.cir` in a new output
directory. `model.va` contains the lowered Verilog-A module. `model.cir` is an
inspectable template that loads the compiled `model.osdi` with `pre_osdi` and
instantiates the model. Compile `model.va` with OpenVAF to create `model.osdi`
before using the template. AMSForge does not create `model.osdi`.

The template contains no stimulus or analysis command, so it is not a
standalone simulation deck. AMSForge validates and renders both artifacts
before writing them into a private staging directory, then publishes that
directory atomically only if the destination does not already exist. A failed
invocation removes its own staging directory and leaves the destination
untouched. The two compile modes are mutually exclusive. Artifact generation
does not claim that OpenVAF compilation, ngspice loading, or simulation
succeeded.

M1.4 adds the verified pure-analog execution command:

```bash
amsforge simulate SOURCE --testbench DECK --output-dir DIR
amsforge simulate tests/integration/fixtures/gain.vams \
  --testbench tests/integration/fixtures/gain.cir \
  --output-dir artifacts/gain-run
```

The user supplies a complete ngspice deck containing the circuit, stimulus,
and analysis. Before simulation, the active deck must load `model.osdi` with
`pre_osdi model.osdi`, define `.model af_instance af_model`, and instantiate
the generated `N1` model with the generated port count and `af_instance`
model name. The generated `model.cir` remains an inspectable template; it is
not the user deck and does not supply stimulus or analysis.

The command writes `model.va`, `model.cir`, compiled `model.osdi`, the copied
`testbench.cir`, `trace.dat` when requested by the deck, `manifest.json`, and
`openvaf.stdout`, `openvaf.stderr`, `ngspice.stdout`, and `ngspice.stderr`.
The manifest records source and deck SHA-256 hashes, AMSForge and tool
versions, and pinned runtime identity when available. The destination must
not already exist; results are published atomically only after compilation
and ngspice analysis succeed. A failed run leaves no published result
directory and preserves any destination created concurrently.

For reproducible headless use, run the command in a pinned runtime image with
the source mounted read-only, the output mounted writable, and a bounded
writable `/tmp` tmpfs; see [Container Runtime](docs/CONTAINER_RUNTIME.md).
M1.4 covers pure-analog model execution only. A2D/D2A synchronization,
mixed-signal co-simulation, verification, and waveform correlation belong to
later milestones.

## Spec check

`amsforge check` judges a saved pure-analog transient run against a human-written spec check
file (rise or fall time, gain, final value, extremes, and a value band around a reference
waveform) and exits 0 on pass, 1 on failure and 2 on anything else:

```bash
amsforge check --run artifacts/gain-run --spec check.json
```

Mixed-signal runs, AC analysis and time-shift tolerance are unsupported. See
[docs/SPEC_CHECK.md](docs/SPEC_CHECK.md) for the spec format, definitions and diagnostics.
For agent-driven use, `--format envelope` on `analyze`, `compile`, `simulate` and `check` returns one
machine-readable JSON envelope per stage; see [docs/LOOP_CONTRACT.md](docs/LOOP_CONTRACT.md).
Which interfaces are stable and how they evolve is defined in [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## M2.1 Event Scheduler API

```python
from amsforge.runtime import EventScheduler

scheduler = EventScheduler(max_events_per_tick=10_000)
scheduler.schedule("sample", 0, "active")
event = scheduler.pop_next()
assert event is not None and event.event_id == "sample"
trace = scheduler.trace_bytes()
```

The scheduler accepts nonempty UTF-8-encodable event IDs and exact
nonnegative integer ticks, and orders events by
tick, delta, phase, and insertion sequence. Its phases are `active` and
`nonblocking-update`. It emits UTF-8 newline-delimited JSON when events
are dispatched. M2.2 connects eligible source `initial` processes to this scheduler.

OpenVAF 23.5.0 does not support Verilog-A `transition()`. AMSForge reports
the tool diagnostic and does not approximate the function. The M1.4 transient
fixture verifies a supported continuous voltage follower instead; this does
not imply `transition()` support.

## M2.2 Event-Only Time-Zero Execution

```bash
amsforge compile SOURCE --emit-ir OUTPUT
amsforge simulate SOURCE --output-dir DIR
amsforge simulate tests/runtime/fixtures/independent_initials.vams \
  --output-dir artifacts/independent-initials
```

For event-only source, `compile --emit-ir` writes canonical, source-mapped
AMS-IR schema 1.2. The event-only `simulate` form requires a new output
directory and does not accept `--testbench`. The pure-analog form above still
requires `--testbench DECK` and runs through OpenVAF/ngspice. Mixed-domain
sources fail explicitly.

M2.2 accepts portless modules with scalar integer/real variables, numeric
parameters, and independent, nonempty `initial` processes containing blocking
assignments. Supported expressions are literals, parameter/variable references,
unary `+`/`-`, and binary `+`/`-`/`*`. Each process runs once at tick zero;
assignments commit in statement order. The event run publishes exactly
`model.ir.json`, `state.json`, `events.ndjson`, `assignments.ndjson`, and
`manifest.json`. The first is validated schema 1.2 IR. `state.json` records
final declaration values and initialization flags. `events.ndjson` records
scheduler dispatches; `assignments.ndjson` records each committed value in
execution order. The manifest records source hash, AMSForge/Python versions,
scheduler limit, and available container identity. Repeated runs with the same
source produce byte-identical IR and traces. Publication is atomic and never
replaces an existing destination.

At M2.2, delay controls, `always`, edge controls, nonblocking assignments,
event conditionals/case, and mixed-domain execution were deferred. Process-order
conflicts, uninitialized reads, unsupported constructs, and numeric range
failures produce diagnostics; no result directory is published on failure.
Bridge definitions and mixed-signal runtime manifests remain later work.

## M2.3 Integer Delay Execution

```bash
amsforge simulate tests/runtime/fixtures/integer_delays.vams \
  --output-dir artifacts/integer-delays
```

Eligible event-only `initial` processes may use bare nonnegative decimal
integer `#delay` controls. Positive delays resume at a future tick;
`#0` resumes at the next delta. Delayed blocks and nested delays keep
source order. Delayed source emits AMS-IR 1.3; no-delay event source retains
schema 1.2. The five artifact names and atomic publication remain unchanged.
`state.json` records the last dispatched tick. At M2.3, `always`, edge
controls, nonblocking assignments, and mixed-domain execution were deferred.

## M2.4 Nonblocking Assignment Execution

```bash
amsforge compile tests/runtime/fixtures/nonblocking_assignments.vams \
  --emit-ir artifacts/nonblocking.ir.json
amsforge simulate tests/runtime/fixtures/nonblocking_assignments.vams \
  --output-dir artifacts/nonblocking-run
```

Eligible event-only `initial` processes may mix blocking assignments,
nonblocking assignments (`<=`), and integer delays. An NBA captures its
converted right-hand value when reached, then commits at the same tick and
delta in the `nonblocking-update` phase after active work. A `#0` continuation
runs at the next delta. Source containing an NBA emits schema 1.4; delay-only
source retains 1.3, and source with neither retains 1.2. Outputs use the same
five artifacts and atomic publication. Indexed targets, recurring `always`,
edge controls, event conditionals/case, and mixed-domain execution remain
unsupported by this event executor.

## M2.5 Event Conditional Execution

```bash
amsforge compile tests/runtime/fixtures/event_conditionals.vams \
  --emit-ir artifacts/event-conditionals.ir.json
amsforge simulate tests/runtime/fixtures/event_conditionals.vams \
  --output-dir artifacts/event-conditionals
```

Eligible event-only `initial` processes may nest `if`/`else` and integer
`case` statements around blocking/nonblocking assignments and integer delays.
Conditions support finite numeric truthiness, exact comparisons, and
short-circuit boolean operators. Case labels are signed 32-bit integer
constant expressions over integer parameters and literals. Conditional source
emits schema 1.5; other source retains schemas 1.2–1.4 as applicable. The same
five artifacts are published atomically. Recurring `always`, edge controls,
indexed targets, analog content, and mixed-domain execution remain out of
scope.

## M2.6 Recurring Delayed `always`

Compile the recurring event fixture to inspect its schema 1.6 IR, or run it
through an inclusive tick boundary:

```bash
amsforge compile tests/runtime/fixtures/recurring_always.vams \
  --emit-ir artifacts/recurring-always.ir.json
amsforge simulate tests/runtime/fixtures/recurring_always.vams \
  --until-tick 10 --output-dir artifacts/recurring-always
```

M2.6 supports plain, sensitivity-free `always` in eligible portless,
event-only modules. Every possible path through a complete body must include
a positive delay. A completed body restarts immediately; `#0` resumes at the
next delta and positive delays resume at their future tick. The inclusive
boundary processes all events, deltas, and nonblocking updates at the chosen
tick, then stops before later ticks. The existing five artifacts are
published atomically, and the manifest records `until_tick`. The host
Python integer conversion digit limit applies to the decimal CLI value when
`sys.get_int_max_str_digits()` is nonzero; longer values fail with a usage
diagnostic. Omit the flag for the existing drain-to-empty `initial` flow.
Edge-sensitive processes, indexed targets, analog content, and mixed-domain
execution remain unsupported.

## M2.7 Edge-Triggered Event Processes

Compile an edge-triggered model to inspect its schema 1.7 trigger nodes, or
simulate through a finite inclusive tick boundary:

```bash
amsforge compile tests/runtime/fixtures/edge_clock.vams \
  --emit-ir artifacts/edge-clock.ir.json
amsforge simulate tests/runtime/fixtures/edge_clock.vams \
  --until-tick 4 --output-dir artifacts/edge-clock
```

Eligible `always @(posedge integer_name)` and `always @(negedge integer_name)`
processes react to committed binary transitions. The first write of `0` or
`1` establishes a baseline; later rising and falling transitions select
their matching processes. Nonbinary watched writes fail at the assignment
span. Blocking triggers run in the current active delta; NBA triggers run in
the next delta. Pending activations coalesce, and a process rearms after its
body completes. Every `always`, including an edge-controlled one, requires
`--until-tick`; the existing five artifacts remain deterministic and publish
atomically. Edge processes may omit positive delays; plain `always` retains
the M2.6 delay-path rule. Four-state values, multiple sensitivity terms,
`reg`/`logic`/`wire`, indexed state, analog content, and mixed-domain
execution are not supported.

## M3.1 Co-Simulation Runtime Foundation

M3.1 adds backend-neutral Python APIs for resumable event sessions, exact
rational physical time, explicit A2D/D2A binding tables, and a synchronization
coordinator. The coordinator stops at the earliest event or analog crossing,
commits A2D values, drains DES work, applies final D2A values, and reevaluates
the analog adapter at the same time. Event-time grouping tolerance is
independent from analog solver and waveform tolerances and defaults to zero.
Same-time and DES dispatch limits produce bounded diagnostics.
Tolerance-grouped active events keep M2 phase behavior: zero-delay work, NBA
commits, and their edge activations inherit the parent's nominal ordering
bucket; NBA edge activations run in the next delta. Positive delays start from
effective execution time. An adapter cannot report a same-time arrival
without changing an A2D value.

The foundation is exercised with a deterministic test analog adapter inside
the pinned `amsforge-ci` container using both Docker and Podman. It does not
provide real ngspice stop/resume or crossing accuracy, source-level bridge
syntax, mixed-domain AMS-IR, or a mixed-domain CLI. Those capabilities and
physical mixed-signal acceptance remained subsequent v0.3 work at M3.1.

## M3.2 ngspice Shared-Library Adapter

M3.2 connects the existing backend-neutral synchronization protocol to the
ngspice shared library through a backend-specific analog adapter. Programmatic
A2D and D2A bindings run a capacitor-state RC feedback fixture with exact
rational DES time, sample-based Schmitt crossings, and ideal updates to
explicit external sources. The pinned ngspice-44.2 library is checked for its
required ABI symbols and recorded with a SHA-256 digest by `amsforge env`.
Docker and Podman acceptance runs reproduce the bridge, event, assignment,
and state artifacts byte-for-byte.

M3.2 was a programmatic checkpoint without mixed-domain AMS-IR or CLI.
M3.3 added explicit source/configuration compilation and execution. ADR-012
assigned full CDR and correlation to v0.4; the later
[final MVP record](docs/acceptance/v04-mvp.md) establishes that acceptance.

## MVP Definition

The MVP is complete when AMSForge can parse the defined v0.1 subset,
produce AMS-IR, lower the supported analog and event constructs, run the
analog CDR benchmark through the OSS execution path, and produce
automated correlation metrics against stored reference data.

See `docs/PRD.md` and `AGENTS.md` before implementation.

## License

AMSForge is licensed under the [Apache License, Version 2.0](LICENSE).
See the [NOTICE](NOTICE) file for copyright attribution. The downstream tool patches carry
upstream terms: GPL-3.0 for the [OpenVAF patches](docker/openvaf/NOTICE.md) and Modified BSD for
the upstream parts of the [ngspice patches](docker/ngspice/NOTICE.md).

## M3.3 Mixed-Domain CLI

M3.3 connects explicit bridge configuration and source-defined analog/event
behavior through AMS-IR schema 1.8 and the production CLI. For inputs, output
artifacts, and numerical restrictions, see
[Mixed-Signal Configuration](docs/MIXED_SIGNAL_CONFIGURATION.md).
Mixed execution loads OpenVAF models into the pinned ngspice-44.2 shared
library through its `osdi` command. Physical acceptance passed under both Docker and Podman; see
[Acceptance Evidence](docs/acceptance/m3-3.md).
This was the M3 synchronization checkpoint. Subsequent CDR execution and
correlation acceptance are recorded in the
[final MVP record](docs/acceptance/v04-mvp.md).

## CDR Verification and Reporting

The public verification commands consume a saved, completed run of the frozen
noise-free 4096 UI CDR and its independent reference bundle:

```sh
amsforge verify artifacts/cdr-run --reference benchmarks/cdr --output-dir artifacts/cdr-verification
amsforge report artifacts/cdr-verification
amsforge report artifacts/cdr-verification --format markdown --output artifacts/cdr-report.md
```

CDR observation runs now retain original project, source, bridge, testbench,
and optional numerical-policy input bytes under `inputs/`, with a manifest
hash inventory. Verification checks those saved bytes, the source-mapped IR,
observation hashes, required execution provenance, and the frozen reference.
Older runs without this evidence must be regenerated. Original checkout paths
are not reread, and verification never starts OpenVAF or ngspice. An installed
verifier needs its source revision in `AMSFORGE_REVISION`; a source checkout
can derive that identity from its own Git repository.

`verify` publishes schema 1.1 `verification.json` in a new directory. It
returns 0 when all six metric families pass, 1 for a measured numerical
failure (with a complete result), and 2 for invalid/unverifiable input or a
processing/publication error (without a published result). `report` renders
that saved result independently (including legacy schema 1.0), defaults to
text on stdout, and returns 0
even when displaying a numerical failure; rendering errors return 2. Output
directories and explicit report files must be new and are published atomically.

The six families are acquisition, steady frequency, peak/bias phase error,
the full Vctrl grid, per-window UP/DN activity, and postlock recovered bits.
The frozen numerical policy is unchanged. Every Vctrl sample must meet both
the absolute/relative comparison rule and the 1 mV absolute engineering cap.
Missing observations are errors; unavailable postlock measurements in an
unlocked run cannot pass. Identical saved input and verifier identity produce
identical JSON and reports. Detailed checks, units, limits, reasons, and
separate execution/verifier provenance are retained in the result. Hashes
record consistency rather than signed authenticity.

The initial physical correlation exposed timing and reference-phase defects.
The repaired implementation now passes repeated nominal and refined CDR
qualification on Docker and Podman with the original frozen limits. See the
[repair and acceptance record](docs/acceptance/cdr-clock-crossing.md) and the
[initial diagnostic record](docs/acceptance/cdr-correlation.md).
Explicit project precision is available with `simulate --solver-profile FILE`.
Nominal and halved-tolerance profiles are in `benchmarks/cdr/execution/`; units,
strict input scope, native readback, and saved artifacts are described in
[the configuration guide](docs/MIXED_SIGNAL_CONFIGURATION.md). The first
explicit-profile attempt is retained as historical failure evidence; see
[the solver precision record](docs/acceptance/cdr-solver-precision.md). The
accepted repaired profile and its precision gate are recorded in
[the final CDR qualification](docs/acceptance/cdr-clock-crossing.md).

This verification profile covers only the frozen nominal CDR. The final
Docker/Podman system gates and all ten v0.4 criteria are accepted in the
[final MVP record](docs/acceptance/v04-mvp.md), using measured physical runs
and cumulative regression evidence.

## Optional External CP-PLL Benchmark

[aporiachip/cp-pll-verilogams](https://github.com/aporiachip/cp-pll-verilogams)
is an upstream compatibility benchmark. Its original and adapted Verilog-AMS
models are not included in the current AMSForge source tree, wheel, or sdist.
CP-PLL is optional and does not gate M4.1 release qualification.

To exercise the accepted adapted, noise-free checkpoint, provide a trusted
prepared source directory and select it explicitly:

```sh
export AMSFORGE_CP_PLL_SOURCE_DIR=/absolute/path/to/prepared-cp-pll
python -m pytest tests/benchmarks/test_cp_pll_blocks.py tests/benchmarks/test_cp_pll_policy.py tests/backend/test_derivative_measurements.py -q
```

The directory must contain the recorded `upstream/` and `adapted/` models plus
`lpf_inout.vams`, matching [the frozen source inventory](benchmarks/cp_pll/external_sources.json).
An unmodified upstream clone does not contain the required adapted models.
Missing optional input skips only source-dependent tests; an invalid configured
input fails. AMSForge does not download or adapt external models automatically.
See [the benchmark instructions](benchmarks/cp_pll/README.md) for directory
layout, LPF CLI commands, and optional Docker/Podman physical checks.

AMSForge retains its independently authored capacitor probes, measurement and
reference code, testbenches, and frozen reference data. Limited standard-header
profile 1, K/p literals, and eligible voltage derivatives remain supported under
the existing deterministic subset checks. Input-port contributions remain
rejected.

Historical adapted LPF and closed-loop measurements are preserved in
[the LPF acceptance record](docs/acceptance/cp-pll-lpf-ddt.md) and
[the closed-loop acceptance record](docs/acceptance/cp-pll-adapted-closed-loop.md).
They do not establish unchanged upstream execution or noise equivalence.
Public refs still require review of historical copied models before publication.

### Explicit source projects

Project input lists exactly the source files to capture and a selected top:

```json
{"schema_version":"1.0","top":"top","sources":["blocks.vams","top.vams"]}
```

Use one positional source or `--project`, exclusively:

```sh
amsforge analyze --project design.project.json --format json
amsforge compile --project design.project.json --emit-ir model.ir.json --bridges design.bridges.json
amsforge compile --project design.project.json --backend ngspice --output-dir compiled --bridges design.bridges.json
amsforge simulate --project design.project.json --bridges design.bridges.json --testbench design.cir --until-tick 40000000000 --output-dir run
```

Mixed project compilation/execution requires explicit bridge configuration.
Analysis validates both domains without requiring execution bindings. Event-only
projects support IR emission and event execution; analog-only projects currently
support analysis and backend compilation, with project simulation rejected
explicitly. Existing single-source analog simulation remains available.

Project backend output includes canonical schema 1.10 IR, model/deck templates,
normalized bridge configuration, an origin/name/port map, and a `compiled`
manifest. Successful execution publishes `completed` provenance and ordered
traces atomically. Existing project destinations, including IR files, are never
replaced. Captured source hashes remain tied to the bytes originally read.

Production project runs stream event, assignment, synchronization, held sample,
selected solver voltage, and ngspice message traces with a 1024-record buffer.
Mixed projects run in a supervised Linux worker process. The bridge wall timeout
covers input capture, compilation, simulation, validation, and atomic publication.
The parent reserves up to five seconds for termination and publication. A failed
or timed-out worker leaves no published result. Completed manifests record the
verified ngspice single-thread policy and combined parent/worker resource peaks.
Event-only projects and the legacy single-source mixed command retain their
existing execution paths.
The Python reference runtime API continues returning in-memory traces. Complete
messages are streamed while recent shared-library diagnostics are bounded.
`--numerical-policy JSON` optionally records the exact policy input hash for
project compilation/execution; it does not override deck or runtime settings.

## Restricted source cross events

Project workflows support `@(cross(V(node)-threshold, direction))` in a direct
analog block. Direction is a constant integer `-1`, `0`, or `1`; threshold is a
finite constant expression. Immediate blocking scalar assignments, blocks,
`if`, and `case` execute in the deterministic event runtime. OpenVAF receives
only the continuous equations. Explicit configuration 1.1 binds each canonical
source node to a proven ngspice model voltage output.

Use `simulate --project ... --bridges ... --testbench ... --until-tick ...`,
then `verify RUN --source-cross --output-dir REPORT` to audit captured input,
accepted observations, source notifications, runtime replay, and capability
evidence. This audit does not re-solve the analog model or establish reference
correlation. The legacy single-source execution route remains unsupported.
See [the source cross checkpoint](docs/acceptance/source-cross-events.md) and
[language boundaries](docs/VERILOG_AMS_SUBSET.md#schema-112-restricted-source-cross-events).
The M5.1 direct ADC/DAC/DFF no-go findings remain applicable.

## Rust execution backends

ADR-030 adopted the M7.3 optional event-only Rust engine. ADR-032 adopts the M7.4
protocol-3 expansion after successful ADR-031 re-qualification in Docker and
Podman. ADR-033 makes Rust the default for event-only simulation while Python
remains the reference implementation. See
[M7.3 acceptance](docs/acceptance/m73-rust-event-core.md) and
[M7.4 acceptance](docs/acceptance/m74-rust-event-parity-adr031-20261019.md).

Event-only CLI and public simulation APIs use Rust when the engine is omitted.
Install the matching optional extension for this default, or select
`--event-engine python` for the pure Python package. Missing/incompatible Rust or
unsupported Rust inputs fail explicitly; there is no automatic fallback.
ADR-034 qualified explicit hybrid Rust/ngspice execution for supported mixed
projects, including A2D/D2A, held-real samples, source `cross` bodies and same-time
synchronization, using live protocol 4. ADR-035 introduced the standalone native
worker; ADR-036 makes it the project-mixed default. Pure analog and legacy
single-source mixed Rust execution remain unsupported. See
[Mixed qualification](docs/acceptance/rust-mixed-cosimulation-20261019.md) and
[Installation](docs/INSTALLATION.md#optional-rust-event-core).

Project-mixed execution uses `rust-native` when the backend is omitted.
For an explicit selection, use
`--cosim-backend python`, `rust-hybrid`, or `rust-native`. For example:

```sh
amsforge simulate --project design.project.json --bridges design.bridges.json \
  --testbench design.cir --until-tick 40000000000 --cosim-backend rust-native \
  --output-dir run-native
```

The selector requires a mixed project and rejects conflicting
`--event-engine` selections. `--event-engine rust` also chooses native mixed
execution; `--event-engine python` selects the frozen Python reference.
`rust-native` uses the installed `amsforge-cosim-worker`
executable (or the explicit `AMSFORGE_NATIVE_COSIM_WORKER` path) and does not
load the optional Python Rust extension. The installed source-cross, CDR and
CP-PLL checks and the completed Docker/Podman
development performance comparison support this default. Missing native workers
fail without fallback. Python and hybrid selectors are frozen reference
interfaces; new execution features target Rust native only. See the
[reference backend archive](docs/REFERENCE_BACKEND_ARCHIVE.md) for the archive tag,
compatibility policy and comparison results.

The owner accepted the development comparison for adoption; it is not an
official performance qualification. Historical failed gates remain recorded,
M7.2 remains unaccepted, and M4.1 publication gates remain pending. This worker
migration does not qualify the separate planned v0.8 XSPICE model mappings.
