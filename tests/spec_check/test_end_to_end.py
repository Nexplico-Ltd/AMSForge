# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Spec check against the PULSE-driven gain fixture (`gain.vams` has V(b) <+ 2*V(a)).

The synthetic tests run without simulator tools. The simulate test runs the real
`amsforge simulate` and needs openvaf and ngspice on PATH.
"""
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from amsforge.cli import main
from tests.spec_check.conftest import make_run

FIXTURES = Path(__file__).resolve().parents[1] / "integration" / "fixtures"
STEP = 1e-8
MEETS = {"min": 0.79e-6, "max": 0.81e-6}
MISSES = {"max": 0.5e-6}


def pulse(t: float) -> float:
    """PULSE(0 1 1u 1u 1u 4u 10u): rise 1u-2u, high to 6u, fall 6u-7u."""
    if t < 1e-6 or t >= 7e-6:
        return 0.0
    if t < 2e-6:
        return (t - 1e-6) / 1e-6
    if t < 6e-6:
        return 1.0
    return 1.0 - (t - 6e-6) / 1e-6


def synthetic_trace() -> str:
    lines = ["time v(in) v(out)"]
    for k in range(1001):
        t = k * STEP
        lines.append(f"{t!r} {pulse(t)!r} {2 * pulse(t)!r}")
    return "\n".join(lines) + "\n"


def write_spec(tmp_path, rise_limits: dict):
    reference = tmp_path / "ref.csv"
    reference.write_text("".join(f"{k * STEP!r},{2 * pulse(k * STEP)!r}\n" for k in range(1101)))
    requirements = [
        {"id": "rise", "kind": "rise_time", "signal": "v(out)", "window": {"from": "0", "to": "5e-6"},
         "levels": {"low": 0.0, "high": 2.0}, **rise_limits},
        {"id": "gain", "kind": "gain", "output": "v(out)", "input": "v(in)",
         "window": {"from": "3e-6", "to": "4e-6"}, "basis": "mean", "unit": "dB", "min": 6.0, "max": 6.05},
        {"id": "wave", "kind": "waveform_band", "signal": "v(out)", "window": {"from": "0", "to": "1e-5"},
         "reference": {"path": "ref.csv", "sha256": hashlib.sha256(reference.read_bytes()).hexdigest()},
         "band": {"abs": 1e-3, "rel": 0.0}},
    ]
    spec = tmp_path / "check.json"
    spec.write_text(json.dumps({"schema_version": "1.0", "requirements": requirements}))
    return spec


def test_synthetic_pulse_trace_meets_the_spec(tmp_path, capsys):
    run = make_run(tmp_path, synthetic_trace())
    assert main(["check", "--run", str(run), "--spec", str(write_spec(tmp_path, MEETS))]) == 0
    result = json.loads(capsys.readouterr().out)
    assert [r["status"] for r in result["requirements"]] == ["pass", "pass", "pass"]
    assert result["requirements"][0]["measured"] == pytest.approx(0.8e-6, rel=1e-6)
    assert result["requirements"][1]["measured"] == pytest.approx(6.0206, abs=1e-4)


def test_synthetic_pulse_trace_misses_a_tighter_rise_limit(tmp_path, capsys):
    run = make_run(tmp_path, synthetic_trace())
    assert main(["check", "--run", str(run), "--spec", str(write_spec(tmp_path, MISSES))]) == 1


@pytest.mark.skipif(shutil.which("openvaf") is None or shutil.which("ngspice") is None,
                    reason="requires openvaf and ngspice on PATH")
def test_real_simulate_run_is_checked_end_to_end(tmp_path, capsys):
    run = tmp_path / "run"
    assert main(["simulate", str(FIXTURES / "gain.vams"), "--testbench", str(FIXTURES / "gain_tran.cir"),
                 "--output-dir", str(run)]) == 0
    capsys.readouterr()
    assert main(["check", "--run", str(run), "--spec", str(write_spec(tmp_path, MEETS))]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "pass"
    assert main(["check", "--run", str(run), "--spec", str(write_spec(tmp_path, MISSES))]) == 1
