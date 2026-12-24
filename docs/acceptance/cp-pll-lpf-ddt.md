# Adapted CP-PLL LPF Derivative Acceptance

**Physically tested implementation:** `2a26c1804fabfac8d52d6711654b768a79adcd11`

This is restricted derivative and explicitly adapted LPF acceptance, not
unchanged CP-PLL execution or final M4 acceptance. The original LPF remains
rejected for input-port contributions. Only `input in;` becomes `inout in;`
in the executable fixture. All upstream equations, signs, and parameters
remain unchanged. See benchmarks/cp_pll/provenance.json for original/adapted
hashes and upstream revision a6a1ea1c7dc2c300beb2b3e82d984122123a9c65.

## Physical Execution

```sh
AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest tests/integration/test_container_derivatives.py -q -x --basetemp=/tmp/amsforge-lpf-physical
```

Result: **2 passed in 46.24s**, with both required Docker and Podman launchers.
Each executes capacitor DC, linear ramp, differential-voltage ramp, and RC
step probes, followed by two adapted LPF runs and an independently authored
native SPICE reference. The test also requires original-source rejection with
no published output, source hash/revision provenance, and deterministic
IR/model.va/model.cir across repeats and launchers.

Pinned base: docker.io/hpretl/iic-osic-tools:2025.01 at
sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50.
Runtime profile is amsforge-ci; header profile is version 1.

| Launcher | Image ID |
| --- | --- |
| docker | `sha256:a2d7dd7e5c7f5808d712b440fbc8042eaac120eda5b1c2af22dc69222d6c91e9` |
| podman | `77b6509f8f971dfdeac86fc19681aefe0752111ac7018e2ebd6e6b8d2ebe4801` |

## Independent Comparison

The input ramp is 0 to 1 V from 1 to 2 us, followed by a hold through 50 us.
R1=25 kohm, C1=250 pF, C2=5 pF gives tau=6.25 us. Measurements evaluate the
independent analytic equations at actual trace sample times. The native
positive-R/C reference has equal output voltage and opposite outgoing input
current to the preserved upstream equations. Both decks record i(Vstim);
its negative is outgoing model input current. Reference interpolation stays
within continuous segments and never spans the ramp corners.

Both launchers measured maximum LPF voltage error **1.8271501118e-9 V** and
maximum input-current error **7.4656752135e-14 A** against the analytic model.
Current checks exclude 2 ns around ramp corners; voltage checks include them.
Comparisons use absolute-plus-relative voltage budgets 1e-6 V/1e-4 and
current budgets 1e-10 A/1e-3. Solver settings are reltol=1e-6, abstol=1e-12 A,
vntol=1e-9 V, trapezoidal integration, maximum step 1 ns, and no UIC.
No model equation, sign, or tolerance was changed to obtain these results.

## Deterministic Artifacts

The following SHA-256 values match across repeated runs and both launchers.
IR is emitted by an explicit compile command; the analog simulation command
retains its established artifact layout. Binary OSDI and logs are excluded.

| Artifact | SHA-256 |
| --- | --- |
| `model.cir` | `cd59c647efc3bc2bd199df4057840d278686f69b6110b8545c97e389e1a78569` |
| `model.ir.json` | `90bfe2bfede4f0c6f3ea24a955e10a7f35b2f0230fbab027d511583eb1b4655f` |
| `model.va` | `e53983d814cc4b0e2fa4bf1d76b423798af0db2a633bab8ebf082434bd458688` |

## Boundaries

Standard headers use a reserved built-in subset profile, not filesystem
include search or macro expansion. Only K/p engineering suffixes are added.
Schema 1.9 permits voltage time derivatives in unconditional pure-analog
current contributions with constant scaling. Mixed schema 1.8, conditional
operator use, nested/nonlinear/dynamic derivatives, ddx, hierarchy, delayed
NBA/computed VCO delays, and PLL noise remain outside this acceptance.
The adapted LPF is not certified as a passive two-port or a closed PLL.

Raw evidence is retained outside git in /tmp/amsforge-lpf-physical. The image
identities, hashes, conditions, and summary above remain available if that
scratch directory is removed. A documentation-only revision following the
physically tested revision does not retroactively become its input identity.


## Final Regression and Review

Final implementation revision: `dfcaa98c26bf430f25a2eea2c4ec36cb26b0850f`.

```sh
AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest -q
```

Result: **988 passed, 1 skipped in 374.46s**. Both mandatory derivative
Docker/Podman acceptance cases passed; the sole skip is the optional host
ngspice shared-library test. The working tree was clean during the run.
The focused derivative IR suite also passed all 63 cases.

An independent whole-branch review found one important issue: integer
coefficient division used real arithmetic and could admit a zero denominator.
The shared validator now preserves expression types, truncates integer
division toward zero, and preserves real promotion. Source analysis and
independently loaded IR both have failing-before/passing-after regression
coverage. Signed remainder and real promotion are also covered. No minor
findings were deferred.

Execution decisions: isolate the implementation in its approved worktree;
reuse the verified baseline plus carried regression tests; enforce integer
parameter compatibility at executable IR construction; keep source derivative
context traversal in a focused frontend adapter; preserve CRLF by decoding
original bytes; correct the independently recalculated hand-entered unit-test
scalar without changing golden waveforms or tolerances; interpolate the
native reference only within continuous stimulus segments. These preserve
existing analysis contracts, source positions, and independent numeric checks.
