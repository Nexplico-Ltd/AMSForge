# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Analog state equations and input current loads through real OpenVAF and ngspice."""
from bisect import bisect_left
from fractions import Fraction
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil

import pytest

from amsforge.cli import main

FIXTURES = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(shutil.which("openvaf") is None or shutil.which("ngspice") is None,
                                reason="requires openvaf and ngspice")
TAU, SWITCH = 50e-6, 100e-6


def _expected(time):
    return 0.0 if time <= SWITCH else 1 - math.exp(-(time - SWITCH) / TAU)


def _analog_only(tmp_path):
    """Run the same equations without events; an independent source makes the mode change."""
    source, deck, output = tmp_path / "analog.vams", tmp_path / "analog.cir", tmp_path / "analog"
    source.write_text("""module analog_state(drive, state, gnd);
  input drive; inout state, gnd; electrical drive, state, gnd;
  analog begin
    I(state, gnd) <+ 50e-9 * ddt(V(state, gnd)) + (V(state, gnd) - V(drive, gnd)) / 1000.0;
  end
endmodule
""")
    deck.write_text("""analog-only reference
.control
pre_osdi model.osdi
tran 1u 400u 0 1u
set wr_singlescale
set numdgt=12
wrdata trace.dat v(state)
.endc
.model af_instance af_model
Vdrive drive 0 PWL(0 0 100u 0 100.001u 1)
N1 drive state 0 af_instance
.options reltol=1e-6 abstol=1e-12 vntol=1e-9 method=trap
.end
""")
    assert main(["simulate", str(source), "--testbench", str(deck), "--output-dir", str(output)]) == 0
    rows = [tuple(map(float, line.split())) for line in (output / "trace.dat").read_text().splitlines()]
    times = [row[0] for row in rows]

    def at(time):
        index = min(max(bisect_left(times, time), 1), len(rows) - 1)
        (t0, v0), (t1, v1) = rows[index - 1], rows[index]
        return v0 + (v1 - v0) * (time - t0) / (t1 - t0)
    return at


def _require_backend(backend):
    if backend == "rust-hybrid" and importlib.util.find_spec("amsforge_rust_runtime") is None:
        pytest.skip("requires the Rust runtime wheel")
    if backend == "rust-native" and not (
            os.environ.get("AMSFORGE_NATIVE_COSIM_WORKER") or shutil.which("amsforge-cosim-worker")):
        pytest.skip("requires the native cosim worker")


@pytest.mark.parametrize("backend", ["python", "rust-hybrid", "rust-native"])
def test_analog_state_is_continuous_across_a_bridged_mode_change(tmp_path, backend):
    _require_backend(backend)
    base, output = FIXTURES / "mixed_state", tmp_path / "run"
    assert main(["simulate", "--project", f"{base}.json", "--bridges", f"{base}.bridges.json",
                 "--testbench", f"{base}.cir", "--cosim-backend", backend,
                 "--until-tick", "400", "--output-dir", str(output)]) == 0
    samples = {"level": {}, "loaded": {}}
    symbols = {item["symbol"]: item["qualified"].split(".")[-1]
               for item in json.loads((output / "origin-map.json").read_text())["symbols"]}
    for record in map(json.loads, (output / "sampled-voltages.ndjson").read_text().splitlines()):
        time = float(Fraction(record["time"]["numerator"], record["time"]["denominator"]))
        samples[symbols[record["target"]]].setdefault(time, []).append(record["value"])
    level = samples["level"]
    assert len(level) >= 40
    reference = _analog_only(tmp_path)
    for time, values in level.items():
        # Every sample at one time agrees, so the state does not jump when the mode changes.
        assert values == pytest.approx([_expected(time)] * len(values), abs=2e-4)
        assert values == pytest.approx([reference(time)] * len(values), abs=2e-4)
    # 1 uA into the 1 kOhm load on the input port.
    assert all(values == pytest.approx([1e-3] * len(values), rel=1e-6) for values in samples["loaded"].values())
    declarations = {item["name"]: item for item in
                    json.loads((output / "model.ir.json").read_text())["declarations"]}
    names = {qualified: symbol for symbol, qualified in symbols.items()}
    assert declarations[names["bias"]]["port_direction"] == "input"


@pytest.mark.parametrize("backend", ["python", "rust-hybrid", "rust-native"])
@pytest.mark.parametrize("kind,cards,values", [
    ("voltage", "Vdrive drive 0 dc 0.25 external", (0.25, 1.0)),
    ("current", "Idrive 0 drive dc 0.25e-3 external\nRdrive drive 0 1k", (0.25e-3, 1e-3)),
])
def test_nonzero_initial_source_value_is_applied_once(tmp_path, backend, kind, cards, values):
    _require_backend(backend)
    base, output = FIXTURES / "mixed_state", tmp_path / "run"
    bridges, deck = tmp_path / "bridges.json", tmp_path / "deck.cir"
    config = json.loads(Path(f"{base}.bridges.json").read_text())
    config["bridges"]["d2a"][0].update(quantity=kind, value_map=[[0, values[0]], [1, values[1]]])
    config["backends"]["ngspice"]["d2a"][0].update(source_kind=kind, source_name=cards.split()[0])
    bridges.write_text(json.dumps(config))
    deck.write_text(Path(f"{base}.cir").read_text().replace("Vdrive drive 0 dc 0 external", cards))
    assert main(["simulate", "--project", f"{base}.json", "--bridges", str(bridges),
                 "--testbench", str(deck), "--cosim-backend", backend,
                 "--until-tick", "400", "--output-dir", str(output)]) == 0
    level = next(item["symbol"] for item in json.loads((output / "origin-map.json").read_text())["symbols"]
                 if item["qualified"].split(".")[-1] == "level")
    samples = [(float(Fraction(record["time"]["numerator"], record["time"]["denominator"])), record["value"])
               for record in map(json.loads, (output / "sampled-voltages.ndjson").read_text().splitlines())
               if record["target"] == level]
    assert len(samples) >= 40
    # The drive is 0.25 V before the mode change and 1 V after it.
    assert [value for _, value in samples] == pytest.approx(
        [0.25 + 0.75 * _expected(time) for time, _ in samples], abs=2e-4)


def test_input_current_load_drops_one_millivolt(tmp_path):
    source, deck, output = tmp_path / "load.vams", tmp_path / "load.cir", tmp_path / "run"
    source.write_text("""module input_load(bias, gnd);
  input bias; inout gnd; electrical bias, gnd;
  analog begin
    I(bias, gnd) <+ V(bias, gnd) / 1000.0;
  end
endmodule
""")
    deck.write_text("""input load
.control
pre_osdi model.osdi
op
set wr_singlescale
wrdata trace.dat v(bias)
.endc
.model af_instance af_model
Ibias 0 bias DC 1u
N1 bias 0 af_instance
.end
""")
    assert main(["simulate", str(source), "--testbench", str(deck), "--output-dir", str(output)]) == 0
    assert float((output / "trace.dat").read_text().split()[-1]) == pytest.approx(1e-3, rel=1e-6)
