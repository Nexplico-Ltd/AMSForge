# Optional External CP-PLL Compatibility Benchmark

## External source setup

This directory retains AMSForge-authored testbenches, measurement/reference
code, source hashes, and frozen independent data. Copied upstream and adapted
models are excluded from the current tracked source tree and distributions.
The empty `upstream/` and `adapted/` directories are container bind targets.

Set `AMSFORGE_CP_PLL_SOURCE_DIR` to a trusted, separately prepared directory
whose files match [external_sources.json](external_sources.json):

```text
prepared-cp-pll/
  upstream/README.md
  upstream/{cp,divider,lpf,pfd,pll_top,vco}.vams
  adapted/{cp,divider,lpf,pfd,pll_top,vco}.vams
  lpf_inout.vams
```

An unmodified upstream clone supplies only the original source, not this
adapted workspace. Obtain adapted inputs through a source you are authorized
to use; the recorded adaptations in `closed_loop_provenance.json` describe the
historical checkpoint. The upstream README declares MIT; citation does not
establish the missing copyright/permission notice or clear historical copies.
AMSForge does not fetch models or generate adaptations implicitly.

```sh
export AMSFORGE_CP_PLL_SOURCE_DIR=/absolute/path/to/prepared-cp-pll
python -m pytest tests/benchmarks/test_cp_pll_blocks.py tests/benchmarks/test_cp_pll_policy.py tests/backend/test_derivative_measurements.py -q
amsforge compile "$AMSFORGE_CP_PLL_SOURCE_DIR/lpf_inout.vams" --emit-ir artifacts/lpf.ir.json
amsforge simulate "$AMSFORGE_CP_PLL_SOURCE_DIR/lpf_inout.vams" --testbench benchmarks/cp_pll/lpf.cir --output-dir artifacts/lpf-run
```

Every configured input is SHA-256 checked before benchmark test use. Source
files and subdirectories must be ordinary copies, without symlinks, so the
read-only container mounts resolve the same inputs as host tests. Absent
optional sources skip only source-dependent tests. A configured incomplete or
modified directory fails; `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1` also fails if
sources are absent. Independent reference/measurement and capacitor tests run
without external models. CLI commands perform the normal compiler subset
checks; the environment variable does not alter compiler semantics.

CP-PLL is an optional external compatibility benchmark outside M4.1 required
release qualification. Historical numerical measurements remain unchanged.

## Historical checkpoint semantics

This is an explicitly adapted LPF block test, not original CP-PLL execution
or final M4 acceptance. Upstream identity, hashes, the one-line port change,
and historical license evidence are recorded in provenance.json. The upstream
project is [aporiachip/cp-pll-verilogams](https://github.com/aporiachip/cp-pll-verilogams).
The original source was rejected when this test was accepted, because it
contributes a current to an input port. It compiles since ADR-049; this test
keeps the adapted copy.

The executable model changes only input in to inout in. It preserves the
upstream negative resistor/capacitor contributions, including unused r3/c3
parameters. Under an ideal prescribed input, Vout follows the same RC
response as the independently authored positive-R/C reference; outgoing
input-terminal current is the negative of that reference. For both decks,
ngspice i(Vstim) enters the voltage source, so outgoing model input current
is -i(Vstim). Do not remove this sign mapping or silently correct the model.
This comparison does not imply the upstream model is a passive two-port.

Stimulus is zero until 1 us, rises to 1 V over 1 us, and holds until 50 us.
R1=25 kohm, C1=250 pF, C2=5 pF, and tau=6.25 us. measure.py evaluates the
independent analytic ramp/hold response at actual trace sample times. Current
checks exclude 2 ns around the ramp corners; voltage checks remain active.

Solver policy: reltol=1e-6, abstol=1e-12 A, vntol=1e-9 V, trapezoidal
integration, max step 1 ns, no UIC. Voltage budgets are 1e-6 V absolute plus
1e-4 relative; current budgets are 1e-10 A absolute plus 1e-3 relative.
Budgets allow integration/sampling error above solver tolerances. Golden
results are never regenerated to excuse a failed check.

The capacitor probes cover zero DC current, a 1 V/us ramp through 1 nF
(expected current 1 mA), a differential ramp with 0.3 V common reference,
and a 1 kohm/1 nF RC step response (tau=1 us, 1 ps source rise). The RC
analytic step comparison tolerates the much smaller finite source rise.

Optional external physical acceptance requires both pinned Docker and Podman launchers, two
LPF runs each, independent SPICE/reference equations, original-input rejection,
and complete provenance. Run the integration test with
`AMSFORGE_CP_PLL_SOURCE_DIR` set and `AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1`
for `tests/integration/test_container_derivatives.py::test_pinned_external_lpf_acceptance`.
The independent capacitor gate still uses `AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS=1`. Generated artifacts stay outside git.
Header profile 1 recognizes the two reserved standard includes; arbitrary
headers, macros, and conditional compilation remain unsupported.

The `adapted/` blocks implement the accepted noise-free scalar checkpoint; their
exact changes and hashes are recorded in `closed_loop_provenance.json`. Independent
PFD, divider, and Decimal VCO references live in `reference/`. The PFD captures reset
300 ps after both raw flags are set, then applies the 80 ps output transport delay.
An input at the reset boundary runs in the active region before the reset update.
The divider requires positive even N and captures each output toggle after 50 ps.
The VCO holds its clamped sampled control for each pending half-cycle.

`blocks/` contains hand-authored physical CP state and LPF excitation decks. The
injected-current LPF uses a 1 Tohm shunt to establish a unique zero-current operating
point without UIC. Its omitted leakage is bounded below 1 uV over the 2 us probe;
comparison uses the unchanged frozen voltage budget. The existing accepted LPF
probe and reference remain unchanged. The sampled VCO block project is separate
from the forthcoming closed-loop composition and does not establish M4 acceptance.

Block acceptance at commit `8a2e06c` passed under both pinned launchers: all four
CP states, prescribed-voltage and current-driven LPF responses, and VCO control
values 0, 0.9, and 1.8 V. The existing derivative/LPF acceptance also passed under
both launchers without changes. This is component acceptance; loop lock remains
unverified until the independent reference gate and subsequent physical runs.

The complete adapted loop is `pll.project.json`. Its binary PFD outputs drive
explicit 0/1.8 V sources; the private VCO sample reads `cp_out`, with divider N=200.
The optional physical test executes the composed project with the supplied
adapted models mounted read-only at their recorded logical container paths.
Its own policy/decks/reference data come from this source checkout:

The block and loop tests run the default `rust-native` engine. The CI image has no
native worker, so build it on a host whose glibc is not newer than the image's
(Ubuntu 24.04) and select it with `AMSFORGE_NATIVE_COSIM_WORKER`; the tests mount it
read-only and fail when it is missing. The results recorded below predate this engine.

```sh
RUSTUP_TOOLCHAIN=1.75.0 PYTHONPATH=src:. python -m scripts.release.build_cosim_worker --output artifacts/cosim-worker
export AMSFORGE_NATIVE_COSIM_WORKER="$PWD/artifacts/cosim-worker/amsforge-cosim-worker"
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python -m pytest \
  tests/integration/test_container_cp_pll_blocks.py \
  tests/integration/test_container_cp_pll_closed_loop.py \
  tests/integration/test_container_derivatives.py::test_pinned_external_lpf_acceptance -q
```

The output directory must be new. Acceptance wraps this same project CLI in
`tests/backend/run_cp_pll_closed_loop.py` to enforce 1800 s wall time and capture
the actual CLI Python process's high-water RSS. The nominal ceiling is 512 MiB;
container cgroup peak memory is reported separately. Both launchers execute two
10 ps runs and one 2 ps refinement, preserving the full 40 us horizon and no UIC.
Derived testbench and bridge settings use fixed captured paths in `/artifacts`
so canonical IR paths remain comparable. The recorded hashes identify the exact
captured bytes, including the refinement's explicit step setting.

The complete-loop command uses the same external sources and worker selection:

```sh
AMSFORGE_REQUIRE_CP_PLL_CONTAINERS=1 PYTHONPATH=src:. python3 -m pytest \
  tests/integration/test_container_cp_pll_blocks.py \
  tests/integration/test_container_cp_pll_closed_loop.py -q
```

Missing launchers/engines, timeout, excessive nominal RSS, unlocked results, or
reference/timestep disagreement fail this gate. Observation traces are streamed;
comparison uses the frozen 1 ns reference grid and preserves exact event times.
No golden data or comparison budget may be changed to accommodate a product run.

The six required Docker/Podman runs passed at source revision
`a29050bd8d26a9f3f0280e4d3ab969462b698b3a`; measured conditions, hashes,
correlation values, and resource usage are recorded in
`docs/acceptance/cp-pll-adapted-closed-loop.md`. This is an adapted,
noise-free compatibility checkpoint toward M4. It is not unchanged upstream
CP-PLL execution, noise equivalence, or final M4 CDR acceptance.
