# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from dataclasses import replace
import json

import pytest

from amsforge.backends.ngspice import lower_ngspice, render_veriloga
from amsforge.backends.ngspice.lower import BackendLoweringError
from amsforge.elaboration import elaborate_project
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir
from amsforge.ir.build_project import build_project_ir
from amsforge.project import load_project


def _ir(source):
    return build_analog_ir(analyze_text(source, "model.vams"))


def test_nested_contributions_render_in_source_order():
    ir = _ir(
        "module m(a,out,bus); input a; output out; inout bus; electrical a,out,bus,n; "
        "parameter real gain=2.0; parameter integer count=3; "
        "analog begin V(out)<+transition(gain,0,1); "
        "if (V(a)>0) if (V(n)<0) V(out)<+1; else I(n)<+0; "
        "else I(out)<+count; end "
        "analog begin V(n)<+2; end endmodule"
    )
    rendered = render_veriloga(lower_ngspice(ir))
    assert "module af_model(af_d0, af_d1, af_d2);" in rendered
    assert "input af_d0;" in rendered and "output af_d1;" in rendered
    assert "inout af_d2;" in rendered and "electrical af_d3;" in rendered
    assert "electrical af_d0;" in rendered
    assert "electrical af_d1;" in rendered
    assert "electrical af_d2;" in rendered
    assert "parameter real af_d4 = 2.0;" in rendered
    assert "parameter integer af_d5 = 3;" in rendered
    assert rendered.index("V(af_d1) <+ transition") < rendered.index("if ((V(af_d0) > 0)) begin")
    assert rendered.index("V(af_d1) <+ 1;") < rendered.index("I(af_d3) <+ 0;")
    assert rendered.index("I(af_d3) <+ 0;") < rendered.index("I(af_d1) <+ af_d5;")
    assert rendered.index("I(af_d1) <+ af_d5;") < rendered.rindex("V(af_d3) <+ 2;")
    assert rendered.endswith("\n") and not rendered.endswith("\n\n")


def test_forward_parameter_references_render_in_stable_dependency_order():
    ir = _ir(
        "module m; parameter real gain=bias; parameter real bias=2.0; endmodule"
    )
    rendered = render_veriloga(lower_ngspice(ir))
    assert rendered.index("parameter real af_d1 = 2.0;") < rendered.index(
        "parameter real af_d0 = af_d1;"
    )


@pytest.mark.parametrize(
    ("declaration", "name", "value_type"),
    [("real state", "state", "real"), ("integer count", "count", "integer")],
)
def test_scalar_variables_lower_and_render_from_source(declaration, name, value_type):
    ir = _ir(f"module m; electrical out; {declaration}; analog begin V(out)<+{name}; end endmodule")
    variable = next(item for item in ir.declarations if item.kind == "variable")

    lowered = lower_ngspice(ir)
    backend_variable = next(
        item for item in lowered.declarations if item.name == lowered.names[variable.name]
    )
    rendered = render_veriloga(lowered)

    assert variable.value_type.value == value_type
    assert backend_variable.value_type.value == value_type
    assert backend_variable.span == variable.span
    assert f"{value_type} {backend_variable.name};" in rendered
    assert f"V({lowered.names['out']}) <+ {backend_variable.name};" in rendered


def test_rejects_scalar_port_with_declaration_span():
    ir = _ir("module m(a); input real a; endmodule")
    declaration = next(item for item in ir.declarations if item.name == "a")
    with pytest.raises(BackendLoweringError, match="electrical ports") as error:
        lower_ngspice(ir)
    assert error.value.span == declaration.span


def test_rejects_unsupported_declaration_kind_with_source_span():
    ir = _ir("module m; real state; endmodule")
    declaration = ir.declarations[0]
    bad = replace(declaration, kind="net")
    invalid = replace(ir, declarations=(bad,))
    with pytest.raises(BackendLoweringError, match="unmapped declaration kind") as error:
        lower_ngspice(invalid)
    assert error.value.span == declaration.span


def test_rejects_schema_1_0_with_ports_but_accepts_portless_module():
    portful = _ir("module m(a); input a; electrical a; endmodule")
    legacy_portful = replace(portful, schema_version="1.0", declarations=tuple(
        replace(item, port_direction=None) for item in portful.declarations
    ))
    with pytest.raises(BackendLoweringError, match="schema 1.0 does not encode port direction") as error:
        lower_ngspice(legacy_portful)
    assert error.value.span == legacy_portful.span

    portless = replace(_ir("module m; electrical a; endmodule"), schema_version="1.0")
    assert render_veriloga(lower_ngspice(portless)).startswith('`include "disciplines.vams"\n')


def test_project_cdr_vco_lowers_idtmod_and_analog_assignment(tmp_path):
    source = tmp_path / "source.vams"
    source.write_text(
        "module top(control, clock_voltage); "
        "input control; output clock_voltage; electrical control, clock_voltage; "
        "parameter real f0=995000000.0, kvco=100000000.0; real phase; "
        "analog begin "
        "phase=idtmod(f0+kvco*V(control),0.6,1.0); "
        "V(clock_voltage)<+0.9+0.9*(phase<0.5 ? 1.0 : -1.0); "
        "end endmodule"
    )
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "schema_version": "1.0",
        "top": "top",
        "sources": ["source.vams"],
    }))

    ir = build_project_ir(elaborate_project(load_project(manifest)))
    rendered = render_veriloga(lower_ngspice(ir))

    assert ir.schema_version == "1.11"
    assert "real af_d" in rendered
    assert "idt(" in rendered and "floor(" in rendered
    assert "idtmod(" not in rendered
    # Exact constant-frequency conditioning moves the invariant carrier to
    # generated simulation time while retaining one dynamic native integral.
    assert "$abstime" in rendered and rendered.count("idt(") == 1
    assert "(1.0 * floor(" in rendered
    assert "V(" in rendered
