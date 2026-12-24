# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.spec_check.evaluate import build_result, evaluate_spec
from amsforge.spec_check.run import load_run
from amsforge.spec_check.spec import parse_spec
from amsforge.verification.jsonio import canonical_json
from tests.spec_check.conftest import make_run, ramp_trace_text

WINDOW = {"from": "0", "to": "3"}


@pytest.fixture
def run(tmp_path):
    return load_run(make_run(tmp_path, ramp_trace_text()))


def evaluate(run, *requirements, references=None):
    spec = parse_spec(json.dumps({"schema_version": "1.0", "requirements": list(requirements)}).encode())
    return evaluate_spec(spec, run, references or {})


def scalar(kind, **fields):
    return {"id": fields.pop("id", kind), "kind": kind, "signal": "v(out)", "window": WINDOW, **fields}


def test_rise_time_passes_and_reports_margin_and_details(run):
    [entry] = evaluate(run, scalar("rise_time", max=1.0))
    assert entry["status"] == "pass" and entry["unit"] == "s"
    assert entry["measured"] == pytest.approx(0.8, abs=1e-12)
    assert entry["margin"] == pytest.approx(0.2, abs=1e-12)
    assert entry["limit"] == {"min": None, "max": 1.0}
    assert entry["details"]["points"] == 7 and entry["diagnostics"] == []


def test_rise_time_above_its_limit_fails_with_negative_margin(run):
    [entry] = evaluate(run, scalar("rise_time", max=0.5))
    assert entry["status"] == "fail" and entry["margin"] < 0


def test_fall_time_on_a_rising_signal_is_an_error_not_a_pass(run):
    [entry] = evaluate(run, scalar("fall_time", max=1.0))
    assert entry["status"] == "error" and entry["measured"] is None and entry["margin"] is None
    assert entry["diagnostics"][0]["code"] == "CHK-NO-CROSSING"


def test_gain_in_decibels(run):
    gain = {"id": "g", "kind": "gain", "output": "v(out)", "input": "v(in)", "window": WINDOW,
            "unit": "dB", "min": 6.0, "max": 6.05}
    [entry] = evaluate(run, gain)
    assert entry["status"] == "pass" and entry["unit"] == "dB"
    assert entry["measured"] == pytest.approx(6.0206, abs=1e-4)


def test_final_min_and_max_values(run):
    window = {"from": "2.5", "to": "3"}
    entries = evaluate(run, scalar("final_value", min=1.9, max=2.1, window=window),
                       scalar("min_value", max=0.0, window=WINDOW),
                       scalar("max_value", min=2.5, window=WINDOW))
    assert [e["status"] for e in entries] == ["pass", "pass", "fail"]
    assert entries[0]["measured"] == 2.0 and entries[2]["measured"] == 2.0


def test_waveform_band_pass_and_fail(run):
    times, values = run.trace.times, run.trace.signal("v(out)")
    band = {"id": "w", "kind": "waveform_band", "signal": "v(out)", "window": WINDOW,
            "reference": {"path": "ref.csv", "sha256": "0" * 64}, "band": {"abs": 0.01, "rel": 0.0}}
    [passed] = evaluate(run, band, references={"ref.csv": (times, values)})
    assert passed["status"] == "pass" and passed["details"]["evaluated"] == 25 and passed["details"]["violations"] == 0
    shifted = tuple(v + 0.5 for v in values)
    [failed] = evaluate(run, band, references={"ref.csv": (times, shifted)})
    assert failed["status"] == "fail" and failed["details"]["violations"] == 25
    assert set(failed["details"]) == {"evaluated", "violations", "worst_time", "worst_value", "worst_reference"}
    assert failed["limit"] == {"abs": 0.01, "rel": 0.0} and failed["margin"] < 0


def test_one_requirements_error_does_not_stop_the_others(run):
    entries = evaluate(run, scalar("max_value", id="a", signal="V(out)", max=3.0),
                       scalar("max_value", id="b", max=3.0))
    assert [e["status"] for e in entries] == ["error", "pass"]
    assert entries[0]["diagnostics"][0]["code"] == "CHK-SIGNAL-UNKNOWN"
    assert "v(out)" in entries[0]["diagnostics"][0]["message"]


def test_window_without_points_is_an_error(run):
    [entry] = evaluate(run, scalar("max_value", max=1.0, window={"from": "10", "to": "11"}))
    assert entry["status"] == "error" and entry["diagnostics"][0]["code"] == "CHK-WINDOW-EMPTY"


def result_for(run, entries):
    return build_result(spec_path="check.json", spec_sha256="a" * 64, run_dir="run", run=run, requirements=entries)


def test_overall_status_ranks_error_over_fail_over_pass(run):
    ok, bad = evaluate(run, scalar("max_value", id="a", max=3.0), scalar("max_value", id="b", max=1.0))
    err = evaluate(run, scalar("max_value", id="c", signal="nope", max=1.0))[0]
    assert result_for(run, [ok])["status"] == "pass"
    assert result_for(run, [ok, bad])["status"] == "fail"
    assert result_for(run, [ok, bad, err])["status"] == "error"


def test_result_layout_and_determinism(run):
    entries = evaluate(run, scalar("max_value", max=3.0))
    result = result_for(run, entries)
    assert set(result) == {"schema_version", "status", "spec", "run", "tool", "requirements"}
    assert result["schema_version"] == "1.0" and result["spec"] == {"path": "check.json", "sha256": "a" * 64}
    assert set(result["run"]) == {"path", "manifest_sha256", "trace_sha256", "trace_binding",
                                  "source_sha256", "testbench_sha256"}
    assert set(result["tool"]) == {"amsforge_version", "python_version"}
    assert canonical_json(result) == canonical_json(result_for(run, evaluate(run, scalar("max_value", max=3.0))))
