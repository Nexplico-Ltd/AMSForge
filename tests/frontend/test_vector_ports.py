# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.frontend.diagnostics import SupportStatus
from amsforge.frontend.parser import parse_text
from amsforge.frontend.syntax import DeclarationKind, PortDirection
from amsforge.ir.build import IRBuildError, build_analog_ir


VECTOR_SOURCE = """module vector_ports(down, up, out);
input [4:0] down;
input electrical [0:4] up;
electrical [4:0] down;
output out;
electrical out;
analog begin
    V(out) <+ V(down[4]) + V(up[0]);
end
endmodule
"""


def test_vector_bounds_and_selects_survive_frontend_parsing():
    result = parse_text(VECTOR_SOURCE, "vectors.vams")
    assert not result.diagnostics
    module = result.module
    assert module.ports == ("down", "up", "out")
    down, up, down_net = module.declarations[:3]
    for declaration, name, bounds in ((down, "down", (4, 0)), (up, "up", (0, 4))):
        assert declaration.kind is DeclarationKind.PORT
        assert declaration.port_direction is PortDirection.INPUT
        (port,) = declaration.declarators
        (dimension,) = port.dimensions
        assert port.name == name
        assert (dimension.left.value, dimension.right.value) == bounds
    assert up.data_type == "electrical"
    assert down_net.data_type == "electrical"
    selected = module.processes[0].statements[0].value
    for call, name, index in ((selected.left, "down", 4), (selected.right, "up", 0)):
        (operand,) = call.arguments
        assert operand.reference.name == name
        assert operand.indices[0].value == index
        assert VECTOR_SOURCE[operand.span.start.offset:operand.span.end.offset] == f"{name}[{index}]"


def test_vector_execution_remains_outside_supported_subset():
    analysis = analyze_text(VECTOR_SOURCE, "vectors.vams")
    assert analysis.semantic_module.support_status is SupportStatus.UNSUPPORTED
    reports = {(item.construct, item.span.start.line) for item in analysis.diagnostics}
    assert ("vector port declaration", 2) in reports
    assert ("vector port declaration", 3) in reports
    assert ("indexed reference", 8) in reports
    assert all(item.support_status is SupportStatus.UNSUPPORTED for item in analysis.diagnostics)
    with pytest.raises(IRBuildError) as failure:
        build_analog_ir(analysis)
    assert failure.value.diagnostic.construct == "vector port declaration"
    assert failure.value.diagnostic.span.start.line == 2
