# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

from amsforge.cli import main
from tests.compat.cli_surface import STABLE_COMMANDS, capture_surface, diff_surface
from tests.spec_check.conftest import make_run, ramp_trace_text
from tests.spec_check.test_commands import FAILING, PASSING, write_spec

SNAPSHOT = Path(__file__).with_name("cli_surface.json")


def test_surface_matches_the_snapshot():
    problems = diff_surface(json.loads(SNAPSHOT.read_text()), capture_surface())
    assert problems == [], "stable CLI surface changed:\n" + "\n".join(problems)


def test_surface_diff_names_a_removed_option():
    snapshot = json.loads(SNAPSHOT.read_text())
    snapshot["check"]["--gone"] = []
    snapshot["analyze"]["--format"] = ["text", "json", "envelope", "yaml"]
    problems = "\n".join(diff_surface(snapshot, capture_surface()))
    assert "check: removed option --gone" in problems
    assert "analyze: --format lost choice yaml" in problems


def test_snapshot_lists_the_documented_options():
    snapshot = json.loads(SNAPSHOT.read_text())
    assert {"--emit-ir", "--backend", "--output-dir", "--format"} <= set(snapshot["compile"])
    assert {"--testbench", "--output-dir", "--format"} <= set(snapshot["simulate"])
    assert {"--run", "--spec", "--expect-spec-sha256", "--format"} <= set(snapshot["check"])
    assert {"--dest", "--name"} <= set(snapshot["skill install"])
    assert snapshot["check"]["--format"] == ["envelope", "native"]


@pytest.mark.parametrize("command", STABLE_COMMANDS)
def test_stable_commands_reject_unknown_options_with_exit_2(command):
    assert main([*command.split(), "--no-such-option"]) == 2


def test_documented_check_exit_codes(tmp_path):
    run = make_run(tmp_path, ramp_trace_text())
    def code(*requirements):
        return main(["check", "--run", str(run), "--spec", str(write_spec(tmp_path, *requirements))])
    assert code(PASSING) == 0
    assert code(FAILING) == 1
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert main(["check", "--run", str(run), "--spec", str(bad)]) == 2


def test_skill_list_exits_0():
    assert main(["skill", "list"]) == 0
