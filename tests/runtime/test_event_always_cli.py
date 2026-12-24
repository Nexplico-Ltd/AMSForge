# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from amsforge.cli import main


FIXTURE = Path(__file__).parent / "fixtures" / "recurring_always.vams"
ARTIFACTS = (
    "model.ir.json",
    "events.ndjson",
    "assignments.ndjson",
    "state.json",
    "manifest.json",
)


def test_recurring_always_compiles_without_simulation_boundary(tmp_path, capsys):
    output = tmp_path / "recurring.ir.json"

    assert main(["compile", str(FIXTURE), "--emit-ir", str(output)]) == 0
    assert capsys.readouterr().err == ""
    assert json.loads(output.read_text(encoding="utf-8"))["schema_version"] == "1.6"


@pytest.mark.parametrize("until_tick", ["0", "2", "10"])
def test_recurring_always_simulates_with_inclusive_boundary(
    tmp_path, capsys, until_tick
):
    output = tmp_path / f"run-{until_tick}"

    assert main([
        "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", until_tick,
        "--output-dir", str(output),
    ]) == 0
    assert capsys.readouterr().err == ""
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["until_tick"] == int(until_tick)
    assignments = [
        json.loads(line)
        for line in (output / "assignments.ndjson").read_text(encoding="utf-8").splitlines()
    ]
    assert all(item["tick"] <= int(until_tick) for item in assignments)
    assert (output / "state.json").exists()


def test_recurring_always_requires_boundary_before_publication(tmp_path, capsys):
    output = tmp_path / "run"

    assert main(["simulate", "--event-engine", "python", str(FIXTURE), "--output-dir", str(output)]) == 2
    assert "--until-tick is required" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("value", ["-1", "+2", "2.0", "true", "２"])
def test_until_tick_rejects_non_ascii_decimal_before_publication(
    tmp_path, capsys, value
):
    output = tmp_path / "run"

    assert main([
        "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", value,
        "--output-dir", str(output),
    ]) == 2
    assert "--until-tick must be a nonnegative decimal integer" in capsys.readouterr().err
    assert not output.exists()
    assert list(tmp_path.glob(".run.amsforge-*")) == []


def test_until_tick_rejects_python_integer_conversion_limit(tmp_path, capsys):
    digit_limit = sys.get_int_max_str_digits()
    if digit_limit == 0:
        pytest.skip("Python integer string conversion limit is disabled")
    output = tmp_path / "run"
    value = "9" * (digit_limit + 1)

    assert main([
        "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", value,
        "--output-dir", str(output),
    ]) == 2
    error = capsys.readouterr().err
    assert "--until-tick exceeds Python's integer conversion limit" in error
    assert str(digit_limit) in error
    assert not output.exists()
    assert list(tmp_path.glob(".run.amsforge-*")) == []


def test_analog_simulation_rejects_boundary_flag(tmp_path, capsys):
    source = tmp_path / "analog.vams"
    output = tmp_path / "run"
    source.write_text(
        "module m; electrical a; analog begin V(a)<+1; end endmodule",
        encoding="utf-8",
    )

    assert main([
        "simulate", "--event-engine", "python", str(source), "--until-tick", "2",
        "--testbench", str(tmp_path / "deck.cir"), "--output-dir", str(output),
    ]) == 2
    assert "--until-tick is only accepted for event-only simulation" in capsys.readouterr().err
    assert not output.exists()


def test_until_tick_is_optional_for_initial_and_omitted_from_legacy_manifest(
    tmp_path, capsys
):
    source = tmp_path / "initial.vams"
    output = tmp_path / "run"
    source.write_text(
        "module m; integer x; initial begin #2 x=1; end endmodule",
        encoding="utf-8",
    )

    assert main(["simulate", "--event-engine", "python", str(source), "--output-dir", str(output)]) == 0
    assert capsys.readouterr().err == ""
    manifest_bytes = (output / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    assert "until_tick" not in manifest
    assert manifest_bytes == (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def test_repeated_recurring_runs_publish_identical_artifact_bytes(tmp_path, capsys):
    first, second = tmp_path / "first", tmp_path / "second"

    for output in (first, second):
        assert main([
            "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", "10",
            "--output-dir", str(output),
        ]) == 0
    assert capsys.readouterr().err == ""
    assert {
        name: (first / name).read_bytes() for name in ARTIFACTS
    } == {
        name: (second / name).read_bytes() for name in ARTIFACTS
    }


def test_late_uninitialized_read_does_not_publish(tmp_path, capsys):
    source, output = tmp_path / "uninitialized.vams", tmp_path / "run"
    source.write_text(
        "module m; integer x,y; always begin #2 y=x; #3 x=1; end endmodule",
        encoding="utf-8",
    )

    assert main([
        "simulate", "--event-engine", "python", str(source), "--until-tick", "10", "--output-dir", str(output),
    ]) == 1
    error = capsys.readouterr().err
    assert f"{source}:1:" in error
    assert "uninitialized value x" in error
    assert not output.exists()
    assert list(tmp_path.glob(".run.amsforge-*")) == []


def test_existing_destination_is_preserved(tmp_path, capsys):
    output = tmp_path / "run"
    output.mkdir()
    sentinel = output / "keep.bin"
    sentinel.write_bytes(b"original")

    assert main([
        "simulate", "--event-engine", "python", str(FIXTURE), "--until-tick", "2", "--output-dir", str(output),
    ]) == 1
    assert "already exists" in capsys.readouterr().err
    assert sentinel.read_bytes() == b"original"
    assert sorted(path.name for path in output.iterdir()) == ["keep.bin"]
