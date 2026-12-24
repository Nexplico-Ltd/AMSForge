# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Pinned-tool capability check for the frozen analog CDR VCO."""

import os
from pathlib import Path
import shutil
import subprocess
import math

import pytest


def test_native_cdr_vco_compiles_and_toggles(tmp_path):
    compiler = shutil.which("openvaf")
    if compiler is None:
        if os.environ.get("AMSFORGE_REQUIRE_NGSPICE_COSIM") == "1":
            pytest.fail("required OpenVAF compiler is unavailable")
        pytest.skip("OpenVAF compiler is unavailable")

    source = tmp_path / "cdr_vco.va"
    source.write_text(
        '`include "disciplines.vams"\n'
        'module cdr_vco(control, clock_voltage);\n'
        '  input control; output clock_voltage;\n'
        '  electrical control, clock_voltage;\n'
        '  parameter real f0=995000000.0, kvco=100000000.0;\n'
        '  real phase;\n'
        '  analog begin\n'
        '    phase=idtmod(f0+kvco*V(control),0.6,1.0);\n'
        '    V(clock_voltage)<+0.9+0.9*(phase<0.5 ? 1.0 : -1.0);\n'
        '  end\n'
        'endmodule\n'
    )
    binary = tmp_path / "cdr_vco.osdi"
    version = subprocess.run([compiler, "--version"], capture_output=True, text=True, check=True)
    result = subprocess.run(
        [compiler, str(source), "-o", str(binary)],
        cwd=tmp_path, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, f"{version.stdout.strip()}: {result.stdout}\n{result.stderr}"
    assert binary.is_file() and binary.stat().st_size > 0

    simulator = shutil.which("ngspice")
    if simulator is None:
        pytest.fail("required ngspice executable is unavailable")
    deck = tmp_path / "cdr_vco.cir"
    deck.write_text(
        "CDR VCO native capability\n"
        ".model osc cdr_vco\n"
        "Vcontrol ctl 0 0\n"
        "N1 ctl clk osc\n"
        ".control\n"
        f"pre_osdi {binary}\n"
        "tran 2p 2n\n"
        "wrdata clock.dat v(clk)\n"
        ".endc\n.end\n"
    )
    run = subprocess.run(
        [simulator, "-b", str(deck)], cwd=tmp_path,
        capture_output=True, text=True, timeout=120,
    )
    assert run.returncode == 0, f"{run.stdout}\n{run.stderr}"
    rows = [tuple(float(item) for item in line.split())
            for line in (tmp_path / "clock.dat").read_text().splitlines()]
    assert rows and all(math.isfinite(item) for row in rows for item in row)
    levels = [1 if row[-1] >= 0.9 else 0 for row in rows]
    assert levels[0] == 0
    assert levels.count(0) > 0 and levels.count(1) > 0
    transitions=[rows[i][0] for i in range(1,len(rows)) if levels[i]!=levels[i-1]]
    expected=[phase/995000000.0 for phase in (.4,.9,1.4,1.9)]
    assert len(transitions)==len(expected), f'unexpected native VCO transition count {len(transitions)}; first times {transitions[:8]}'
    assert all(abs(actual-target)<=4e-12 for actual,target in zip(transitions,expected)), (
        f'native idtmod initial phase mismatch: observed={transitions}, expected={expected}')
