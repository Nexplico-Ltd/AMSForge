# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from amsforge.cli import main


EVENT_SOURCE = "module m; integer x; initial begin x = 1; x = x + 2; end endmodule"
ANALOG_SOURCE = "module m; electrical a; analog begin V(a)<+1; end endmodule"
FIXTURES = Path(__file__).parent / "fixtures"


def test_m22_acceptance_independent_initials_are_deterministic(tmp_path):
    source = FIXTURES / "independent_initials.vams"
    outputs = (tmp_path / "first", tmp_path / "second")
    for output in outputs:
        assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 0

    first_run, second_run = (
        {name: (output / name).read_bytes() for name in
         ("model.ir.json", "events.ndjson", "assignments.ndjson")}
        for output in outputs
    )
    assert first_run == second_run
    final_state = json.loads((outputs[0] / "state.json").read_text(encoding="utf-8"))
    assert [(item["name"], item["value"]) for item in final_state["declarations"]] == [
        ("P", 2), ("x", 3), ("y", 4)
    ]
    events = [json.loads(line) for line in first_run["events.ndjson"].splitlines()]
    assignments = [json.loads(line) for line in first_run["assignments.ndjson"].splitlines()]
    assert [(item["event_id"], item["tick"], item["delta"], item["phase"])
            for item in events] == [("p0", 0, 0, "active"), ("p1", 0, 0, "active")]
    assert [(item["process_id"], item["target"], item["value"])
            for item in assignments] == [("p0", "x", 2), ("p0", "x", 3), ("p1", "y", 4)]


def test_m22_acceptance_process_order_conflict_points_to_later_reference(tmp_path, capsys):
    source = FIXTURES / "process_order_conflict.vams"
    output = tmp_path / "result"

    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 1
    assert f"{source}:4:15: error: AF5002: process-order conflict" in capsys.readouterr().err
    assert not output.exists()


def test_compile_emit_ir_routes_event_only_modules(tmp_path, capsys):
    source = tmp_path / "event.vams"
    output = tmp_path / "event.json"
    source.write_text(EVENT_SOURCE, encoding="utf-8")

    assert main(["compile", str(source), "--emit-ir", str(output)]) == 0
    captured = capsys.readouterr()

    assert captured.out == captured.err == ""
    assert json.loads(output.read_text(encoding="utf-8"))["schema_version"] == "1.2"


def test_simulate_publishes_deterministic_event_artifacts(tmp_path, capsys):
    source = tmp_path / "event.vams"
    first, second = tmp_path / "first", tmp_path / "second"
    source.write_text(EVENT_SOURCE, encoding="utf-8")

    for output in (first, second):
        assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 0
    captured = capsys.readouterr()

    expected_names = [
        "assignments.ndjson", "events.ndjson", "manifest.json", "model.ir.json", "state.json"
    ]
    assert captured.out == captured.err == ""
    assert sorted(path.name for path in first.iterdir()) == expected_names
    assert json.loads((first / "state.json").read_text(encoding="utf-8"))["declarations"][0]["value"] == 3
    for name in ("model.ir.json", "events.ndjson", "assignments.ndjson"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert manifest["max_events_per_tick"] == 10_000
    assert manifest["amsforge_version"]
    assert manifest["python_version"]
    manifest_bytes = (first / "manifest.json").read_bytes()
    assert manifest_bytes == (json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":")) + "\n").encode("utf-8")


def test_event_cli_uses_one_source_snapshot_for_routing_execution_and_provenance(
    tmp_path, monkeypatch
):
    from amsforge import cli
    from amsforge.runtime import event_publish

    source, output = tmp_path / "event.vams", tmp_path / "result"
    original_bytes = EVENT_SOURCE.encode("utf-8")
    changed_source = "module m; integer x; initial begin x = 77; end endmodule"
    source.write_bytes(original_bytes)
    original_read_bytes = Path.read_bytes
    original_cli_analyze = cli.analyze_text
    source_reads = []
    cli_analyses = []
    publisher_analyses = []

    def tracked_cli_analyze(text, path):
        result = original_cli_analyze(text, path)
        cli_analyses.append(result)
        return result

    def tracked_publisher_analyze(*args, **kwargs):
        publisher_analyses.append((args, kwargs))
        return original_cli_analyze(*args, **kwargs)

    def tracked_read_bytes(path, *args, **kwargs):
        if path == source:
            source_reads.append("bytes")
            data = original_read_bytes(path, *args, **kwargs)
            source.write_text(changed_source, encoding="utf-8")
            return data
        return original_read_bytes(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", tracked_read_bytes)
    monkeypatch.setattr(cli, "analyze_text", tracked_cli_analyze)
    monkeypatch.setattr(event_publish, "analyze_text", tracked_publisher_analyze)

    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 0

    assert source_reads == ["bytes"]
    assert len(cli_analyses) == 1
    assert publisher_analyses == []
    state = json.loads((output / "state.json").read_text(encoding="utf-8"))
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert state["declarations"][0]["value"] == 3
    assert manifest["source_sha256"] == hashlib.sha256(original_bytes).hexdigest()


def test_event_simulation_rejects_testbench_and_preserves_destination(tmp_path, capsys):
    source, output = tmp_path / "event.vams", tmp_path / "result"
    source.write_text(EVENT_SOURCE, encoding="utf-8")
    output.mkdir()
    sentinel = output / "keep"
    sentinel.write_bytes(b"original")

    assert main([
        "simulate", "--event-engine", "python", str(source), "--testbench", str(tmp_path / "deck.cir"),
        "--output-dir", str(output),
    ]) == 2
    captured = capsys.readouterr()
    assert "--testbench is not accepted" in captured.err
    assert sentinel.read_bytes() == b"original"


def test_event_simulation_rejects_existing_destination_without_modifying_it(tmp_path):
    from amsforge.runtime.event_publish import run_event_simulation

    source, output = tmp_path / "event.vams", tmp_path / "result"
    source.write_text(EVENT_SOURCE, encoding="utf-8")
    output.mkdir()
    sentinel = output / "keep"
    sentinel.write_bytes(b"original")

    with pytest.raises(FileExistsError):
        run_event_simulation(source, output)
    assert sentinel.read_bytes() == b"original"
    assert list(tmp_path.glob(".result.amsforge-*")) == []


def test_event_simulation_preserves_destination_created_during_publication(
    tmp_path, monkeypatch
):
    from amsforge.backends.ngspice.publish import _publish_new_directory
    from amsforge.runtime import event_publish

    source, output = tmp_path / "event.vams", tmp_path / "result"
    source.write_text(EVENT_SOURCE, encoding="utf-8")

    def race_create_destination(staging: Path, destination: Path) -> None:
        destination.mkdir()
        (destination / "owner.bin").write_bytes(b"created concurrently")
        _publish_new_directory(staging, destination)

    monkeypatch.setattr(event_publish, "_publish_new_directory", race_create_destination)
    with pytest.raises(FileExistsError):
        event_publish.run_event_simulation(source, output, event_engine='python')

    assert (output / "owner.bin").read_bytes() == b"created concurrently"
    assert list(tmp_path.glob(".result.amsforge-*")) == []


def test_analog_simulation_requires_testbench(tmp_path, capsys):
    source, output = tmp_path / "analog.vams", tmp_path / "result"
    source.write_text(ANALOG_SOURCE, encoding="utf-8")

    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 2
    assert "--testbench is required" in capsys.readouterr().err
    assert not output.exists()


def test_mixed_domain_event_simulation_is_rejected_without_publication(tmp_path, capsys):
    source, output = tmp_path / "mixed.vams", tmp_path / "result"
    source.write_text(
        "module m; integer x; electrical a; initial begin x = 1; end "
        "analog begin V(a)<+1; end endmodule",
        encoding="utf-8",
    )

    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 2
    assert "mixed-domain" in capsys.readouterr().err
    assert not output.exists()


def test_event_simulation_uninitialized_read_is_source_located_and_unpublished(tmp_path, capsys):
    source, output = tmp_path / "bad.vams", tmp_path / "result"
    source.write_text(
        "module m; integer x; integer y; initial begin y = x + 1; end endmodule",
        encoding="utf-8",
    )

    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 1
    captured = capsys.readouterr()
    assert f"{source}:1:" in captured.err
    assert "uninitialized value x" in captured.err
    assert not output.exists()
    assert list(tmp_path.glob(".result.amsforge-*")) == []


@pytest.mark.parametrize("source_text, expected", [
    ("module m; integer x; initial x = ; endmodule", "AF1001: invalid syntax"),
    ("module m; integer x; endmodule", "no executable process"),
])
def test_simulate_reports_source_error_before_analog_testbench_check(tmp_path, capsys, source_text, expected):
    source, output = tmp_path / "bad.vams", tmp_path / "result"
    source.write_text(source_text, encoding="utf-8")
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 1
    error = capsys.readouterr().err
    assert f"{source}:1:" in error
    assert expected in error
    assert "--testbench is required" not in error
    assert not output.exists()


def test_scheduler_failure_is_cli_diagnostic_and_does_not_publish(tmp_path, capsys, monkeypatch):
    from amsforge.runtime import event_executor
    from amsforge.runtime.scheduler import EventScheduler

    source, output = tmp_path / "event.vams", tmp_path / "result"
    source.write_text(
        "module m; integer x, y; initial x = 1; initial y = 2; endmodule", encoding="utf-8")
    monkeypatch.setattr(event_executor, "EventScheduler",
                        lambda max_events_per_tick: EventScheduler(max_events_per_tick=1))
    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 1
    error = capsys.readouterr().err
    assert f"{source}:1:" in error
    assert "AF5101: dispatch limit exceeded" in error
    assert not output.exists()
    assert list(tmp_path.glob(".result.amsforge-*")) == []
