# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import dataclasses
import hashlib
import itertools
import json
from pathlib import Path

import pytest

from amsforge.frontend.analyzer import analyze_source
from amsforge.frontend.report import build_report, render_json
from amsforge.loop_contract import adapters
from amsforge.loop_contract.adapters import analyze_envelope, check_envelope
from amsforge.loop_contract.envelope import validate_envelope
from tests.spec_check.conftest import make_run, ramp_trace_text

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "tests" / "frontend" / "corpus"
GAIN = ROOT / "tests" / "integration" / "fixtures" / "gain.vams"
WINDOW = {"from": "0", "to": "3"}
PASSING = {"id": "peak", "kind": "max_value", "signal": "v(out)", "window": WINDOW, "min": 1.9, "max": 2.1}
FAILING = {"id": "low", "kind": "max_value", "signal": "v(out)", "window": WINDOW, "max": 1.0}
ERRORING = {**PASSING, "id": "typo", "signal": "V(out)"}


def test_analyze_supported_source_is_ok_and_embeds_the_native_report():
    envelope, code = analyze_envelope(str(GAIN))
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], envelope["exit_code"], code) == ("ok", "analyze", 0, 0)
    assert envelope["result"] == json.loads(render_json(build_report(analyze_source(GAIN), str(GAIN))))
    assert envelope["diagnostics"] == []


def test_analyze_deferred_source_is_failed_although_the_exit_code_is_zero(monkeypatch):
    real = adapters.build_report
    monkeypatch.setattr(adapters, "build_report", lambda *a: dataclasses.replace(real(*a), status="deferred"))
    envelope, code = analyze_envelope(str(GAIN))
    assert (envelope["status"], envelope["exit_code"], code) == ("failed", 0, 0)


def test_analyze_syntax_error_is_failed_with_the_code_and_span_of_the_report():
    envelope, code = analyze_envelope(str(CORPUS / "invalid_syntax.vams"))
    validate_envelope(envelope)
    assert (envelope["status"], code) == ("failed", 1)
    first = envelope["diagnostics"][0]
    native = envelope["result"]["diagnostics"][0]
    assert first["code"] == native["code"] == "AF1001" and first["origin"] == "frontend"
    assert first["span"] == native["source_span"] and first["message"] == native["message"]


def test_analyze_missing_source_is_an_error_with_af7001():
    envelope, code = analyze_envelope("/nonexistent/source.vams")
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], code) == ("error", "analyze", 1)
    assert [d["code"] for d in envelope["diagnostics"]] == ["AF7001"] and envelope["result"] is None


def write_spec(tmp_path, *requirements):
    path = tmp_path / "check.json"
    path.write_text(json.dumps({"schema_version": "1.0", "requirements": list(requirements)}))
    return path


_RUNS = itertools.count()


def run_check(tmp_path, *requirements, **options):
    run = make_run(tmp_path, ramp_trace_text(), name=f"run{next(_RUNS)}")
    envelope, code = check_envelope(run, write_spec(tmp_path, *requirements),
                                    expect_spec_sha256=options.get("expect"), output=options.get("output"))
    validate_envelope(envelope)
    return envelope, code


def test_check_pass_fail_and_error_map_to_ok_failed_error(tmp_path):
    ok, ok_code = run_check(tmp_path, PASSING)
    assert (ok["status"], ok["stage"], ok_code, ok["diagnostics"]) == ("ok", "check", 0, [])
    assert ok["result"]["status"] == "pass"
    failed, failed_code = run_check(tmp_path, FAILING)
    assert (failed["status"], failed_code) == ("failed", 1)
    errored, errored_code = run_check(tmp_path, ERRORING)
    assert (errored["status"], errored_code) == ("error", 2) and errored["result"]["status"] == "error"


def test_check_input_error_is_an_error_without_a_result(tmp_path):
    run = make_run(tmp_path, ramp_trace_text())
    bad = tmp_path / "check.json"
    bad.write_text("{}")
    envelope, code = check_envelope(run, bad, expect_spec_sha256=None, output=None)
    validate_envelope(envelope)
    assert (envelope["status"], code, envelope["result"]) == ("error", 2, None)
    assert [(d["code"], d["origin"]) for d in envelope["diagnostics"]] == [("CHK-SPEC-INVALID", "check")]


def test_check_output_file_is_listed_as_an_artifact(tmp_path):
    target = tmp_path / "result.json"
    envelope, code = run_check(tmp_path, PASSING, output=target)
    run = tmp_path / f"run{next(_RUNS) - 1}"
    assert code == 0 and envelope["artifacts"] == [
        {"role": "result", "path": str(target), "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}]
    again, again_code = check_envelope(run, tmp_path / "check.json", expect_spec_sha256=None, output=target)
    assert (again["status"], again_code, again["diagnostics"][0]["code"]) == ("error", 2, "CHK-OUTPUT")


# ---- compile and simulate -------------------------------------------------------------------

import subprocess

from amsforge.backends.ngspice import simulate as simulate_module
from amsforge.backends.ngspice.lower import BackendLoweringError
from amsforge.cli import main
from amsforge.loop_contract.adapters import (
    EnvelopeUnsupported, classify_exception, compile_backend_envelope, compile_ir_envelope, simulate_envelope)
from amsforge.loop_contract.envelope import render_envelope

SYNTAX_ERROR = CORPUS / "invalid_syntax.vams"
MIXED = ROOT / "tests" / "integration" / "fixtures" / "mixed_rc_feedback.vams"
EVENT_ONLY = ROOT / "tests" / "runtime" / "fixtures" / "independent_initials.vams"
ANALOG = "module m(a); output a; electrical a; analog begin V(a)<+1; end endmodule"
DECK = (".model af_instance af_model\nVstim af_port0 0 1\nN1 af_port0 af_instance\n"
        ".control\npre_osdi model.osdi\ntran 1n 2n\n.endc\n.end\n")


def text_error_line(capsys):
    return capsys.readouterr().err.splitlines()[0]


def assert_matches_text_path(envelope, line):
    first = envelope["diagnostics"][0]
    span = first["span"]
    assert line.startswith(f"{span['file']}:{span['start_line']}:{span['start_column']}: error: {first['code']}:")


def test_compile_ir_success_lists_the_written_file(tmp_path):
    out = tmp_path / "out.ir.json"
    envelope, code = compile_ir_envelope(str(GAIN), str(out))
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], code) == ("ok", "ir", 0)
    assert envelope["artifacts"] == [{"role": "ir", "path": str(out),
                                      "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}]


@pytest.mark.parametrize("source,expected_code", [(SYNTAX_ERROR, "AF1001"), (MIXED, "AF5001")])
def test_compile_ir_source_failures_match_the_text_path(tmp_path, capsys, source, expected_code):
    envelope, code = compile_ir_envelope(str(source), str(tmp_path / "a.json"))
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], code) == ("failed", "ir", 1)
    assert envelope["diagnostics"][0]["code"] == expected_code and envelope["artifacts"] == []
    assert main(["compile", str(source), "--emit-ir", str(tmp_path / "b.json")]) == 1
    assert_matches_text_path(envelope, text_error_line(capsys))


def test_compile_ir_unwritable_destination_is_an_output_error(tmp_path):
    target = tmp_path / "taken"
    target.mkdir()
    envelope, code = compile_ir_envelope(str(GAIN), str(target))
    assert (envelope["status"], envelope["stage"], code) == ("error", "output", 1)
    assert envelope["diagnostics"][0]["code"] == "AF7005" and target.is_dir()


def test_compile_ir_missing_source_is_an_error(tmp_path):
    envelope, code = compile_ir_envelope("/nonexistent/x.vams", str(tmp_path / "o.json"))
    assert (envelope["status"], code, envelope["diagnostics"][0]["code"]) == ("error", 1, "AF7001")


def test_compile_backend_success_lists_both_artifacts(tmp_path):
    out = tmp_path / "backend"
    envelope, code = compile_backend_envelope(str(GAIN), str(out))
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], code) == ("ok", "backend", 0)
    assert [(a["role"], a["sha256"]) for a in envelope["artifacts"]] == [
        (name, hashlib.sha256((out / name).read_bytes()).hexdigest()) for name in ("model.cir", "model.va")]


def test_compile_backend_failures(tmp_path, monkeypatch):
    envelope, code = compile_backend_envelope(str(SYNTAX_ERROR), str(tmp_path / "x"))
    assert (envelope["status"], code, envelope["diagnostics"][0]["code"]) == ("failed", 1, "AF1001")
    existing = tmp_path / "exists"
    existing.mkdir()
    envelope, code = compile_backend_envelope(str(GAIN), str(existing))
    assert (envelope["status"], envelope["stage"], envelope["diagnostics"][0]["code"]) == ("error", "output", "AF7005")
    from amsforge.frontend.analyzer import analyze_source as _analyze
    from amsforge.ir.build import build_analog_ir
    module_span = build_analog_ir(_analyze(GAIN)).span
    def boom(path):
        raise BackendLoweringError("cannot lower", module_span)
    monkeypatch.setattr(adapters, "render_backend_source", boom)
    envelope, code = compile_backend_envelope(str(GAIN), str(tmp_path / "y"))
    assert (envelope["status"], code, envelope["diagnostics"][0]["code"], envelope["diagnostics"][0]["origin"]) == (
        "failed", 1, "AF6001", "lowering")
    assert envelope["diagnostics"][0]["span"]["file"] == module_span.path


def sim_inputs(tmp_path):
    source, deck = tmp_path / "m.vams", tmp_path / "testbench.cir"
    source.write_text(ANALOG)
    deck.write_text(DECK)
    return source, deck, tmp_path / "result"


def fake_tools(failure=None, noisy=""):
    def run(args, *, cwd, text, capture_output, check):
        tool = args[0]
        if args[-1] == "--version":
            return subprocess.CompletedProcess(args, 0, "openvaf 23.5.0\n" if tool == "openvaf" else "ngspice-44.2\n", "")
        if failure == "missing" and tool == "openvaf":
            raise FileNotFoundError("openvaf not found")
        if tool == "openvaf":
            if failure == "openvaf":
                return subprocess.CompletedProcess(args, 1, "ov out", "compiler rejected model")
            (Path(cwd) / "model.osdi").write_bytes(b"osdi")
            return subprocess.CompletedProcess(args, 0, "built\n", "")
        if failure == "ngspice":
            return subprocess.CompletedProcess(args, 1, "", noisy or "analysis failed")
        (Path(cwd) / "trace.dat").write_text("time v(a)\n0 1\n")
        return subprocess.CompletedProcess(args, 0, "No. of Data Rows : 2\n", "")
    return run


def test_simulate_success_lists_every_run_file(tmp_path, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    envelope, code = simulate_envelope(str(source), str(deck), str(out))
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], code, envelope["logs"]) == ("ok", "simulate", 0, [])
    roles = [a["role"] for a in envelope["artifacts"]]
    assert roles == sorted(p.name for p in out.iterdir()) and "manifest.json" in roles and "trace.dat" in roles
    assert all(a["path"] == str(out / a["role"]) for a in envelope["artifacts"])


def test_openvaf_failure_returns_log_excerpts_and_publishes_nothing(tmp_path, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools("openvaf"))
    envelope, code = simulate_envelope(str(source), str(deck), str(out))
    validate_envelope(envelope)
    assert (envelope["status"], envelope["stage"], code) == ("failed", "openvaf", 1)
    assert envelope["diagnostics"][0]["code"] == "AF7003"
    assert {(l["stream"], l["excerpt"]) for l in envelope["logs"]} == {("stdout", "ov out"), ("stderr", "compiler rejected model")}
    assert not out.exists() and envelope["artifacts"] == []


def test_ngspice_failure_with_a_huge_log_is_bounded_and_renders(tmp_path, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools("ngspice", noisy="x" * 5_000_000 + "\udcff"))
    envelope, code = simulate_envelope(str(source), str(deck), str(out))
    assert (envelope["status"], envelope["stage"], envelope["diagnostics"][0]["code"]) == ("failed", "ngspice", "AF7004")
    [log] = envelope["logs"]
    assert log["truncated"] is True and log["total_bytes"] == 5_000_001 and len(log["excerpt"].encode()) <= 4096
    assert len(render_envelope(envelope)) < 20_000


def test_missing_tool_is_an_error_not_a_model_failure(tmp_path, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools("missing"))
    envelope, _ = simulate_envelope(str(source), str(deck), str(out))
    assert (envelope["status"], envelope["stage"], envelope["diagnostics"][0]["code"]) == ("error", "openvaf", "AF7003")
    assert envelope["logs"] == []


def test_deck_that_does_not_bind_the_model_is_a_failed_testbench(tmp_path, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    deck.write_text("V1 in 0 1\n.end\n")
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    envelope, code = simulate_envelope(str(source), str(deck), str(out))
    assert (envelope["status"], envelope["stage"], envelope["diagnostics"][0]["code"], code) == (
        "failed", "testbench", "AF7002", 1)


def test_existing_destination_and_missing_source_are_errors(tmp_path, monkeypatch):
    source, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    out.mkdir()
    envelope, _ = simulate_envelope(str(source), str(deck), str(out))
    assert (envelope["status"], envelope["stage"], envelope["diagnostics"][0]["code"]) == ("error", "output", "AF7005")
    envelope, code = simulate_envelope("/nonexistent/m.vams", str(deck), str(tmp_path / "other"))
    assert (envelope["status"], code, envelope["diagnostics"][0]["code"]) == ("error", 1, "AF7001")


def test_simulate_source_failures(tmp_path, monkeypatch, capsys):
    _, deck, out = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    envelope, code = simulate_envelope(str(SYNTAX_ERROR), str(deck), str(out))
    assert (envelope["status"], code, envelope["diagnostics"][0]["code"]) == ("failed", 1, "AF1001")
    assert main(["simulate", str(SYNTAX_ERROR), "--testbench", str(deck), "--output-dir", str(tmp_path / "t")]) == 1
    assert_matches_text_path(envelope, text_error_line(capsys))
    envelope, code = simulate_envelope(str(MIXED), str(deck), str(out))
    assert (envelope["status"], code, envelope["diagnostics"][0]["code"]) == ("failed", 2, "AF5001")


def test_event_only_source_is_unsupported(tmp_path):
    _, deck, out = sim_inputs(tmp_path)
    with pytest.raises(EnvelopeUnsupported):
        simulate_envelope(str(EVENT_ONLY), str(deck), str(out))


def test_classify_exception_covers_the_documented_table():
    from amsforge.ir.validate import IRValidationError
    stage, status, diagnostics, logs = classify_exception(IRValidationError("bad ir"), stage="backend")
    assert (stage, status, diagnostics[0]["code"], diagnostics[0]["origin"], logs) == ("backend", "failed", "AF7006", "lowering", [])
    stage, status, diagnostics, _ = classify_exception(UnicodeError("nope"), stage="ir")
    assert (stage, status, diagnostics[0]["code"]) == ("ir", "failed", "AF7001")


def test_analyze_envelope_is_deterministic():
    assert render_envelope(analyze_envelope(str(GAIN))[0]) == render_envelope(analyze_envelope(str(GAIN))[0])


def test_source_that_is_not_utf8_is_failed_in_every_command(tmp_path, monkeypatch):
    bad = tmp_path / "bad.vams"
    bad.write_bytes(b"module \xff\xfe;")
    _, deck, _ = sim_inputs(tmp_path)
    monkeypatch.setattr(simulate_module.subprocess, "run", fake_tools())
    # The frontend itself reports undecodable text as AF1001 for the compile paths.
    cases = [(analyze_envelope(str(bad)), "AF7001"),
             (compile_ir_envelope(str(bad), str(tmp_path / "o.json")), "AF1001"),
             (compile_backend_envelope(str(bad), str(tmp_path / "b")), "AF1001"),
             (simulate_envelope(str(bad), str(deck), str(tmp_path / "r")), "AF7001")]
    for (envelope, code), expected in cases:
        validate_envelope(envelope)
        assert (envelope["status"], code, envelope["diagnostics"][0]["code"]) == ("failed", 1, expected)
