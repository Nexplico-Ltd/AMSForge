# Verilog-AMS Supported Subset

**Version:** 0.1 planning baseline

Support levels: - **MVP** --- required for first CDR benchmark -
**Planned** --- intended after MVP - **Unsupported** --- must generate
diagnostics unless explicitly lowered by a future specification

## 1. Declarations

  Construct                          v0.1
  ---------------------------------- -----------------------
  module / endmodule                 MVP
  parameter real                     MVP
  parameter integer                  MVP
  real variables                     MVP
  integer variables                  MVP
  electrical nets                    MVP
  basic logic/reg-like event state   MVP
  multidimensional complex types     Unsupported initially

### Fixed-width vectors

Ports and internal signals may have one prefix range, for example
`input [4:0] bits; electrical [4:0] bits;`. After parsing, each vector is expanded
to scalars named `bits[4]` to `bits[0]`, left bound first (ADR-048).

- The type is `electrical`, or two-state `logic`, `reg`, `bit` or `wire`. States
  `x` and `z` are not modeled. Discrete ports need a project manifest and carry
  the type in the port declaration: `input logic [4:0] code;`.
- Bounds and indices are integer constants without parameters. All declarations
  of one signal have the same range.
- A vector is used one bit at a time. A whole vector may only be an instance
  connection; it binds from the left bound and both widths must be equal.
- A write to a discrete vector bit must be provably 0 or 1: a 0 or 1 literal,
  another vector bit, or `&`, `|` and `^` of these. Use `if` for a condition.
- A discrete vector may have an integer constant initializer. The right bound is
  the least significant bit.
- Instance connections are all named or all positional, in declared port order.
- One model has at most 20 electrical terminals, the limit of the locked ngspice.

Part selects, variable indices, whole-vector expressions, parameterized ranges,
unpacked arrays and indexed references to scalars are unsupported and reported.

## 2. Analog

  Construct                          v0.1
  ---------------------------------- --------------------------------------
  analog begin/end                   MVP
  V(a), V(a,b)                       MVP
  selected I() usage                 MVP/limited
  `<+` contribution                  MVP
  arithmetic expressions             MVP
  conditional expressions            MVP/limited
  transition()                       MVP
  cross()                            MVP
  timer()                            Planned unless benchmark requires it
  laplace/filter operators           Planned
  arbitrary analog event semantics   Unsupported initially

## 3. Event-Driven

  Construct                                   v0.1
  ------------------------------------------- -----------------------------
  initial                                     MVP
  always                                      MVP
  `#delay`                                    MVP
  posedge/negedge                             MVP
  blocking assignment                         MVP
  nonblocking assignment                      MVP with defined scheduling
  simple if/case                              MVP
  basic arithmetic/comparison                 MVP
  user tasks/functions                        Planned
  full SystemVerilog class/object semantics   Unsupported

## 4. Mixed-Domain

  Construct                                      v0.1
  ---------------------------------------------- -----------------------
  electrical-to-event threshold crossing         MVP
  event-to-electrical value drive                MVP
  explicit bridge configuration                  MVP
  automatic bridge inference                     Limited MVP
  arbitrary discipline/connectmodule semantics   Planned
  full discipline/nature resolution              Unsupported initially

## 5. Policy

A construct is not considered supported until: 1. syntax is parsed, 2.
semantics are defined, 3. AMS-IR representation exists, 4.
lowering/runtime behavior exists, 5. construct-level regression tests
pass, 6. documentation is updated.

Parsing alone is not support.

## M2.2 Executable Event Slice

The v0.1 column above is a planning baseline; the v0.1 through v0.4 product
sequence in `docs/PRD.md` controls delivery status. M2.2 executes portless,
event-only modules with scalar `integer` and `real` variables and scalar
numeric parameters. Parameters require constant initializers; variable
declaration initializers are deferred. At least one nonempty `initial` process
is required. Multiple `initial` processes are allowed only when no variable
has a cross-process read/write or write/write dependency.

Executable statements are blocking assignments to variables. Executable
expressions are finite numeric literals, parameter and variable references,
unary `+`/`-`, and binary `+`/`-`/`*`. Integer values use signed 32-bit range;
real values must remain finite binary64. An integer target requires an integer
expression; a real target accepts an integer or real expression. Variables
begin uninitialized, and reading one before assignment fails. All eligible
processes run once at tick zero in source order.

`#delay`, `always`, edge controls, nonblocking assignments, event `if`/`case`,
logic/reg/wire declarations, ports, electrical or analog content, and
mixed-domain execution are not executable in M2.2. Recognized deferred forms
and unsupported expressions fail with a source-located diagnostic when event
IR or simulation is requested.

## M2.3 Executable Integer Delays

M2.3 adds bare nonnegative decimal integer `#delay` controls to eligible
event-only `initial` processes. `#0` resumes in the next delta of the
current tick; positive `#N` resumes at tick `current_tick + N`, delta
zero. Delayed assignments and `begin`/`end` blocks may contain multiple
assignments and nested delays in source order. A delay literal represents
scheduler ticks directly, with no timescale conversion or 32-bit limit.

Negative, signed, real, parenthesized, parameter, and arithmetic delay
forms are invalid. Empty delayed bodies and unsupported nested statements
fail explicitly. Cross-process conflicts cover the entire process,
regardless of delay timing. Delayed source emits schema 1.3; no-delay event
source retains schema 1.2. At M2.3, `always`, edge controls, nonblocking
assignments, event `if`/`case`, and mixed-domain execution were deferred.

## M2.4 Executable Nonblocking Assignments

M2.4 adds ordinary scalar variable nonblocking assignments (`<=`) to
eligible, portless, event-only `initial` processes. A process may mix them
with blocking assignments and supported bare integer delays in source order.
The right-hand expression uses the M2.2 numeric subset and is evaluated and
converted when the statement is reached. Its captured value commits at the
same tick and delta in the `nonblocking-update` phase after active work.
Multiple NBA updates commit in scheduler insertion order. A blocking read
before commit sees the previous value; a `#0` continuation runs at the next
delta and sees committed updates. The whole-process cross-process conflict
check includes NBA targets and right-hand references.

Indexed targets, non-scalar state, recurring `always`, edge controls, event
`if`/`case`, ports, analog content, and mixed-domain execution are not
supported in this slice. Unsupported forms fail with source-located
diagnostics. Source containing any NBA emits schema 1.4. Delay-only source
retains schema 1.3, and source without either retains schema 1.2.

## M2.5 Executable Event Conditionals

M2.5 adds nested event `if`/`else` and integer `case` statements to eligible,
portless, event-only `initial` processes. A condition accepts finite integer
or real truthiness and boolean results from exact numeric comparisons. Logical
`!`, `&&`, and `||` accept numeric or boolean operands; conjunction and
disjunction short-circuit. Assignment expressions remain limited to the M2.2
arithmetic subset.

A case selector must be integer. Labels are signed 32-bit integer constant
expressions composed of integer literals, integer parameters, unary `+`/`-`,
and binary `+`/`-`/`*`. Labels cannot reference mutable variables. Matching is
exact, source ordered, and has no fallthrough. A default may occur anywhere;
only one is allowed. Duplicate evaluated labels are diagnosed before any
process dispatch.

Branches may contain blocking and nonblocking assignments, supported bare
integer delays, explicit null statements, and nested conditionals. Only the
selected branch executes, while process-order conflict analysis conservatively
includes all branches. Conditional source emits AMS-IR 1.5; source without
conditionals retains schema 1.2, 1.3, or 1.4 as applicable. Recurring
`always`, edge controls, indexed targets, analog content, and mixed-domain
execution remain unsupported.

## M2.6 Executable Recurring `always`

M2.6 supports a plain `always` process without an event control in an
otherwise eligible portless, event-only module. The body may use supported
M2.5 scalar declarations, numeric expressions, blocking and nonblocking
assignments, bare integer delays, and nested `if`/`case`. It starts at tick
zero alongside `initial` processes in source order. When the body completes,
it starts again immediately in the same active dispatch. Blocking writes
take effect when reached; nonblocking writes commit in the existing update
phase. A positive `#N` resumes at tick `current_tick + N`, delta zero, and
`#0` resumes in the next delta.

Every possible path through one full body must contain a positive delay.
The proof is conservative: each conditional arm is considered, a missing
`else` is an empty path, and a `case` without `default` has an unmatched
empty path. A positive delay already encountered on a sequential path
satisfies the proof; `#0` does not. The analyzer does not infer that a branch
is unreachable from current values or parameters. Ineligible paths fail
with a source-located diagnostic. The IR validator repeats the proof.

`amsforge simulate` requires `--until-tick N` when the event module contains
an `always` process. N is an exact nonnegative decimal integer and the limit
is inclusive: every event, delta, and nonblocking update at tick N is
processed before the executor stops ahead of later ticks. `state.json`
continues to report the last dispatched tick, which may be below N. This
option is for event-only simulation; compilation does not need a boundary.
Edge-sensitive or signal-sensitive `always`, ports, indexed targets, analog
content, and mixed-domain execution remain unsupported.

## M2.7 Edge-Triggered Event Processes

M2.7 adds exactly one edge term to an `always` control:
`always @(posedge name)` or `always @(negedge name)`. `name` must resolve to a
scalar `integer` variable declared in the same portless event-only module.
The event body may use the supported M2.6 assignments, literal integer
delays, and nested conditionals. An edge-controlled process must contain an
assignment but does not need a positive delay; after its body completes it
waits for another matching edge. A plain sensitivity-free `always` still
requires a positive delay on every possible complete-body path.

The watched variable begins uninitialized. Its first committed assignment
of `0` or `1` establishes a baseline and triggers nothing. Later committed
`0 -> 1` transitions trigger `posedge`; `1 -> 0` transitions trigger
`negedge`. Repeated writes of the same value do not trigger. Any committed
write of a value other than `0` or `1`, including an NBA commit, fails at the
assignment source span. This is a binary policy, not four-state Verilog
semantics.

Blocking writes schedule matching processes in the current active tick and
delta. NBA commits schedule matching active work in the next delta. Multiple
edges coalesce while a process is queued; edges while a process is running or
suspended at a delay are ignored. Completion rearms the process. A queued
process reads current state when dispatched. Event-only simulation requires
the existing inclusive `--until-tick N` for every `always`, including an
edge-controlled one; all work at tick N is drained before stopping.

Eligible edge-controlled source emits AMS-IR 1.7. Other source retains the
lowest compatible existing schema. Only one process may write each mutable
variable in schema 1.7; other processes may read it, including as a trigger.
The edge process may not write its own watched variable. `reg`, `logic`, and
`wire` declarations, multiple or mixed sensitivity terms, bare
signal-change controls, four-state values, indexed state, ports, analog
content, and mixed-domain execution remain unsupported and fail explicitly.

## M3.3 Mixed-Domain Executable Subset

With explicit `--bridges` JSON, one module may combine existing supported
analog contributions/conditionals with scalar event processes. Electrical ports
remain analog-only. Numeric parameters may be shared; mutable event variables
cannot be read by analog expressions, and event expressions cannot use analog
probes. A2D exclusively owns binary integer targets; D2A maps numeric state to
ideal explicit external sources. No new source bridge syntax, automatic bridge
inference, four-state state, or transition profile is introduced.
See MIXED_SIGNAL_CONFIGURATION.md for strict configuration and backend limits.

## Limited Standard Header Profile

Top-level quoted includes of `disciplines.vams` and `constants.vams` select
AMSForge built-in header profile version 1. This supplies the existing
electrical/V/I subset; constants macros remain unsupported. These reserved
names never search the filesystem or import user definitions. Other includes,
module-local directives, macros, and conditional compilation fail explicitly.
Preparation preserves original source offsets and line/column positions;
simulation hashes the original input. This is not a general preprocessor.

## LPF Engineering Numeric Suffixes

Unsigned decimal mantissas may use `K` (1e3) or `p` (1e-12), producing
finite binary64 real literals. Unary signs preserve their ordinary meaning.
Suffix spans include the original spelling. Exponent-plus-suffix forms and
other suffixes are unsupported. Overflow and nonzero underflow fail with
source-located diagnostics. Scaled reals do not become integer parameters
or integer scheduler delays.

## Restricted Time-Derivative Compilation

`ddt(V(node))` and `ddt(V(a,b))` are supported in unconditional analog
current contributions with finite constant scaling and sums/differences, in
pure-analog modules and in the analog partition of mixed-signal modules.
Compilation preserves them in the IR and emitted Verilog-A. Other derivative
operands/contexts, including event processes, nested/nonlinear/dynamic
derivative expressions, and parameter initializers are rejected.

## Current Loads on Electrical Inputs

An electrical `input` port may be the target of a current contribution, for
example `I(bias, gnd) <+ V(bias, gnd) / 1000.0;`. The port stays an input in
AMS-IR, project binding and emitted Verilog-A. AMSForge does not prove that the
load is passive. A voltage contribution whose target names an input port is
rejected, because it would drive the input.

A loaded input is not a contribution-free model input. It can be recorded by a
probe plan only when its state is derivative-backed, and it cannot be the node
of an `ideal_source` observation.

## Explicit Project Parsing Checkpoint

The Python project reader accepts version 1.0 JSON with exactly schema_version,
top, and an ordered nonempty sources array. Source paths are relative to the
manifest directory; absolute paths, traversal, symlink escapes, duplicate
resolved paths, nonregular files, and invalid UTF-8 fail with manifest context.
Original bytes and SHA-256 hashes are captured once for later compilation.

parse_compilation_unit recognizes multiple modules and named scalar instances,
including named numeric parameter overrides, preserving original source spans.
Positional connections/overrides, instance arrays, and generate blocks fail.
This checkpoint provides parsing only; it does not claim project elaboration,
CLI support, or executable hierarchy. Legacy single-source analysis reports
instances as unsupported until the explicit project elaboration path is used.
Binary addition/subtraction is recognized even without separating spaces;
existing signed-literal parsing and original positions remain intact.

## Schema 1.10 Computed Event Timing

Project IR supports typed event division and `$ceil(numeric_expression)`.
Integer division truncates toward zero without a float round trip; real
division requires a finite result. Ceiling returns a checked signed 32-bit
integer. Division by zero, non-finite results, overflow, and uninitialized
reads fail at the expression span. These operators are not added to legacy
event-schema eligibility merely because the numeric evaluator implements them.

A computed `#expression` evaluates a nonnegative integer tick count when the
control is reached. A later state or external-input change never reschedules
a pending continuation. Zero ticks resume in the next delta. Literal delay
compatibility, including arbitrary nonnegative literal tick values, remains.
Dynamic plain always loops require positive elapsed time on each completed
iteration; a zero-time iteration fails rather than spinning. Legacy schemas
retain their existing conservative static delay-path checks.

The adapted VCO nominal expression `$ceil(0.5/frequency/1e-15)` evaluates to
50000 ticks at 10 GHz. Chained arithmetic retains every operand and ordinary
left association; missing operator tokens are not inferred from operand count.
Project CLI and closed-loop acceptance remain subsequent work.

### Project event controls and captured updates

AMS-IR 1.10 project input supports scalar integer trigger lists containing
`posedge`, `negedge`, and plain change terms, for example `@(a or posedge b)`.
Duplicate terms, nonscalar/noninteger operands, and nonbinary watched values
fail explicitly. Constant numeric variable initializers may reference only
parameters. Mutable state still has exactly one process writer.

`target <= #(integer_expression) value;` is a captured transport update. It
captures the RHS and delay when reached and does not wait. Blocking delayed
assignments and indexed targets remain unsupported. A negative or invalid
computed delay fails at its expression span. These additions require project
IR schema 1.10; legacy source entry points do not acquire them implicitly.

## Schema 1.11 CDR/VCO Analog State

The M4 CDR/VCO path supports a narrow analog-state form:

```verilog
real phase;
analog begin
  phase = idtmod(frequency_expression, 0.6, 1.0);
end
```

The assignment target must be a local real scalar. The assignment is blocking,
has no delay, and may not be indexed. `idtmod` is analog-only, takes exactly
three operands, and returns real. Its initial phase and modulus operands must be
finite numeric literals, with a strictly positive modulus. The frequency
operand may be a supported numeric analog expression, including voltage probes.
Nested `idtmod` is rejected.

Under ADR-020, the ngspice backend preserves `idtmod` in IR and emits one
zero-origin analog integral per operation, `u=c+idt(f,0.0)`, followed by
`u-m*floor(u/m)`. Generated-state origins and strategy
`zero-origin-integral-modulo-v1` appear in project artifacts and manifests.
Integral assignments under unreduced conditionals fail with source-located
diagnostics. General source `idt` and `floor` remain unsupported. Physical
qualification covers the finite CDR scenario; unrestricted long-duration
floating-point accuracy is not claimed. Unsupported procedural analog forms
continue to fail with source-located diagnostics.

Project schema 1.11 also supports signed 32-bit integer `&`, `|`, `^`, `<<`,
and `>>` for the frozen PRBS. Shift counts must be in [0, 31]; overflowing
results fail at their expression spans. Right shift of a negative integer is
arithmetic. Real operands and legacy schema use are rejected.

Under ADR-019, two opposite edge processes on one canonical binary clock may
write a shared local scalar only with blocking writes before any possible
path delay. Additional writers, same-edge writers, different clocks, NBAs,
and delayed shared writes remain rejected. Multiple hierarchy output drivers
remain unsupported.


Backend integral conditioning additionally records
`constant-frequency-split-integral-modulo-v2` for an additive integrand with
exactly one proven time-invariant component. That component uses generated
`$abstime`; the remaining component keeps one zero-origin native integral.
The source `idtmod` subset and IR do not change. Source `$abstime`, native `idt`,
and generated `floor` remain subject to the existing unsupported-subset checks.
Legacy `zero-origin-integral-modulo-v1` artifacts remain readable.

## Schema 1.12 Restricted Source Cross Events

Supported project syntax is a direct analog-block event
`@(cross(V(node)-threshold, direction)) statement`. `V` has one electrical
reference; threshold is a finite constant expression, including immutable
parameters; direction is exactly a constant integer `-1`, `0`, or `1`. Exactly
two cross arguments are required. Bodies allow immediate blocking scalar
integer/real writes, numeric expressions, blocks, `if`, and `case`.

Owned state has one cross-body writer and typed zero default or a constant
initializer. Digital processes may read it. Ordinary digital writers and
continuous analog reads/writes are refused. Feedback requires an explicit D2A
bridge. Probes/operators in bodies, contributions, nested events, delays,
nonblocking writes, waits, unions, loops, indexed writes, dynamic thresholds,
two-node voltage probes, and extra/omitted cross arguments are refused with
source context. Unsupported constructs are never approximated.

Initialization at accepted time zero only establishes a baseline. Last strict
sign persists through zero. Initial-zero departure establishes a side; a touch
and return does not fire; opposite departure after a zero plateau fires once.
Direction filtering occurs after history updates. Duplicate accepted observations
are idempotent. See [the protocol](COSIM_PROTOCOL.md#source-cross-arrivals).
