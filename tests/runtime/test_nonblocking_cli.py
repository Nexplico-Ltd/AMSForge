# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""CLI acceptance tests for the M2.4 event-only nonblocking subset."""

import json
from pathlib import Path

import pytest

from amsforge.cli import main


FIXTURE = Path(__file__).parent / "fixtures/nonblocking_assignments.vams"


def test_nonblocking_cli_artifacts_are_deterministic(tmp_path):
    outputs = (tmp_path / "first", tmp_path / "second")
    for output in outputs:
        assert main(["simulate", "--event-engine", "python", str(FIXTURE), "--output-dir", str(output)]) == 0

    first, second = outputs
    state = json.loads((first / "state.json").read_text(encoding="utf-8"))
    assert {item["name"]: item["value"] for item in state["declarations"]} == {
        "x": 1, "y": 1,
    }
    assignments = [
        json.loads(line) for line in (first / "assignments.ndjson").read_text().splitlines()
    ]
    assert [(item["target"], item["delta"], item["value"]) for item in assignments] == [
        ("x", 0, 0), ("y", 0, 0), ("x", 0, 1), ("y", 1, 1),
    ]
    events = [json.loads(line) for line in (first / "events.ndjson").read_text().splitlines()]
    assert sum(item["phase"] == "nonblocking-update" for item in events) == 1
    assert json.loads((first / "model.ir.json").read_text())["schema_version"] == "1.4"
    for name in ("model.ir.json", "events.ndjson", "assignments.ndjson"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_compile_emits_schema_14_for_nonblocking_source(tmp_path):
    output = tmp_path / "model.ir.json"
    assert main(["compile", str(FIXTURE), "--emit-ir", str(output)]) == 0
    assert json.loads(output.read_text())["schema_version"] == "1.4"


@pytest.mark.parametrize("body,expected", [
    ("x <= y;", "uninitialized value y"),
    ("x[0] <= 1;", "indexed assignment target is unsupported"),
])
def test_invalid_nonblocking_source_is_located_and_unpublished(
    tmp_path, capsys, body, expected
):
    source = tmp_path / "bad.vams"
    source.write_text(
        f"module m; integer x, y; initial {body} endmodule", encoding="utf-8"
    )
    fresh = tmp_path / "fresh"
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(fresh)]) == 1
    diagnostic = capsys.readouterr().err
    assert f"{source}:1:" in diagnostic
    assert expected in diagnostic
    assert not fresh.exists()

    existing = tmp_path / "existing"
    existing.mkdir()
    sentinel = existing / "keep"
    sentinel.write_bytes(b"original")
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(existing)]) == 1
    assert sentinel.read_bytes() == b"original"
    assert sorted(path.name for path in existing.iterdir()) == ["keep"]
    assert list(tmp_path.glob(".existing.amsforge-*")) == []


def test_pending_nba_dispatch_limit_does_not_publish(tmp_path, capsys, monkeypatch):
    from amsforge.runtime import event_executor
    from amsforge.runtime.scheduler import EventScheduler

    monkeypatch.setattr(
        event_executor, "EventScheduler",
        lambda max_events_per_tick: EventScheduler(max_events_per_tick=1),
    )
    output = tmp_path / "result"
    assert main(["simulate", "--event-engine", "python", str(FIXTURE), "--output-dir", str(output)]) == 1
    error = capsys.readouterr().err
    assert f"{FIXTURE}:5:" in error
    assert "AF5101: dispatch limit exceeded" in error
    assert not output.exists()
    assert list(tmp_path.glob(".result.amsforge-*")) == []
