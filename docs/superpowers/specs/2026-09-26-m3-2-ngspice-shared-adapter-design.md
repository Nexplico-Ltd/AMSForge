# M3.2 ngspice Shared-Library Co-Simulation Adapter

**Status:** Draft for review  
**Milestone:** M3.2, v0.3 Mixed-Signal Co-Simulation

## Goal

Implement the first real analog solver adapter for the M3.1 co-simulation
runtime. A Python `CosimCoordinator` will drive a pinned ngspice shared
library through the existing `AnalogAdapter` contract and explicit
programmatic A2D/D2A bindings. A small RC feedback example will demonstrate
analog threshold crossing, DES reaction, D2A source update, and resumed
analog execution.

M3.2 is an implementation checkpoint toward the v0.3 exit criteria. It does
not by itself claim complete Verilog-AMS mixed-domain execution or analog
CDR acceptance.

## Accepted Design Decisions

1. Use ngspice's shared-library API in the same pinned container as the DES
   and coordinator. Do not use repeated batch runs or a separately
   orchestrated ngspice child process for the first implementation.
2. Keep the M3.1 `CosimCoordinator`, `AnalogAdapter`, and generic binding
   types backend-neutral. Put ngspice library loading, callbacks, source
   control, and ngspice-specific diagnostics under the ngspice backend.
3. Supply all bridge declarations programmatically. M3.2 adds no source
   bridge syntax, mixed-domain AMS-IR, or mixed-domain CLI.
4. The first acceptance model is a small closed-loop RC fixture, not the
   complete CDR benchmark.
5. D2A updates are ideal instantaneous changes to an explicitly configured
   external voltage or current source. Slew and transition-time behavior is
   deferred.
6. Missing or incompatible shared-library support is a clear error. The
   adapter must not silently substitute a test adapter.

## Components and Boundaries

### Generic co-simulation runtime

The coordinator remains responsible for choosing the earliest known DES or
analog boundary, committing A2D notifications, draining DES phases, batching
final D2A values, iterating at the same physical time, and enforcing the
existing dispatch and same-time iteration bounds.

`AnalogAdapter` remains the only runtime interface between the coordinator
and an analog implementation. The deterministic test adapter remains
available for backend-neutral runtime tests.

### ngspice adapter

Add an ngspice-specific adapter and a small shared-library wrapper under
`src/amsforge/backends/ngspice/`. The adapter owns one ngspice library
instance and one finite transient run. Its constructor receives a user
SPICE deck and ngspice-specific A2D observation settings. Existing
`A2DBinding` and `D2ABinding` objects connect bridge identifiers and DES
symbols to those backend settings and to configured external source
channels.

The wrapper owns `ctypes` declarations, callback lifetimes, ngspice command
invocation, library identity, and captured stdout/stderr diagnostics. Callback
functions copy transient time and configured vector values into adapter-owned
records. They do not execute DES work or call back into the coordinator.
The transient runs in ngspice's background thread so wall-clock timeout and
controlled halt remain possible. Control, update, and resume operations
happen through the adapter's synchronous methods after ngspice reaches a
configured stop boundary; callback records and status are transferred across
the thread boundary with explicit synchronization.

The ngspice adapter may require the supplied deck to expose observed node
vectors and to use ngspice `EXTERNAL` voltage or current sources for D2A
channels. Invalid/missing channels, unsupported analyses, and incompatible
library APIs fail before a successful `CosimRun` is returned.

## Bridge and Synchronization Semantics

### A2D configuration

Each A2D binding has corresponding backend configuration containing an
observed analog node, a finite voltage threshold, a finite nonnegative
hysteresis width, and an edge direction (`rising`, `falling`, or `both`).
The digital output remains binary `0`/`1`, matching the M3.1 and M2.7
contracts.

The high trip point is `threshold + hysteresis / 2`; the low trip point is
`threshold - hysteresis / 2`. Initialization establishes a baseline at
physical time zero: a sample at or above the center threshold maps to `1`,
and a sample below it maps to `0`. Thereafter, the Schmitt state changes to
`1` at or above the high trip point and to `0` at or below the low trip
point. Crossings in a disabled direction update the internal analog-side
Schmitt state but do not emit an A2D notification. With zero hysteresis, the
center threshold is used in both directions.

The backend-specific configuration is immutable for a run. The adapter
validates that every configured A2D observation has exactly one matching
generic A2D binding and that there are no unused or duplicate bridge
identifiers.

### D2A configuration

Each D2A binding's existing finite numeric value map is applied to its
configured ngspice external source. One channel owns one source. Updates are
batched by the coordinator and applied in stable binding order at the
current synchronization time. Source values are held until a later update.
No slew, delay, or analog transfer-function mapping is implied.

### Time advancement and crossings

`initialize` loads and validates the deck, starts transient analysis, and
returns the time-zero A2D baseline for every configured bridge.

`advance(limit)` installs the next DES/horizon time as a time breakpoint and
the currently armed A2D threshold conditions, then resumes the same ngspice
transient state. It returns at the earliest breakpoint or crossing and
never past `limit`. `apply_updates(time, updates)` changes the configured
external source callback values while the solver is stopped at `time`.
`reevaluate(time)` reports any A2D changes observed from same-time solver
reevaluation and must preserve the M3.1 same-time adapter contract. The M3.2
RC fixture uses capacitor state so an ideal D2A step changes the derivative,
not the capacitor voltage at the update instant; for this supported fixture,
reevaluation returns the current-time observation without advancing physical
time. Circuits with direct algebraic feedthrough from a D2A source to an A2D
observation, which require a new same-time analog solve, are outside M3.2 and
must fail explicitly rather than advancing past the boundary to simulate
reevaluation.

An A2D crossing time is the first accepted ngspice transient point that
satisfies the applicable inequality. It is not an analytically interpolated
continuous crossing. The configured maximum transient step bounds the
time-resolution interval; the adapter records it as a numerical-resolution
setting, separate from M3.1 event-time equality tolerance, ngspice solver
tolerances, and waveform comparison tolerance. Equality-only voltage
breakpoints are not used. The supported fixture must not have multiple
opposite-direction threshold crossings within one configured maximum step;
the user is responsible for selecting a sufficiently small maximum step for
the circuit's signal bandwidth. Narrow pulses that begin and end between
accepted ngspice points are outside this checkpoint's guaranteed behavior.

ngspice callback times arrive as IEEE-754 binary64 values. Convert each
finite callback value to its exact binary rational representation for the
existing Fraction-based coordinator and traces. This preserves the returned
solver value deterministically; it does not imply greater physical
accuracy.

## Failure Behavior

The adapter returns a `CosimError` with physical time and relevant bridge
identifiers when available for:

- unavailable shared library, missing required API symbols, or initialization
  failure;
- invalid deck, failed transient analysis, or missing required vectors;
- invalid/non-finite callback data, time moving backward, or a stop beyond
  the requested boundary;
- invalid threshold/source configuration or D2A values without a mapping;
- callback, controlled-exit, or solver convergence failure;
- configured wall-clock timeout; and
- same-time feedback that reaches the existing iteration limit.

On a terminal error the adapter stops accepting updates, halts/cleans up the
ngspice session where the API permits, and does not publish success
artifacts. There is no fallback to the deterministic test adapter.

## Acceptance Example and Tests

The committed RC fixture will start from a known analog state. Its A2D
crossing triggers an eligible schema 1.7 event process. The DES changes a
mapped integer state; D2A maps that state to an external source value that
reverses or otherwise changes the RC trajectory. The run demonstrates at
least one real A2D crossing and one D2A update before reaching a finite
inclusive horizon.

Tests will cover:

- ngspice wrapper ABI setup, callback lifetime, status/error capture, and
  controlled shutdown using a fake shared-library boundary;
- adapter configuration validation, A2D baseline and hysteresis state,
  crossing direction, maximum-step configuration, D2A mapping, and boundary
  behavior;
- actual RC feedback through ngspice and the existing `CosimCoordinator`;
- explicit failure for missing library support, malformed decks, missing
  vectors, non-finite data, solver errors, and wall-clock timeout; and
- deterministic repeated integration runs in the pinned headless image.

The integration acceptance must run twice through both Docker and Podman on
a clean committed revision with `/workspace` read-only, `/artifacts` writable,
and a bounded writable `/tmp`. Compare byte-identical synchronization,
event, and assignment traces plus final DES state. Record ngspice executable
and shared-library identities, image identity, launcher, revision, deck and
configuration hashes, and test outputs. A skipped launcher is not acceptance
evidence.

## Scope Exclusions

M3.2 does not add source bridge syntax, mixed-domain AMS-IR, mixed-domain CLI,
custom multi-bit A2D encodings, D2A rise/fall transition profiles, arbitrary
external source forms, multiple ngspice instances, multi-kernel execution,
full CDR execution, or a claim of analog accuracy beyond the documented
ngspice configuration and maximum-step resolution.

## Documentation and Implementation Plan Handoff

After this design is approved, the implementation plan should cover the
ngspice adapter and wrapper, construct-level and integration tests, the RC
fixture, pinned container capability/provenance, and updates to the roadmap,
co-simulation protocol, README, PRD, and architecture documentation where
their public or architectural contracts change.
