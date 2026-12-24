# M5.1 Native ngspice Feasibility Record

Date: 2026-10-12.

## Decision and scope

**No-go for the current direct built-in ADC/DAC/DFF candidates.** No native
source mapping is qualified. The repository investigation implements reproducible
characterization, a pure refusal boundary and explicit engine selection.
It closes the approved investigation branch; the full M5.1 prototype,
cross-backend equivalence and measurement exit criteria remain unmet.

This is not a proof that every possible network of built-in models is incapable
of equivalence. A different deterministic mapping requires a separately reviewed
design and complete source-semantic evidence. Custom models, additional patches
and a simulator upgrade were outside this investigation.

The [mapping inventory](m51-native-mapping.md) covers implemented IR constructs,
bridge policies and external synchronization boundaries. No row is Supported.

## Reproducible identity

The final physical tests ran on a clean archived code snapshot:

- Source commit: `1386c6ff81ec778c81c491007258d0f9f7ac64b8`.
- Profile: `localhost/amsforge-m51:final`, built from `docker/Dockerfile.ci`.
- Image ID on both Docker and Podman:
  `20a0c822dffd576f33650a6374cb84bd9554cfc7a7a952b562b56274caec79d1`.
- Minimal native input digest:
  `bb1d8aa52225f6bfc99583530205de3bccc3fe7b1332dfacec5afe8d855672f8`.
- Locked ngspice 44.2 upstream revision:
  `80d22fc802557f8068d83637be905e1536e1c2a4`.
- Actual library: `/opt/amsforge/tools/ngspice-storage/lib/libngspice.so.0.0.12`.
- Library SHA-256:
  `b82fee8ec4d0824f8cd33c7c233979e3d81f326c29c0e51b1a558ea3df2ddf78`.
- Installed `analog.cm` SHA-256:
  `144c3c5d92921d77fd31a02ce634d44ab0e794247a20588c503e2df991548deb`.
- Installed `digital.cm` SHA-256:
  `2280d9bc8ee04fc3383576e34ffd564efb7576f15672483a0220d936807df4d5`.
- Installed `sharedspice.h` SHA-256:
  `c20b0d4673dfa720d0d57819e20db15af46773dc85690c1e7ecbe43f040bb77a`.
- User-supplied ngspice 47 manual SHA-256:
  `6be9ad36be99dc3234dc44464cce6a38ba2e98266539dda5bae3212752e036ca`.

Configure arguments are `--prefix=/opt/amsforge/tools/ngspice-storage`,
`--with-ngshared`, `--without-x`, `--with-readline=no`, `--enable-xspice`,
`--enable-osdi`, and `--enable-klu`. Existing storage, discontinuity and crossing
sidecars were checked against the actual library before and after probing.
All six installed `.cm` files are hashed in each capability record. The profile's
minimal toolchain record was independently verified before acceptance probing.

The 47 manual Sections 8.3.1 (DAC), 8.3.2 (ADC), 8.4.12 (DFF), 8.6 (event nodes),
9 (OSDI), and 15.3 (shared API) are descriptive references. Installed 44.2
behavior and its header take precedence as experimental evidence.

## Raw evidence and repetition

Bulk evidence stays outside Git under `artifacts/m51-native/` in the implementation
worktree. These are local retained artifacts, not published release evidence:

- Docker: `final-docker/test_container_native_capabili0/docker/probe-{1,2}/`.
- Podman: `final-podman/test_container_native_capabili0/podman/probe-{1,2}/`.
- Both roots include `acceptance.json`, recording clean source state, exact native
  module hashes and actual image identity.
- RC constant and edge capture refusals are in
  `final-{launcher}/test_container_native_rejectio{0,1}/{launcher}/`.
- Separate external RC references are in
  `final-{launcher}/test_container_external_refere0/{launcher}/run-{1,2}/`.
- Test logs/XML: `final-docker.{log,xml}`, `final-podman.{log,xml}`.
- Cross-launcher summary: `physical-summary.json`, SHA-256
  `56bb576eecc0a5033718f69e2fb1d2ec6213b0e3785e15329af4ef74241926a9`.

Each capability bundle contains 15 generated `.cir` decks, raw `.log` messages,
`.json` analog samples/native-double node histories/API symbol checks, isolated
initialization files, the installed header and a strict `capability.json`.
Deck, log and result hashes are recorded per probe. The first capability bundle
has identical bytes across launchers, SHA-256
`683f1d054544f862bd55834535f9918dbe967227bf3ec0849e4aa4dca59ebc07`.
Repeated probe signatures match within each launcher; all saved native node
histories and signatures also match across launchers.

Every probe has a new child process and an explicit deadline. Characterization
pauses at 3 ns inside a 4 ns deck. This interior stop does not establish inclusive
horizon equivalence. Safe temporary model links and explicit initialization files
prevent host init files from selecting models or settings.

## Established results and blockers

The following references name files inside either final capability bundle.
A pass certifies only the stated narrow observation.

| Probe / raw files | Observation | Consequence |
| --- | --- | --- |
| `adc_available`, `dac_available`, `dff_available` | All three models load and expose event data. | Availability passes; source equivalence does not follow. |
| `adc_below`, `adc_above` | Initial 0 at 0.899 V, initial 1 at 0.901 V. | Narrow endpoint checks pass. |
| `adc_equal` | At 0.9 V with both thresholds 0.9, native state is 0. | AMSForge initializes 1 at sample >= center; direct mapping fails. |
| `adc_band_initial` | Reversed trips 0.92/0.88, initial 0.9 V gives 0. | AMSForge center initialization requires 1. |
| `adc_high_history` | High input followed by 0.9 V changes 1 to 0. | Required Schmitt retention is lost. |
| `adc_low_history` | Low history followed by 0.9 V remains 0. | One history passes; it cannot repair the high-history mismatch. |
| `adc_unknown_window` | Normal trips 0.88/0.92 at 0.9 V give U. | Native UNKNOWN is outside the binary bridge encoding. |
| `adc_delay_default`, `adc_delay_zero` | First high at 2.007 ns versus 1.007 ns with explicit zero delay. | Default propagation changes timing; explicit zero is accepted but not a full crossing qualification. |
| `dac_negative` | All captured `out` samples are exactly -1.8 V. | Constant negative map passes; ideal transition/history/loading remain unqualified. |
| `dac_current` | Explicit `%i[out]` vector port parses and runs. | Current-port availability passes; polarity and source replacement remain unqualified. |
| `dff_available` | Three periodic clock pulses yield initial 0 and one changed output 1. | State history does not establish source assignment multiplicity for repeated writes. |
| `dff_unknown_initial` | Binary/U initialization does not represent a nullable integer. | Uninitialized source state cannot be silently replaced by 0 or U. |

The raw `.cir`, `.log`, and `.json` files for each named probe are retained
together. Initial preliminary DAC results were probe errors: the callback vector
is `out`, and a current output is a vector port. Reproduction tests failed first,
then passed after correction; final evidence records both DAC probes as pass.

### Observation boundary

The installed `ngGet_Evt_NodeInfo` API was exercised and copies native-double
times and node-value strings while the library is alive. Its header record has
`dcop`, `step`, and `node_value`; `dcop` is documented there as undefined (`t.b.d.`),
so it is not treated as a source phase. No rational timestamp, initialized flag,
source assignment identity, delta or NBA phase is inferred from these fields.

`ngSpice_Init_Evt`, `ngGet_Evt_NodeInfo` and `ngSpice_AllEvtNodes` are exported.
The 47 manual's `ngSpice_Raw_Evt` and `ngSpice_Decode_Evt` are not exported by the
locked binary. Event callback presence alone does not certify source semantics;
the ordinary callback is not used to invent assignment records.

Generic model parameter readback remains unavailable. Older debug attempts at
`show all` and pre-init `ngSpice_nospinit()` crashed; `showmod` supplied no matching
model. Final probes use explicit deck settings and captured behavior, not assumed
parameter readback. No production shared-library wrapper changes were required.

Direction filtering, exact data/clock ties, source delta/NBA ordering, full-horizon
draining, zero-time dispatch bounds and full transition/feedback behavior remain
unqualified. RC has no applicable approved cross-backend waveform budget. No
numeric tolerance or golden/reference data was changed.

## Execution and performance status

Native selection revalidates IR/configuration/deck inputs and returns exit 1 with
source-located/configuration-pointer rejection diagnostics. RC constant and
posedge capture variants repeat deterministically twice per launcher and publish
no success directory. Invalid input uses exit 2. There is no fallback after
native selection.

External selection runs the existing production CLI on captured input bytes,
checks native identity and manifest input hashes, then atomically publishes a
separate reference result. Two RC runs per launcher have matching state and are
labeled `not established; reference execution only`. This is not a paired native
comparison or shared-compilation benchmark.

**No qualified speedup is available.** Native execution, semantic comparison and
resource/density measurement tasks were skipped after the all-blocked gate.
Wall/CPU/RSS ratios, accepted-step counts and context-switch savings are
unavailable; characterization or test-suite duration is not a runtime speedup.

## Verification

- Native unit tests: 50 passed.
- Related backend/shared/IR/runtime/CI/qualification tests: 151 passed in 19.45 s.
- Required Docker gate: 4 passed, 4 deselected in 53.58 s.
- Required Podman gate: 4 passed, 4 deselected in 75.56 s.
- Required-image negative check: both launchers failed explicitly when no image
  was selected, instead of hiding the missing runtime behind a skip.
- Fast public CI command: 1208 passed, 17 skipped, 80 deselected in 248.32 s.
- Initial full suite: 2007 passed, 84 skipped, two dependency-download setup
  errors. Both failing package cases passed after supplying the locked wheelhouse.
- Final committed-code full suite with the local locked wheelhouse: 2019 passed,
  92 skipped, no failures or errors in 1988.95 s. Logs/XML are retained as
  `final-regression.{log,xml}`. The preceding run is `regression.{log,xml}`.
- Independent read-only branch review found no Critical or Important issues.
  It reran all 50 native tests and independently checked every referenced probe
  hash, repetition, cross-launcher node history and source-byte correspondence.
  Its pending broader gate is now satisfied by the terminal result above.

The default suite's native skips mean the experiment is unselected. They do not
count as native acceptance; the explicit required gates above supply that evidence.
Existing M4.1 required gates remain unchanged; only the three new optional native
test functions have narrowly declared unselected-experiment skips.

The 92 default-suite skips comprise 20 missing native compiler/simulator cases,
two missing OpenVAF cases, 23 unconfigured external CP-PLL source cases, one
missing shared-library case, two explicitly selected legacy-characterization
cases, one interpreter-specific regeneration case, 35 unavailable container
engine cases in the filesystem sandbox, and eight unselected native experiment
cases. These are not a complete M4.1 physical/publication qualification.

### Deferred review minor

Malformed decks currently return `rejected`/exit 1 under native selection and
`invalid`/exit 2 under external selection. Both preserve outputs. This research
CLI classification inconsistency is deferred; unify common deck validation
before a future native promotion. No source mapping is enabled by this behavior.

## Next requirement

A future positive proposal must provide deterministic bridge/event mappings,
complete source-observation and same-time contracts, an approved applicable RC
waveform policy, then actual equivalent workload comparisons and measured benefit.
The ordinary co-simulation backend remains the usable reference implementation.
