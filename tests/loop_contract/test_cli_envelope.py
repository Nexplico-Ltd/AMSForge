# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

from amsforge.backends.ngspice import simulate as simulate_module
from amsforge.cli import main
from amsforge.frontend.analyzer import analyze_source
from amsforge.frontend.report import build_report, render_json, render_text
from amsforge.loop_contract.envelope import validate_envelope
from tests.loop_contract.test_adapters import (
    CORPUS, GAIN, MIXED, EVENT_ONLY, PASSING, fake_tools, sim_inputs, write_spec)
from tests.spec_check.conftest import make_run, ramp_trace_text

SYNTAX = CORPUS / "invalid_syntax.vams"


def run_cli(capsys, *argv):
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def assert_envelope(capsys, *argv, status, code):
    rc, out, err = run_cli(capsys, *argv)
    envelope = json.loads(out)
    validate_envelope(envelope)
    assert err == "" and rc == code == envelope["exit_code"] and envelope["status"] == status
    return envelope


# ---- text paths stay exactly as they were (literals captured before wiring) --------------------

def test_analyze_text_and_json_outputs_are_unchanged(capsys):
    report = build_report(analyze_source(SYNTAX), str(SYNTAX))
    assert run_cli(capsys, "analyze", str(SYNTAX)) == (1, render_text(report), "")
    assert run_cli(capsys, "analyze", str(SYNTAX), "--format", "json") == (1, render_json(report), "")


def test_compile_text_failure_and_success_are_unchanged(tmp_path, capsys):
    assert run_cli(capsys, "compile", str(SYNTAX), "--emit-ir", str(tmp_path / "a.json")) == (
        1, "", f"{SYNTAX}:6:15: error: AF1001: invalid syntax\n")
    assert run_cli(capsys, "compile", str(GAIN), "--emit-ir", str(tmp_path / "b.json")) == (0, "", "")


def test_simulate_text_failure_and_success_are_unchanged(tmp_path, capsys, monkeypatch):
    source, deck, _ = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools("openvaf"))
    assert run_cli(capsys, "simulate", str(source), "--testbench", str(deck), "--output-dir", str(tmp_path / "r1")) == (
        1, "", "amsforge simulate: openvaf: compiler rejected model\n")
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    assert run_cli(capsys, "simulate", str(source), "--testbench", str(deck), "--output-dir", str(tmp_path / "r2")) == (0, "", "")


# ---- envelope mode -------------------------------------------------------------------------------

def test_analyze_envelope_through_the_cli(capsys):
    assert assert_envelope(capsys, "analyze", str(GAIN), "--format", "envelope", status="ok", code=0)["stage"] == "analyze"
    assert_envelope(capsys, "analyze", str(SYNTAX), "--format", "envelope", status="failed", code=1)


def test_compile_envelopes_through_the_cli(tmp_path, capsys):
    ir = assert_envelope(capsys, "compile", str(GAIN), "--emit-ir", str(tmp_path / "o.json"), "--format", "envelope",
                         status="ok", code=0)
    assert ir["stage"] == "ir"
    backend = assert_envelope(capsys, "compile", str(GAIN), "--backend", "ngspice", "--output-dir",
                              str(tmp_path / "d"), "--format", "envelope", status="ok", code=0)
    assert backend["stage"] == "backend"
    assert_envelope(capsys, "compile", str(SYNTAX), "--emit-ir", str(tmp_path / "x.json"), "--format", "envelope",
                    status="failed", code=1)


def test_simulate_envelope_through_the_cli(tmp_path, capsys, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    ok = assert_envelope(capsys, "simulate", str(source), "--testbench", str(deck), "--output-dir", str(out),
                         "--format", "envelope", status="ok", code=0)
    assert ok["stage"] == "simulate" and any(a["role"] == "manifest.json" for a in ok["artifacts"])
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools("ngspice"))
    failed = assert_envelope(capsys, "simulate", str(source), "--testbench", str(deck), "--output-dir",
                             str(tmp_path / "r2"), "--format", "envelope", status="failed", code=1)
    assert failed["stage"] == "ngspice" and failed["logs"][0]["excerpt"] == "analysis failed"


def test_check_envelope_and_native_formats(tmp_path, capsys):
    run = make_run(tmp_path, ramp_trace_text())
    spec = write_spec(tmp_path, PASSING)
    envelope = assert_envelope(capsys, "check", "--run", str(run), "--spec", str(spec), "--format", "envelope",
                               status="ok", code=0)
    native_code, native_out, _ = run_cli(capsys, "check", "--run", str(run), "--spec", str(spec))
    assert native_code == 0 and json.loads(native_out) == envelope["result"]
    assert run_cli(capsys, "check", "--run", str(run), "--spec", str(spec), "--format", "native")[1] == native_out


def test_synthetic_loop_validates_every_stage_envelope(tmp_path, capsys):
    stages = []
    for argv in (("analyze", str(GAIN)), ("compile", str(GAIN), "--emit-ir", str(tmp_path / "l.json"))):
        stages.append(assert_envelope(capsys, *argv, "--format", "envelope", status="ok", code=0)["stage"])
    run = make_run(tmp_path, ramp_trace_text())
    stages.append(assert_envelope(capsys, "check", "--run", str(run), "--spec", str(write_spec(tmp_path, PASSING)),
                                  "--format", "envelope", status="ok", code=0)["stage"])
    assert stages == ["analyze", "ir", "check"]


@pytest.mark.parametrize("argv,message", [
    (("analyze", "x.vams", "--project", "p.json"), "amsforge analyze: --format envelope supports only standalone"),
    (("compile", "x.vams", "--emit-ir", "o", "--bridges", "b.json"), "amsforge compile: --format envelope supports only standalone"),
    (("simulate", "x.vams", "--bridges", "b.json", "--testbench", "t", "--output-dir", "o"), "amsforge simulate: --format envelope supports only standalone"),
    (("simulate", "x.vams", "--output-dir", "o"), "amsforge simulate: --testbench is required"),
    (("simulate", "x.vams", "--testbench", "t", "--output-dir", "o", "--until-tick", "5"), "amsforge simulate: --until-tick"),
    (("simulate", "x.vams", "--testbench", "t", "--output-dir", "o", "--event-engine", "python"), "amsforge simulate: --event-engine"),
    (("compile", "x.vams"), "amsforge compile: --emit-ir or --backend ngspice"),
])
def test_unsupported_option_combinations_stay_text_with_exit_two(capsys, argv, message):
    code, out, err = run_cli(capsys, *argv, "--format", "envelope")
    assert (code, out) == (2, "") and err.startswith(message)


def test_event_only_and_mixed_sources_in_simulate(tmp_path, capsys, monkeypatch):
    _, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    code, stdout, err = run_cli(capsys, "simulate", str(EVENT_ONLY), "--testbench", str(deck), "--output-dir", str(out),
                                "--format", "envelope")
    assert (code, stdout) == (2, "") and err.startswith("amsforge simulate: --format envelope supports only pure-analog")
    mixed = assert_envelope(capsys, "simulate", str(MIXED), "--testbench", str(deck), "--output-dir", str(out),
                            "--format", "envelope", status="failed", code=2)
    assert mixed["diagnostics"][0]["code"] == "AF5001"
