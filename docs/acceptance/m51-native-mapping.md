# M5.1 Native XSPICE Mapping Inventory

This inventory describes the initial built-in-model investigation. It does
not expand the compiler's supported source subset. Native mappings are not
qualified by model availability or a passing endpoint sample.

The implementation exposes `qualified_mappings()` as an empty set and rejects
native source execution. Its state-change probes cannot prove exact source
assignment multiplicity, nullable initialization, or active/NBA/delta ordering.
The final physical evidence and go/no-go decision are recorded separately in
[m51-native-feasibility.md](m51-native-feasibility.md).

## Authoritative inputs

- `AMS_IR_SPEC.md`, schemas 1.7, 1.8, 1.10 and 1.11, including implemented
  computed timing, trigger lists and delayed updates.
- `COSIM_PROTOCOL.md`, exact rational time, same-time ordering, sampled arrivals,
  source-before-clock policy, native discontinuity and model-output crossing.
- `MIXED_SIGNAL_CONFIGURATION.md`, explicit bridge and endpoint configuration.
- `VERILOG_AMS_SUBSET.md`, executable source constructs rather than recognition.
- `DECISIONS.md`, especially ADR-005, ADR-010, ADR-013, ADR-022, ADR-023 and ADR-026.
- User-supplied ngspice 47 manual Sections 8.2-8.7, 9 and 10. Current experiments
  execute locked 44.2; manual descriptions alone are not implementation evidence.

## Inventory

Classification here is for the initial native backend, not ordinary AMSForge.
Conditional means a plausible built-in candidate with unmet obligations; it
still receives an explicit rejection. Unsupported means no admitted deterministic
mapping exists for this experiment. No row is Supported.

| Source/IR behavior | Built-in candidate | Classification | Unmet obligation / evidence boundary |
| --- | --- | --- | --- |
| Electrical ports, numeric parameters, contributions | Existing OpenVAF/OSDI | Conditional composition | Existing analog lowering remains available; it does not qualify native event composition. |
| Analog arithmetic, conditionals and local assignments | OSDI; selected arithmetic models in 8.2 | Conditional composition | Reuse existing OSDI; no arbitrary analog equation substitution. |
| Restricted `ddt` | Existing OSDI lowering | Conditional composition | Existing derivative grammar and state remain authoritative. |
| `idtmod` | Existing conditioned integral/modulo lowering | Outside initial workload | Existing backend strategy remains unchanged; no `d_osc` replacement. |
| A2D initialization at center threshold | `adc_bridge` | Unsupported direct mapping | Existing rule is 1 for sample >= center; `adc_equal` observes native 0 at 0.9 V. |
| A2D hysteresis, both edges | `adc_bridge` | Unsupported direct mapping | Initial band gives 0 instead of 1; high history loses 1 in the band. Normal threshold ordering yields U. |
| A2D rising/falling direction filter | ADC plus digital logic | Unsupported | Disabled edge must still update private comparator state without notifying DES; no qualified native notification state. |
| A2D first accepted crossing time | `adc_bridge` | Unsupported | Native-double node times are available, but output delay and trial/accepted-sample equivalence remain unqualified. |
| Model-output 0.1 fs pre-accept bracket | ADC plus existing native monitor | Outside initial workload | Existing monitor capability does not automatically qualify ADC event timestamps. |
| Ideal binary voltage D2A, including inverted/negative maps | `dac_bridge` | Conditional, unqualified | Constant -1.8 V samples pass `dac_negative`; transition history, operating point, polarity and loading remain unqualified. |
| Ideal binary current D2A | `dac_bridge` current port | Conditional, unqualified | `%i[out]` port is available; terminal polarity and source-map equivalence remain unqualified. |
| General numeric D2A lookup map | No admitted model | Unsupported | Binary/U DAC is not arbitrary integer/real discrete lookup semantics. |
| A2D-to-D2A RC feedback | ADC/DAC composition | Unsupported initial mapping | ADC mismatch blocks composition; capacitor history, same-time batches, bounds and cross-backend waveform policy remain unqualified. |
| Integer mutable state, uninitialized until assignment | Binary digital state | Unsupported | Binary zero and U are not AMSForge's nullable integer state. |
| Constant declaration initializer | DFF `ic`, digital source | Unsupported | Must preserve pre-dispatch baseline and source provenance; defaults are not proof. |
| `initial` process and ordered blocking assignment | Digital source or state model | Unsupported | Procedural source order, assignment records and ownership are not established. |
| Single `posedge` constant assignment | `d_dff` with constant data | Unsupported | Nullable startup, repeated same-value assignments and current-active ordering unproven. |
| Single `posedge` binary data capture | `d_dff` | Unsupported | Coincident arrival policy and source assignment visibility unproven. |
| `negedge` | DFF plus inversion | Outside executable slice | Extra delta/delay and startup behavior cannot be silently introduced. |
| Queued edge coalescing / ignored-while-running legacy rule | Digital event engine | Unsupported | Native state-change scheduling does not certify process rearming/coalescing. |
| Project trigger lists and change controls | `d_state` / gate network | Unsupported | Project coalescing and next-delta reactivation differ from an assumed gate network. |
| `if` / `case` event control flow | LUT or state machine | Unsupported | General procedural read/write order and numeric state cannot be approximated by a LUT. |
| Event arithmetic, bitwise and real expressions | Selected arithmetic/LUT models | Unsupported | No deterministic validated conversion for numeric event expressions. |
| Literal positive delay / recurring `always` | `d_source`, `d_osc`, model delays | Unsupported | Process suspension, exact tick conversion and rearming need dedicated mapping. |
| `#0` delta continuation | Digital zero-delay propagation | Unsupported | Physical zero delay is not proof of AMSForge delta/phase ordering. |
| NBA update and next-delta subscribers | No admitted built-in mapping | Unsupported | Native propagation does not certify active-before-NBA semantics. |
| Captured delayed NBA / transport identity | Delay code model | Unsupported | Capture value/time immediately and preserve every unique insertion identity. |
| Computed delay and `$ceil` | No admitted mapping | Unsupported | Existing deterministic integer timing must not become approximate physical delay. |
| Sampled-real arrival snapshot | Real event node | Unsupported | Holding snapshot across same-time iterations and silent commit are unqualified. |
| Same-time final D2A batching | Native digital event engine | Unsupported | Intermediate source writes must not become additional analog excitations. |
| Source-before-clock tie policy | Native scheduler | Unsupported | No evidence of the selected data-settle-before-edge rule. |
| Nonzero event grouping tolerance | No admitted mapping | Unsupported | Cannot conflate event grouping with solver or waveform tolerances. |
| Inclusive horizon and exact rational endpoints | Native transient scheduler | Unsupported | Interior-stop characterization does not certify final-time assignment drain. |
| Zero-time bounds and diagnostics | Native event iteration limits | Unsupported | A wall timeout alone is not the configured source-located dispatch diagnostic. |
| Scalar hierarchy, specialization and aliases | Existing elaboration and source maps | Conditional composition | Revalidate existing IR; preserve origins even when refusing native execution. |
| Automatic bridges, U devices and Chapter 10 HDL routes | ngspice automatic conversion | Outside scope | Do not infer bindings or bypass source subset checks. |

## External synchronization inventory

The ordinary `CosimCoordinator` commits A2D in binding order, drains DES work,
batches D2A and reevaluates at one physical time. Requested observations can
also force arrivals. `NgspiceAnalogAdapter` and `NgspiceSharedLibrary` provide:

| Boundary | Existing call/path | Native investigation constraint |
| --- | --- | --- |
| Model loading and initialization | `osdi`, `load_deck`, initial transient pause | Setup cost remains separate from transient cost. |
| Advance to earliest boundary | `advance`, install/delete stop commands, `resume` | Native performance claims need actual reduction, not inferred absence. |
| Worker/thread control | `wait_until_stopped`, thread callbacks, foreground supervised resume | Keep thread policy and process ownership in evidence. |
| A2D/crossing observation | data callbacks, Schmitt state, optional native monitors | Native ADC state changes cannot fabricate source event ordering. |
| D2A excitation | EXTERNAL voltage/current callbacks, `apply_updates` | Final same-time excitation must match, including restoration before resume. |
| External discontinuity | `ngSpice_NotifyExternalDiscontinuity` | Preserve accepted state and integration history. |
| Solver synchronization | `ngSpice_Init_Sync` callbacks and rational stop limits | Logical synchronization calls are not OS context switches. |
| Same-time reevaluation | retained capacitor/ideal-source state and pending inputs | No direct-feedthrough expansion or implicit new semantics. |
| Command cleanup | `ngSpice_Command(NULL)` after worker completion | Memory cleanup is not state reset or a measured native speedup. |
| Output publication | bounded trace sinks, atomic no-replace rename | Failed native execution cannot publish success evidence. |

## Probe interpretation

Each saved bundle includes exact generated decks, initialization files, raw
messages, analog callback observations, per-probe hashes and a strict capability
record. Every probe runs in a new child and pauses at 3 ns inside a 4 ns deck.
The pause avoids conflating interior characterization with full-horizon behavior.
`eprint bit` supplies rounded event-time text and native binary/U state changes.
The installed 44.2 `ngGet_Evt_NodeInfo` API also supplies native-double node
history. Both are saved without inferred assignment count, source phase, delta,
or initialized flags. The pinned header and symbol checks show `ngSpice_Init_Evt`
is present and `ngSpice_Raw_Evt`/`ngSpice_Decode_Evt` are absent. The 47 manual's
newer raw callback API therefore cannot be assumed on this runtime.

Raw references for every initial candidate and the exact library/model/manual
identities are in the feasibility record. Unprobed direction filters, tie rules,
full-horizon behavior, numeric policies and same-time bounds remain explicitly
unqualified; they are not presumed equivalent after a narrow probe passes.

Model parameter acceptance is checked through failures and observed behavior.
Generic model readback is unavailable for these probes: `showmod` provided no
matching model, and `show all` crashed the older debug XSPICE library. The
ngspice 47 pre-init `ngSpice_nospinit()` route also crashed that older library.
The probe therefore supplies isolated initialization files and explicit verified
code-model paths; it does not modify the production shared wrapper.

No semantically qualified speedup may be computed from these characterization
decks, from unrelated throwaway timings, or from final voltage agreement alone.
