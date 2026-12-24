# CDR Source Execution: Qualified Backend Integral Lowering

Update 2026-12-19 (environment: nix): the raw native `idt`/`idtmod` failure
recorded below is fixed by the downstream OpenVAF patch of ADR-038;
`tests/backend/test_cdr_native_vco.py` passes with the patched compiler. The
measurements below describe the unpatched compiler, were not regenerated, and the
ADR-020 lowering remains the production path. Container images are not rebuilt
yet (ADR-037).

Status on 2026-09-30: the generated-model gates and two full frozen 4096 UI
source runs pass in the clean pinned Docker profile. The observed event and
Vctrl files are byte-identical across runs. The raw native `idtmod` path still
fails separately. Six-family correlation, public `verify`/`report`, clean
Docker/Podman system acceptance, and final MVP acceptance remain incomplete.

## Measured corrected-model acceptance

ADR-020 lowers each supported circular integral to `u=c+idt(f,0.0)` and
`k=u-m*floor(u/m)` in the ngspice backend. The frontend/IR semantics, frozen
six sources, golden data, numerical budgets, and acquisition policy are
unchanged. Strategy `zero-origin-integral-modulo-v1` and the VCO helper's
IR identity, source span, and instance origin appear in published artifacts.
Conditional state evaluation fails with a source-located diagnostic.

The clean source revision is `b130ccc28fab7129f8a17abfd9c6c6c52678d8f4`.
The final image is `localhost/amsforge-cdr:integral-b130ccc`, image ID
`sha256:980a50d262b5fd399619728c95c97927dae602d9650456a4d619ed971cc19822`.
Its tracked context SHA-256 is
`76f396e37e421a2f5d496fdd09dc81ac843f6ba0b68f8607d5c433c72d93a3e1`.
The unchanged Dockerfile uses upstream base digest
`sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`,
OpenVAF 23.5.0, ngspice 44.2, and the storage library/capability identified
below. This record's later documentation commit does not change the tested
product code. Runtime manifests record the base digest; the final image ID
and context digest are additionally recorded here.

| Gate | Measured result |
| --- | --- |
| Production-generated batch phase/edge qualification | 7 passing cases: constant, ramped, zero and negative frequency, nonunit modulus, initial phase, full horizon |
| Shared-library repeated pause/resume and D2A feedback | 2 passing cases; phase preserved, both crossing polarities checked |
| Full source execution | 2 successful runs of 4.096 us; 426.034 s and 419.643 s |
| Observations per full run | 4097 finite exact-grid Vctrl points, six binary signals, 4096 rising clocks with one recovered-data decision each |
| Combined mandatory physical command | 10 passed in 887.51 s; elapsed 888.01 s, maximum RSS 203840 KiB |
| Host whole suite | 1351 passed, 50 optional skips in 1228.75 s |
| Broad applicable host regression | 1289 passed, 11 optional skips in 517.58 s |

The RSS measurement covers the timed combined command; it is not a separate
per-run memory measurement. Each full run respects the unchanged 1800 s
timeout, 1 ps maximum step, 1 fs tick, and zero event grouping tolerance.
Frozen input/reference hashes were verified before and after execution.
Both runs have these SHA-256 hashes:

- `cdr-events.ndjson`: `d32a0df0b5c4c58ad5ff76effdfd85fd69cac66806bfa8a26c2cbce8bad08abf`
- `cdr-vctrl.ndjson`: `5b9213ebe9d17e49243b648ef6fc74f739c34045c54316cfcf1800c54063f022`
- Generated `model.va`: `dc0feeac12189059c624c9cf5330cb6adb4cbee0fd4cd9430ae6554d8fb9b08a`

Raw final traces, manifests, build/test logs, physical summary, and failure
diagnostics are retained in the ignored original execution workspace at
`.superpowers/sdd/2026-09-29-m4-verilog-ams-cdr-execution/corrected-integral-acceptance/`.
Host test logs and the review package are in the ignored correction-plan
workspace. Generated binaries and traces are not committed.

Qualification covers the tested finite horizon and pinned profile; it does
not establish unbounded precision of an ever-growing integral state. No
six-family correlation or acquisition-metric pass is inferred from successful
execution. Review was a self-review by the implementer; an independent reviewer
was unavailable.

## Implemented prerequisites

Project schema 1.11 preserves the frozen VCO integral and analog local state,
source spans, and instance origins. The six frozen sources compile through
the public project CLI with byte-identical IR, origin map, and Verilog-A on
repetition. ADR-019 records the explicitly approved complementary-edge writer
exception required by the Alexander detector. PRBS integer operators and the
127-bit cycle are covered by construct/runtime tests.

`benchmarks/cdr/bridges.json` and `testbench.cir` bind the five frozen links.
Backend observation modes prove a direct ideal voltage source or a generated
model voltage output. The explicit source-before-clock policy is tested for
both polarities. Strict observation publication requests 4097 actual Vctrl
stops on the 1 ns grid and validates source-mapped event records before atomic
publication. These paths have construct, compile, synchronization, and full physical
source execution tests.

## Historical raw native failure evidence

The image built from `docker/Dockerfile.ci` is locally named
`localhost/amsforge-cdr:working`, image ID
`sha256:f885648346a45aae2fc9a42a5659404ccd7cd51bb5c04b85d52b91fe59c809ff`.
It uses the existing immutable upstream base, OpenVAF 23.5.0 and ngspice 44.2.
The bounded-storage library is
`/opt/amsforge/tools/ngspice-storage/lib/libngspice.so.0.0.12`, SHA-256
`f33438a27e7688de961aa060cc24af885da2e1f57dc86cca9077ea2a2f9410aa`,
with capability `circuit-scoped-save-none-v2`, source revision
`80d22fc802557f8068d83637be905e1536e1c2a4` and patch SHA-256
`903de3574860deb8f2b27a7466ac38931ffbd2cda08abec211022a1be5537b03`.
The working source was mounted over the installed package with
`PYTHONPATH=/workspace/src:/workspace`. Image build provenance records an
earlier dirty revision; this is diagnostic evidence, not release acceptance.

The standalone source is exactly the required native expression
`idtmod(f0+kvco*V(control),0.6,1.0)` with 995 MHz frequency and zero control
voltage. A 2 ns batch transient with 2 ps maximum step should have four
transitions near 0.402010, 0.904523, 1.407035, and 1.909548 ns. The timing check
allows 4 ps, two maximum solver steps; this does not change frozen CDR policy.
Instead, 1009 samples contain 500 transitions. The first is at 20 fs and the
second at 0.502560 ns. Near the first full cycle the output begins alternating
roughly every solver step. Thus a batch run without the coordinator also fails;
this is not established to be a co-simulation ordering defect.

The earlier capability test checked initial low output and at least three
transitions. It passed this incorrect waveform. That result is superseded by
the strengthened transition-count and timing assertions in
`tests/backend/test_cdr_native_vco.py`. Direct phase probes below isolate
initial-state loss and divergent wrap behavior in the pinned native path. Attribution to an exact compiler or
simulator release defect remains incomplete. Native compilation success does
not prove faithful initial-phase or modulus-wrap behavior.

The requested full 4096 UI source run fails before completion with
`ngspice advanced past requested limit`; the physical test confirms that no
success directory is published. Its failure completes in about 2.96 seconds;
this is not full-run wall-time or peak-memory evidence. A diagnostic short
run also records many clock transitions about 1 ps apart near 1.1 ns.

The standalone raw trace SHA-256 is
`ec893c452cfcfa7cf70dc7c1010ad5be720e64355e566052099919541f582ef8`.
Raw traces, logs, and the summary remain in the ignored plan workspace at
`.superpowers/sdd/2026-09-29-m4-verilog-ams-cdr-execution/native-capability-failure/`.
`verify_frozen()` still validates the independent input and golden hashes.

## Historical raw native reproduction

Build the existing pinned Dockerfile, then mount a source checkout and a new
writable artifact directory. Run the strengthened native prerequisite:

```sh
mkdir -p /tmp/cdr-evidence
docker run --rm --entrypoint /bin/sh \
  -e PYTHONPATH=/workspace/src:/workspace \
  -e AMSFORGE_REQUIRE_NGSPICE_COSIM=1 \
  -v "$PWD:/workspace" -v /tmp/cdr-evidence:/artifacts -w /workspace \
  localhost/amsforge-cdr:working \
  -c 'python3 -m pytest -q tests/backend/test_cdr_native_vco.py --basetemp=/artifacts/native-vco'
```

The full source gate uses the same mounts and image:

```sh
python3 -m pytest -q tests/integration/test_cdr_physical.py
```

The public CLI invocation under test is:

```sh
python3 -m amsforge simulate --project benchmarks/cdr/project.json \
  --bridges benchmarks/cdr/bridges.json --testbench benchmarks/cdr/testbench.cir \
  --until-tick 4096000000 --output-dir /artifacts/cdr-run
```

The historical native and full-source tests both failed before ADR-020. The
raw native characterization remains failing; the corrected source gate now
passes as recorded above. Optional host skips are not physical acceptance.

## Direct phase investigation and proposed correction

Throwaway standalone probes in the same pinned image expose phase as a
voltage; they do not invoke AMSForge or change any frozen benchmark input.
For `idt(995000000.0,0.6)` and `idtmod(995000000.0,0.6,1.0)`, the DC phase
is 0.6, but at the first 20 fs transient point both return 0.0000199 rather
than 0.6000199. Using zero initial phase does not fix modulus wrap:
both tested `idtmod` initializations diverge near 1.008 ns into alternating
phase values around positive and negative 1.0005322e12. This establishes two
native failures independently of DES scheduling and bridge handling.

A diagnostic alternative computes `u=0.6+idt(frequency,0.0)` and
`phase=u-floor(u)`. This preserves a continuous analog integral and wraps
only the observed phase. It is the algebraic circular-integral relation in
[Accellera Verilog-AMS 2.3.1, Section 4.5.5](https://www.accellera.org/images/downloads/standards/v-ams/VAMS-LRM-2-3-1.pdf),
not an event-sampled oscillator.

| Probe | Result |
| --- | --- |
| Constant 995 MHz, 2 ns | Four expected transitions, maximum timing error 1.525 ps |
| Stop at 0.7 ns and resume to 2 ns | Four expected transitions, maximum timing error 1.965 ps |
| Constant 995 MHz, 4.096 us | 2048008 samples, 8151 expected transitions, maximum timing error 1.998 ps |
| Frequency ramp from 995 to 1005 MHz | Phase agrees with the analytic integral; maximum circular phase discrepancy below 4.1e-10 cycles in the saved decimal trace |
| Negative 995 MHz, initial phase -0.4 | Wrapped phase remains in [0,1) and agrees with the analytic integral |
| Modulus 2, initial phase 1.2 | Wrapped phase remains in [0,2) and agrees with the analytic integral |

The long probe's maximum circular phase discrepancy is 3.591e-7 cycles,
including saved decimal trace precision; at 995 MHz this is below 0.001 ps.
The long trace SHA-256 is
`f90657df4d0c54a0eef7eb1687f4f95f8dace22328fe76f95dfa8a1fe3b01777`.
Continuous and resumed output files are not byte-identical because pausing
changes the accepted solver grid. Comparison uses analytic phase and edge
times, not row indices. These are diagnostic observations at 2 ps steps,
not accepted full-loop CDR results at the configured 1 ps step.

The original OpenVAF repository at revision
`a9697ae7780518f021f9f64e819b3a57033bd39f` contains native integral lowering
in `openvaf/hir_lower/src/expr.rs` and integration-enable flags in
`openvaf/osdi/src/eval.rs`. Its modulus path changes the reactive residual
at the wrap boundary. This is a plausible investigation lead, not proof that
these exact sources generated the installed 23.5.0 binary. No toolchain patch
or binary replacement was made.

Reproducible probe sources, decks, logs, raw traces, and `summary.json` are
retained under `native-capability-failure/phase-probes/` in the ignored plan
workspace. The proposed reviewed correction is described in
[the backend design proposal](../superpowers/specs/2026-09-30-cdr-integral-backend-correction-design.md).
The user accepted the correction design on 2026-09-30. Its implementation
plan was approved and the production backend correction is now qualified.

## Corrected-model reproduction

Export a clean tracked snapshot with `sh docker/prepare-context.sh`, then
build the unchanged `docker/Dockerfile.ci` with the exact revision and clean
state build arguments as described in the container runtime documentation.
For the recorded final image, use a writable artifact directory:

```sh
mkdir -p /tmp/cdr-corrected-evidence
docker run --rm --entrypoint /bin/sh \
  -e PYTHONPATH=/opt/amsforge/source/src:/opt/amsforge/source \
  -e AMSFORGE_REQUIRE_NGSPICE_COSIM=1 \
  -v /tmp/cdr-corrected-evidence:/artifacts -w /opt/amsforge/source \
  localhost/amsforge-cdr:integral-b130ccc \
  -c '/usr/bin/time -v python3 -m pytest -q tests/backend/test_cdr_lowered_vco.py tests/backend/test_cdr_lowered_vco_shared.py tests/integration/test_cdr_physical.py --basetemp=/artifacts/physical'
```

The last test performs two complete public CLI runs and checks exact rational
horizon, full observation grids, origins, provenance, hashes, and repeat bytes.
Missing required tools fail in mandatory mode. Run `test_cdr_native_vco.py`
separately to reproduce the known raw native defect; do not count that failure
as part of the corrected-model gate.

## Implementation rulings and diagnostics

- Existing native-render expectations changed because ADR-020 changes backend
  output; frontend/IR expectations and independent physical oracles remain.
  The risk was weakening render coverage, addressed by exact helper/state and
  physical waveform assertions.
- Legacy domain projection strips origins. Project orchestration restores
  generated-state origins from original expression IDs; mismatches fail
  compilation rather than silently assigning a wrong origin.
- Shared pause probes include 0.39/0.42 ns around the actual first wrap for
  initial phase 0.6, plus the planned 0.99/1.02 ns stops. The analytic oracle
  prevents incomplete wrap coverage from passing unnoticed.
- Gate tests were committed before clean builds to make the tested revision
  immutable. Any discovered defect required a new clean image.
- An intermediate full run failed at 195 ns: the native callback time equals
  the floating representation of the requested rational endpoint, but
  converting it to Fraction places it 0.467 ULP above. The adapter now retains
  the rational forced endpoint only for exact floating equality, including
  coincident crossings. Neighboring representable overshoots remain rejected;
  no grouping tolerance was widened. Both crossing polarities have regression
  tests. The risk is incorrect point identity, bounded by the exact-equality
  condition and retained overshoot checks.
- A subsequent `cf35c96` run completed but its test demanded an unreduced
  rational dictionary. `b130ccc` compares exact Fraction values instead;
  horizon and grid validation remain strict. The intermediate run is
  diagnostic, not counted among the two accepted final runs.

The earlier regression invocation cached the pre-fix nonfinite-publication
expectation during collection and failed that assertion. The final applicable
regression and whole suite both pass. Nonfinite observations and missing grid
endpoints have explicit negative tests and publish no success directory.

## Suggested next task

Implement the six-family correlation and public `verify`/`report` workflow
against the frozen independent reference, then run clean Docker/Podman system
acceptance and apply every v0.4 exit criterion. Preserve the native failure
record and finite-horizon qualification limits.
