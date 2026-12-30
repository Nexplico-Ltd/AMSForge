# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Discrete vectors execute as scalar event state."""
import json

from amsforge.cli import main

SOURCE = """module stage(d, clk, q);
  input logic [1:0] d; input logic clk; output logic [1:0] q = 0;
  always @(posedge clk) begin q[1] <= d[0]; q[0] <= d[1]; end
endmodule
module top;
  logic [1:0] d = 2, q;
  logic [0:0] tick = 0;
  integer count = 0;
  stage u(.q(q), .clk(tick[0]), .d(d));
  initial begin
    #5 tick[0] = 1;
    #5 d[1] = count; tick[0] = 0;
  end
endmodule
"""


def run(tmp_path, source):
    (tmp_path / "top.vams").write_text(source)
    project = tmp_path / "p.json"
    project.write_text('{"schema_version":"1.0","top":"top","sources":["top.vams"]}')
    output = tmp_path / "run"
    code = main(["simulate", "--project", str(project), "--until-tick", "12", "--event-engine", "python",
                 "--output-dir", str(output)])
    return code, output


def test_edge_triggered_vector_register_swaps_bits(tmp_path):
    code, output = run(tmp_path, SOURCE.replace("d[1] = count", "d[1] = 0"))
    assert code == 0
    symbols = {item["qualified"]: item["symbol"]
               for item in json.loads((output / "origin-map.json").read_text())["symbols"]}
    state = json.loads((output / "state.json").read_text())
    assert all(symbols[f"top.q[{i}]"] == symbols[f"top.u.q[{i}]"] for i in (0, 1))
    values = {item["name"]: item["value"] for item in state["declarations"]}
    assert (values[symbols["top.q[1]"]], values[symbols["top.q[0]"]]) == (0, 1)


def test_unproven_bit_value_publishes_nothing(tmp_path, capsys):
    code, output = run(tmp_path, SOURCE)
    assert code == 1 and not output.exists()
    assert "provably 0 or 1" in capsys.readouterr().err
