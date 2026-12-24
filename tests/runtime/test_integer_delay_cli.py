# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

from amsforge.cli import main


FIXTURE = Path(__file__).parent / "fixtures/integer_delays.vams"


def test_integer_delay_cli_artifacts_are_deterministic(tmp_path):
    outputs = (tmp_path / "first", tmp_path / "second")
    for output in outputs:
        assert main(["simulate", "--event-engine", "python", str(FIXTURE), "--output-dir", str(output)]) == 0
    first, second = outputs
    state = json.loads((first / "state.json").read_text(encoding="utf-8"))
    assignments = [json.loads(line) for line in (first / "assignments.ndjson").read_text().splitlines()]
    assert state["tick"] == 5
    assert {item["name"]: item["value"] for item in state["declarations"]} == {"x": 2, "y": 2}
    assert [item["tick"] for item in assignments] == [2, 2, 5]
    for name in ("model.ir.json", "events.ndjson", "assignments.ndjson"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    assert json.loads((first / "model.ir.json").read_text())["schema_version"] == "1.3"


def test_compile_emits_schema_13_for_delay(tmp_path):
    output = tmp_path / "model.ir.json"
    assert main(["compile", str(FIXTURE), "--emit-ir", str(output)]) == 0
    assert json.loads(output.read_text())["schema_version"] == "1.3"


@pytest.mark.parametrize("body", ["#P x = 1;", "#1 begin x[0] <= 1; end"])
def test_invalid_delay_or_body_does_not_publish(tmp_path, capsys, body):
    source = tmp_path / "invalid.vams"
    source.write_text(f"module m; integer x; initial {body} endmodule", encoding="utf-8")
    output = tmp_path / "result"
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) != 0
    assert str(source) in capsys.readouterr().err
    assert not output.exists()
