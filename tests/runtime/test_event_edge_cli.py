# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import json
from pathlib import Path

from amsforge.cli import main


FIXTURE = Path(__file__).parent / "fixtures" / "edge_clock.vams"
ARTIFACTS = (
    "model.ir.json",
    "events.ndjson",
    "assignments.ndjson",
    "state.json",
    "manifest.json",
)


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_edge_clock_compiles_schema_17_with_inspectable_triggers(tmp_path, capsys):
    output = tmp_path / "edge_clock.ir.json"

    assert main(["compile", str(FIXTURE), "--emit-ir", str(output)]) == 0
    assert capsys.readouterr().err == ""
    module = json.loads(output.read_text(encoding="utf-8"))
    assert module["schema_version"] == "1.7"
    assert [process["trigger"]["edge"] if process["trigger"] else None
            for process in module["event_processes"]] == [None, "posedge", "negedge"]
    assert [process["trigger"]["symbol"] for process in module["event_processes"][1:]] == [
        "clk", "clk"
    ]


def test_edge_always_requires_boundary_before_publication(tmp_path, capsys):
    output = tmp_path / "run"

    assert main(["simulate", "--event-engine", "python", str(FIXTURE), "--output-dir", str(output)]) == 2
    assert "--until-tick is required" in capsys.readouterr().err
    assert not output.exists()
    assert list(tmp_path.glob(".run.amsforge-*")) == []


def test_finite_edge_run_publishes_expected_state_and_traces(tmp_path, capsys):
    output = tmp_path / "run"

    assert main([
        "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", "4", "--output-dir", str(output),
    ]) == 0
    assert capsys.readouterr().err == ""
    state = json.loads((output / "state.json").read_text(encoding="utf-8"))
    values = {item["name"]: item["value"] for item in state["declarations"]}
    assert values == {"clk": 1, "rising_count": 1, "falling_count": 1}
    assert state["tick"] == 4

    module = json.loads((output / "model.ir.json").read_text(encoding="utf-8"))
    processes = {process["id"]: process for process in module["event_processes"]}
    event_trace = records(output / "events.ndjson")
    assignment_trace = records(output / "assignments.ndjson")
    assert [(item["tick"], item["delta"], item["phase"], item["event_id"])
            for item in event_trace] == [
        (0, 0, "active", "p0"),
        (1, 0, "active", "p0"), (1, 0, "active", "p2"),
        (2, 0, "active", "p0"), (2, 0, "active", "p1"),
        (3, 0, "active", "p0"), (3, 0, "active", "p2"),
        (4, 0, "active", "p0"), (4, 0, "active", "p1"),
    ]
    assert [(item["tick"], item["target"], item["value"])
            for item in assignment_trace] == [
        (0, "clk", 1), (1, "clk", 0), (1, "falling_count", 1),
        (2, "clk", 1), (2, "rising_count", 1),
        (3, "clk", 0), (3, "falling_count", 1),
        (4, "clk", 1), (4, "rising_count", 1),
    ]
    assert processes["p1"]["trigger"]["edge"] == "posedge"
    assert processes["p2"]["trigger"]["edge"] == "negedge"
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["until_tick"] == 4
    assert sorted(path.name for path in output.iterdir()) == sorted(ARTIFACTS)


def test_repeated_edge_runs_have_identical_artifact_bytes(tmp_path, capsys):
    first, second = tmp_path / "first", tmp_path / "second"
    for output in (first, second):
        assert main([
            "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", "4", "--output-dir", str(output),
        ]) == 0
    assert capsys.readouterr().err == ""
    assert {name: (first / name).read_bytes() for name in ARTIFACTS} == {
        name: (second / name).read_bytes() for name in ARTIFACTS
    }


def test_existing_edge_run_destination_is_preserved(tmp_path, capsys):
    output = tmp_path / "run"
    output.mkdir()
    sentinel = output / "keep.bin"
    sentinel.write_bytes(b"original")

    assert main([
        "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", "4", "--output-dir", str(output),
    ]) == 1
    assert "already exists" in capsys.readouterr().err
    assert sentinel.read_bytes() == b"original"
    assert sorted(path.name for path in output.iterdir()) == ["keep.bin"]
    assert list(tmp_path.glob(".run.amsforge-*")) == []


def test_nonbinary_watched_nba_at_boundary_fails_atomically(tmp_path, capsys):
    source = tmp_path / "nonbinary_edge.vams"
    source_text = (
        "module m; integer clk, sink; "
        "initial begin clk=0; #1 clk<=2; end "
        "always @(posedge clk) sink=1; endmodule"
    )
    source.write_text(source_text, encoding="utf-8")
    output = tmp_path / "run"

    assert main([
        "simulate", "--event-engine", "python", str(source), "--until-tick", "1", "--output-dir", str(output),
    ]) == 1
    error = capsys.readouterr().err
    assignment_column = source_text.index("clk<=2") + 1
    assert f"{source}:1:{assignment_column}:" in error
    assert "binary 0 or 1" in error
    assert not output.exists()
    assert list(tmp_path.glob(".run.amsforge-*")) == []
