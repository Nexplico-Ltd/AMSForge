# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

from amsforge.backends.ngspice.lower import lower_ngspice
from amsforge.backends.ngspice.render import render_netlist, render_veriloga
from amsforge.frontend.analyzer import AnalysisResult, analyze_source, analyze_text
from amsforge.ir.build import build_analog_ir


def render_backend_source(source: Path) -> tuple[str, str]:
    """Render deterministic Verilog-A and ngspice artifacts for a source."""
    result = analyze_source(source)
    return _render_analysis(result)


def render_backend_source_text(source_text: str, source_path: Path) -> tuple[str, str]:
    """Render backend artifacts from captured text while retaining its source path."""
    result = analyze_text(source_text, str(source_path))
    return _render_analysis(result)


def _render_analysis(result: AnalysisResult) -> tuple[str, str]:
    ir_module = build_analog_ir(result)
    backend_module = lower_ngspice(ir_module)
    return render_veriloga(backend_module), render_netlist(backend_module)
