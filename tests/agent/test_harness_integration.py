# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import shutil

import pytest

from tests.agent.harness_support import ROOT, load_helper, make_inputs, run_helper
from tests.spec_check.conftest import make_run, ramp_trace_text

GAIN = ROOT / "tests" / "integration" / "fixtures" / "gain.vams"
DECK = ROOT / "tests" / "integration" / "fixtures" / "gain_tran.cir"


def test_real_analyze_and_compile_then_check_on_a_handbuilt_run(tmp_path, capsys):
    helper = load_helper()
    spec, deck, _ = make_inputs(tmp_path, with_reference=False)
    session = tmp_path / "session"
    assert run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck)[0] == 0
    stage = lambda name: run_helper(capsys, helper, "stage", name, "--session", session, "--model", GAIN)
    code, doc, _ = stage("analyze")
    assert code == 0 and doc["envelope"]["status"] == "ok" and doc["harness"]["next_stage"] == "compile"
    code, doc, _ = stage("compile")
    assert code == 0 and doc["envelope"]["stage"] == "backend" and doc["harness"]["next_stage"] == "simulate"
    # The simulator is unavailable here: place a hand-built run where a real simulate would write it.
    run = make_run(tmp_path, ramp_trace_text())
    shutil.copytree(run, session / "attempt-01" / "run")
    state = json.loads((session / "state.json").read_text())
    state["stages"]["simulate"] = "ok"
    (session / "state.json").write_text(json.dumps(state))
    code, doc, _ = stage("check")
    assert code == 0 and doc["harness"]["next"] == "done" and doc["envelope"]["result"]["status"] == "pass"


@pytest.mark.skipif(shutil.which("openvaf") is None or shutil.which("ngspice") is None,
                    reason="openvaf and ngspice are not installed")
def test_real_four_stage_loop(tmp_path, capsys):
    helper = load_helper()
    spec, _, _ = make_inputs(tmp_path, with_reference=False)
    session = tmp_path / "session"
    assert run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", DECK)[0] == 0
    for name in ("analyze", "compile", "simulate"):
        code, doc, _ = run_helper(capsys, helper, "stage", name, "--session", session, "--model", GAIN)
        assert code == 0 and doc["envelope"]["status"] == "ok", (name, doc)
