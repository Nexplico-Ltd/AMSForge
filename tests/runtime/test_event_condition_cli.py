# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

from amsforge.cli import main


def test_documented_conditional_fixture_supports_compile_and_simulate(tmp_path, capsys):
    source = Path(__file__).parent / "fixtures" / "event_conditionals.vams"
    ir_output = tmp_path / "conditional.ir.json"
    run_output = tmp_path / "conditional-run"

    assert main(["compile", str(source), "--emit-ir", str(ir_output)]) == 0
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(run_output)]) == 0
    assert capsys.readouterr().err == ""
    assert json.loads(ir_output.read_text())["schema_version"] == "1.5"
    state = json.loads((run_output / "state.json").read_text())
    assert {item["name"]: item["value"] for item in state["declarations"]} == {
        "LIMIT": 2, "count": 1, "result": 7,
    }


def test_conditional_cli_is_deterministic_and_publishes_only_selected_branch(tmp_path, capsys):
    source = tmp_path / "conditional.vams"
    source.write_text(
        "module m; integer x,y; initial begin x=0; if (x==0) x<=1; "
        "#0 case (x) 1: y=7; default: y=8; endcase end endmodule",
        encoding="utf-8",
    )
    first, second = tmp_path / "first", tmp_path / "second"
    for output in (first, second):
        assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 0
    assert capsys.readouterr().err == ""
    assert json.loads((first / "model.ir.json").read_text())["schema_version"] == "1.5"
    state = json.loads((first / "state.json").read_text())
    assert {item["name"]: item["value"] for item in state["declarations"]} == {"x": 1, "y": 7}
    for name in ("model.ir.json", "events.ndjson", "assignments.ndjson"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    assignments = [json.loads(line) for line in (first / "assignments.ndjson").read_text().splitlines()]
    assert [(item["target"], item["value"]) for item in assignments] == [("x", 0), ("x", 1), ("y", 7)]


@pytest.mark.parametrize(("source_text", "message"), [
    (
        "module m; parameter integer A=1,B=1; integer x; "
        "initial case (x) A: x=1; B: x=2; endcase endmodule",
        "duplicate case label",
    ),
    (
        "module m; integer x; initial case (x) default: x=1; default: x=2; endcase endmodule",
        "more than one default",
    ),
    (
        "module m; real x; integer y; initial case (x) 0: y=1; endcase endmodule",
        "case selector must be integer",
    ),
    (
        "module m; integer x,y; initial if (x) y=1; endmodule",
        "uninitialized value x",
    ),
])
def test_conditional_cli_failures_are_located_and_unpublished(tmp_path, capsys, source_text, message):
    source, output = tmp_path / "invalid.vams", tmp_path / "result"
    source.write_text(source_text, encoding="utf-8")
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 1
    error = capsys.readouterr().err
    assert f"{source}:1:" in error
    assert message in error
    assert not output.exists()
    assert list(tmp_path.glob(".result.amsforge-*")) == []
