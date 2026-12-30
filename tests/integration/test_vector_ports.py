# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Vector ports through real OpenVAF and ngspice."""
from fractions import Fraction
import importlib.util
import json
import os
from pathlib import Path
import shutil

import pytest

from amsforge.cli import main

FIXTURES = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(shutil.which("openvaf") is None or shutil.which("ngspice") is None,
                                reason="requires openvaf and ngspice")
SLOT = 1e-6


def _probe(bounds):
    total = lambda bus: " + ".join(f"{2 ** bit}.0*V({bus}[{bit}],gnd)" for bit in range(5))
    return f"""module bus_probe(bits, bits_h, out, out_h, gnd);
  input {bounds} bits, bits_h; output out, out_h; inout gnd;
  electrical {bounds} bits, bits_h; electrical out, out_h, gnd;
  analog begin
    V(out,gnd) <+ {total("bits")};
    V(out_h,gnd) <+ {total("bits_h")};
  end
endmodule
"""


@pytest.mark.parametrize(("bounds", "order"), [("[4:0]", (4, 3, 2, 1, 0)), ("[0:4]", (0, 1, 2, 3, 4))])
def test_one_hot_stimulus_selects_each_bit(tmp_path, bounds, order):
    source, deck, output = tmp_path / "bus_probe.vams", tmp_path / "bus.cir", tmp_path / "run"
    source.write_text(_probe(bounds))
    # Nodes are bound by position in the declared range order; bit k of the 10 is high in slot k.
    nodes = [f"l{bit}" for bit in order] + [f"h{bit}" for bit in order]
    sources = [f"V{bus}{bit} {bus}{bit} 0 PULSE(0 1 {(offset + bit) * SLOT:g} 1n 1n {SLOT - 2e-9:g} 1)"
               for offset, bus in ((0, "l"), (5, "h")) for bit in range(5)]
    deck.write_text("\n".join([
        "vector one-hot", ".control", "pre_osdi model.osdi", "tran 20n 10u", "set wr_singlescale",
        "wrdata trace.dat v(out) v(out_h)", ".endc", ".model af_instance af_model", *sources,
        f"N1 {' '.join(nodes)} out out_h 0 af_instance", "Rl out 0 1k", "Rh out_h 0 1k", ".end", ""]))
    assert main(["simulate", str(source), "--testbench", str(deck), "--output-dir", str(output)]) == 0
    rows = [[float(value) for value in line.split()] for line in (output / "trace.dat").read_text().splitlines()]
    for slot in range(10):
        _, low, high = min(rows, key=lambda row: abs(row[0] - (slot + 0.5) * SLOT))
        expected = (2 ** slot, 0) if slot < 5 else (0, 2 ** (slot - 5))
        assert (low, high) == pytest.approx(expected, abs=1e-6)


def _require_backend(backend):
    if backend == "rust-hybrid" and importlib.util.find_spec("amsforge_rust_runtime") is None:
        pytest.skip("requires the Rust runtime wheel")
    if backend == "rust-native" and not (
            os.environ.get("AMSFORGE_NATIVE_COSIM_WORKER") or shutil.which("amsforge-cosim-worker")):
        pytest.skip("requires the native cosim worker")


@pytest.mark.parametrize("backend", ["python", "rust-hybrid", "rust-native"])
def test_discrete_bus_drives_electrical_vector_through_bridges(tmp_path, backend):
    _require_backend(backend)
    base, output = FIXTURES / "vector_bus", tmp_path / "run"
    assert main(["simulate", "--project", f"{base}.json", "--bridges", f"{base}.bridges.json",
                 "--testbench", f"{base}.cir", "--cosim-backend", backend,
                 "--until-tick", "600", "--output-dir", str(output)]) == 0

    def records(name):
        return [(Fraction(r["time"]["numerator"], r["time"]["denominator"]) * 10 ** 6, r)
                for r in map(json.loads, (output / name).read_text().splitlines())]

    symbols = {item["qualified"]: item["symbol"]
               for item in json.loads((output / "origin-map.json").read_text())["symbols"]}
    assert symbols["vector_bus.gate.code[0]"] == symbols["vector_bus.code[4]"]
    # Samples are taken at each arrival, before the event at that time changes the bus.
    level = {time: r["value"] for time, r in records("sampled-voltages.ndjson")}
    assert all(value == pytest.approx(0, abs=1e-6) for time, value in level.items() if time < 100)
    settled = [level[Fraction(time)] for time in (100, 200, 300, 400, 500, 600)]
    assert settled == pytest.approx([1, 2, 4, 8, 16, 1], abs=1e-3)
    status = [(time, r["value"]) for time, r in records("assignments.ndjson")
              if r["target"] == symbols["vector_bus.status"]]
    # The declared initial value 0 holds until the analog mode control crosses its threshold.
    assert 40 < status[0][0] < 45 and {value for _, value in status} == {3}
