# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from amsforge.backends.ngspice import lower_ngspice, render_netlist
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir


def _render(source):
    ir = build_analog_ir(analyze_text(source, "model.vams"))
    return render_netlist(lower_ngspice(ir))


def test_zero_port_template_is_inspectable_and_has_no_circuit_stimulus():
    rendered = _render("module m; electrical internal; endmodule")

    assert rendered == (
        "AMSForge OSDI template\n"
        ".model af_instance af_model\n"
        ".control\n"
        "pre_osdi model.osdi\n"
        ".endc\n"
        ".end\n"
    )
    assert "\nN1 " not in rendered
    assert ".tran" not in rendered
    assert ".dc" not in rendered
    assert "V1 " not in rendered
    assert "I1 " not in rendered


def test_one_port_template_uses_one_generated_node():
    rendered = _render("module m(a); input a; electrical a; endmodule")

    assert "\nN1 af_port0 af_instance\n" in rendered


def test_two_port_template_preserves_module_port_order():
    rendered = _render(
        "module m(first,second); input first; output second; "
        "electrical first,second; endmodule"
    )

    assert "\nN1 af_port0 af_port1 af_instance\n" in rendered
    assert rendered.index("af_port0") < rendered.index("af_port1")
