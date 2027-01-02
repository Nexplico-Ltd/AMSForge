# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.frontend.diagnostics import SupportStatus
from amsforge.frontend.parser import parse_text
from amsforge.frontend.syntax import DeclarationKind, PortDirection
from amsforge.frontend.vectors import MAX_VECTOR_WIDTH, expand_vectors
from amsforge.ir.build import build_analog_ir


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


def test_vectors_expand_in_written_order_with_direction_and_source():
    analysis = analyze_text(VECTOR_SOURCE, "vectors.vams")
    assert not analysis.diagnostics
    assert analysis.semantic_module.support_status is SupportStatus.SUPPORTED
    module = build_analog_ir(analysis)
    assert module.ports == (
        "down[4]", "down[3]", "down[2]", "down[1]", "down[0]",
        "up[0]", "up[1]", "up[2]", "up[3]", "up[4]", "out")
    ports = {item.name: item for item in module.declarations}
    assert ports["down[4]"].port_direction is PortDirection.INPUT
    assert ports["out"].port_direction is PortDirection.OUTPUT
    assert ports["up[3]"].span.start.line == 3
    value = module.analog_processes[0].statements[0].value
    selected = [call.operands[0] for call in value.operands]
    assert [item.symbol for item in selected] == ["down[4]", "up[0]"]
    span = selected[0].span
    assert VECTOR_SOURCE[span.start.offset:span.end.offset] == "down[4]"


def test_scalar_modules_are_not_rewritten():
    module = parse_text("module m(a); input a; electrical a; endmodule", "m.vams").module
    assert expand_vectors(module).module is module


def test_discrete_initializer_uses_the_right_bound_as_least_significant_bit():
    source = "module m; logic [2:0] down = 6; logic [0:2] up = 6; endmodule"
    values = {item.name: item.initializer.value
              for declaration in expand_vectors(parse_text(source, "m.vams").module).module.declarations
              for item in declaration.declarators}
    assert values == {"down[2]": 1, "down[1]": 1, "down[0]": 0, "up[0]": 1, "up[1]": 1, "up[2]": 0}


@pytest.mark.parametrize("value", [
    "0", "1", "!mode", "mode != 0", "b[1]", "b[1] & b[2]", "mode ? 1 : b[0]",
])
def test_provable_one_bit_values_can_be_written(value):
    source = f"module m; logic [2:0] b; integer mode; initial b[0] = {value}; endmodule"
    assert not expand_vectors(parse_text(source, "m.vams").module).diagnostics


E = "electrical [2:0] a;"
L = "logic [2:0] b; integer n;"


@pytest.mark.parametrize(("body", "code", "spelling"), [
    (f"{E} analog begin V(a[3]) <+ 1; end", "AF2011", "a[3]"),
    (f"{E} analog begin V(a[-1]) <+ 1; end", "AF2011", "a[-1]"),
    (f"{E} analog begin V(a) <+ 1; end", "AF3005", "a"),
    (f"{E} analog begin V(a[0][1]) <+ 1; end", "AF3005", "a[0][1]"),
    ("inout [2:0] a; electrical [0:2] a;", "AF2011", "a"),
    ("inout [2:0] a; electrical a;", "AF2011", "a"),
    ("inout a; electrical [2:0] a;", "AF2011", "a"),
    ("electrical a[2:0];", "AF3005", "a[2:0]"),
    ("electrical [2:0][1:0] a;", "AF3005", "a"),
    ("input real [2:0] a;", "AF3005", "a"),
    ("parameter integer W = 3; electrical [W-1:0] a;", "AF3005", None),
    (f"electrical [{MAX_VECTOR_WIDTH}:0] a;", "AF3005", None),
    ("electrical [2000000000:0] a;", "AF3005", None),
    ("electrical [1:0] a = 1;", "AF3005", "1"),
    ("logic [1:0] b = 4;", "AF2011", "4"),
    (f"{L} initial b[n] = 1;", "AF3005", "n"),
    (f"{L} initial b[0] = 2;", "AF3005", "2"),
    (f"{L} initial b[0] = n;", "AF3005", "n"),
    (f"{L} initial b[0] = ~b[1];", "AF3005", None),
    (f"{L} initial b = 1;", "AF3005", "b"),
    (f"{L} initial n = b;", "AF3005", "b"),
    (f"{L} initial if (b == 5) n = 1;", "AF3005", "b"),
])
def test_invalid_and_unsupported_vector_uses_are_located(body, code, spelling):
    source = f"module m; {body} endmodule"
    result = analyze_text(source, "bad.vams")
    assert result.semantic_module is None
    (error,) = result.diagnostics
    assert error.code == code
    if spelling is not None:
        assert source[error.span.start.offset:error.span.end.offset] == spelling
