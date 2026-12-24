# CDR Vctrl Crossing-Time Diagnosis

## Status and scope

Saved-run diagnosis identifies sample-based clock detection as the cause of
the first wrong-direction pump pulse and subsequent Vctrl divergence in the
supervised full-horizon CDR checkpoint. The RC evolution and Alexander
decisions agree with independent calculations when driven by the captured
inputs. This is a diagnosis, not a crossing-resolution implementation or
complete CDR acceptance.

The earlier external-input discontinuity correction remains effective: it
corrects analog integration after excitation changes. The remaining failure
requires a separate crossing-time accuracy design. No source, reference,
solver profile, maximum step, grouping tolerance or comparison limit changed.

## Evidence identity

The physical execution revision is
`7504f1ad02b1fb1c7fe759f550cf7ec0fd54736e`. The Docker and Podman first nominal
4096 UI runs are the executions recorded in
[the full-horizon follow-up](cdr-external-discontinuity.md#supervised-full-horizon-cdr-follow-up-2026-10-03).
Their CDR event and voltage observations are byte-identical:

- `cdr-events.ndjson`:
  `28e8b278f0063312398fc1b8936a9fa632a21b2692242ae4cdd5b6642c9f166a`
- `cdr-vctrl.ndjson`:
  `0d16ba8003ce8fa07744450246c27685d0418c89711d8f36df839a675c4022a0`

The analysis checkout is based on integrated main `2f6c5de`. It reads the
retained Docker observations and frozen nominal reference, and confirms both
launchers' observation hashes. It starts no native simulations. Eight input
files, including both manifests and the reference/scenario, have identical
hashes before and after analysis.

## Independent RC replay

Replay every captured UP/DN change with the closed-form equation for the
frozen R = 100 kohm, C = 1 pF and pump current = 20 uA:

```text
tau = R*C = 100 ns
I = 20 uA * (UP - DN)
V(t+h) = V(t) + (R*I - V(t)) * (-expm1(-h/tau))
```

Advance at every pump transition and every 1 ns voltage observation. No
resampling of recorded voltage, reference regeneration or native integration
is involved.

| Comparison over all 4097 samples | Maximum absolute difference |
| --- | --- |
| Saved DUT Vctrl versus exact replay of DUT pump events | 3.353162192354375e-11 V |
| Frozen nominal Vctrl versus exact replay of reference pump events | 5.551115123125783e-16 V |
| DUT pump replay versus reference pump replay | 0.041397241405702355 V |
| Saved DUT Vctrl versus frozen nominal Vctrl | 0.04139724141691954 V |

Both trajectory comparisons first exceed 1 mV at sample 228 and peak at
sample 742. The approximately 41.4 mV failure is explained by the different
pump histories, with residual analog integration error below 34 pV in this
run. This does not reinterpret the earlier pre-correction RC error record.

## First direction-changing boundary

The reference falling clock precedes the data transition at 227 ns. The
sample-based DUT clock observation is delivered at exactly 227 ns, together
with that transition. The established same-time policy processes data before
clock, so the detector samples the new data value instead of the old value.

| Observation | Frozen nominal reference | Captured DUT |
| --- | --- | --- |
| Previous center sample | 0 | 0 |
| Falling clock time | 226.999933746457 ns | 227.000000000000 ns |
| Data transition 0 to 1 | 227.000000000000 ns | 227.000000000000 ns |
| Boundary sample | 0 | 1 |
| Next center sample | 1 | 1 |
| Next rising clock time | 227.501316528320 ns | 227.501500000001 ns |
| Detector output | DN | UP |
| Vctrl at 228 ns | 0.020264591828385664 V | 0.024246828837538500 V |

The Alexander truth table maps `(previous center, boundary, current center)`
of `(0,0,1)` to DN and `(0,1,1)` to UP. A 100 ps pulse changing from -20 uA
to +20 uA changes injected charge by 4 fC, approximately 4 mV on 1 pF.
The observed first voltage discrepancy is 3.982237009153 mV, including RC
decay and the small preceding trajectory/timing differences. Subsequent
closed-loop decisions amplify the trajectory separation.

## Independent phase and detector checks

Integrate VCO phase from the same exact RC replay using:

```text
integral_V = R*I*h + (V(t) - R*I)*tau*(-expm1(-h/tau))
phase(t+h) = phase(t) + 995 MHz*h + 100 MHz/V*integral_V
phase(0) = 0.6 cycles
```

At the DUT's 227 ns falling observation, the inferred phase is
227.5002054703091 cycles rather than the switching phase 227.5 cycles.
Dividing the excess phase by the instantaneous frequency gives approximately
0.206037 ps of detection delay. This is an independent equation-based estimate,
not a readback of hidden native phase state. Most observed delays lie within
the existing 1 ps sample-spacing bound; the full replay range is approximately
-0.000652 to 0.999839 ps, including numerical replay/integration differences.

Replaying the independent Alexander detector on captured sliced-data and
clock observations reproduces all 4120 captured pump transitions exactly.
That rules out a detector truth-table discrepancy for these observed inputs.
In a causal diagnostic, moving only the 227 ns falling clock observation
206 fs earlier changes the next pulse from UP to DN. Other clock observations
remain captured values. This counterfactual isolates the event-order effect;
it is not a corrected closed-loop run or an acceptance result.

## Implementation boundary and next task

The current behavior follows the documented
[ngspice adapter contract](../COSIM_PROTOCOL.md#91-m32-ngspice-adapter-boundary):
an A2D event uses the first accepted sample meeting its threshold inequality.
`NgspiceAnalogAdapter._install_stops` arms a voltage stop, while
`_consume_samples` forwards the accepted callback time. The generated VCO
output is discontinuous; no crossing root refinement is performed. A 1 ps
sample-spacing guarantee cannot preserve ordering against data transitions
separated by only tens or hundreds of femtoseconds.

The next task is a reviewed backend crossing-resolution design that resolves
the physical switch before committing either domain past it. It must preserve
accepted native state, source origins and the established same-time policy.
After a native solver has advanced, changing only an event timestamp would
not restore the analog state or feedback chronology. Voltage interpolation
alone cannot locate this discontinuous clock's hidden phase boundary.

Required verification should include a compiled oscillator crossing just
before a data event, just after it and exactly simultaneous; phase/RC state
preservation; deterministic repeated boundary traces; and the full frozen
CDR nominal-repeat/refinement and CP-PLL compatibility gates. Keep 1 ps
configured maximum step, 1 fs event tick, zero grouping tolerance and frozen
comparison limits. A tighter internal crossing resolution must be explicit
and independently qualified; it must not silently alter the current contract.

## Reproduction and retained artifacts

The ignored main-checkout directory
`.superpowers/sdd/2026-10-03-cdr-vctrl-diagnosis/` retains:

- `analyze_rc.py` and `rc-replay.json`;
- `analyze_phase.py` and `phase-replay.json`;
- `analyze_pd.py` and `pd-replay.json`;
- `verify_diagnosis.py`, individual stdout/stderr and
  `diagnosis-verification.json` with exact commands and input hashes.

Run from the repository root, keeping the original evidence worktree:

```sh
python3 .superpowers/sdd/2026-10-03-cdr-vctrl-diagnosis/verify_diagnosis.py
```

The verifier asserts the replay error bounds, first failure point, agreement
between pump-history and saved-waveform differences, detector replay equality,
the single-boundary pulse-direction change, both launcher hashes and input
immutability. The scripts are diagnostic artifacts, not compiler semantics.

Related verification passed 80 tests with one optional skip in 0.88 seconds:

```sh
PYTHONPATH=src:. python3 -m pytest tests/docs \
tests/benchmarks/test_cdr_pd.py tests/benchmarks/test_cdr_frozen.py \
tests/backend/test_ngspice_cosim_adapter.py -q -rs
```

The skip requires the recorded reference-generator Python interpreter; frozen
hash checks passed. No complete native gate was rerun for this documentation
change, and no corrected physical CDR result is claimed.
