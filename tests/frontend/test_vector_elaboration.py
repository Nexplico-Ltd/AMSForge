# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from tests.frontend.test_elaboration import build

CHILD = """module child(a, y); input [1:0] a; output y; electrical [1:0] a; electrical y;
analog begin V(y) <+ V(a[0]) + 2*V(a[1]); end endmodule
"""


def names(design):
    assert design.diagnostics == ()
    return {(*alias.instance_path, alias.original_symbol): alias.symbol for alias in design.aliases}


@pytest.mark.parametrize("connections", ["bus, out", ".y(out), .a(bus)"])
@pytest.mark.parametrize(("bounds", "bits"), [("[1:0]", (1, 0)), ("[0:1]", (0, 1)), ("[7:6]", (7, 6))])
def test_whole_vectors_bind_left_bound_to_left_bound(tmp_path, connections, bounds, bits):
    design = build(tmp_path, CHILD + f"module top(bus, out); input {bounds} bus; output out; "
                   f"electrical {bounds} bus; electrical out; child u({connections}); endmodule")
    symbol = names(design)
    assert symbol["top", "u", "a[1]"] == symbol["top", f"bus[{bits[0]}]"]
    assert symbol["top", "u", "a[0]"] == symbol["top", f"bus[{bits[1]}]"]
    assert symbol["top", "u", "y"] == symbol["top", "out"]
    assert design.module.ports == tuple(symbol["top", name] for name in (*(f"bus[{b}]" for b in bits), "out"))


def test_one_bit_connects_to_a_scalar_port(tmp_path):
    leaf = "module leaf(p); input p; electrical p; endmodule\n"
    symbol = names(build(tmp_path, leaf + "module top; electrical [1:0] bus; leaf u(bus[1]); endmodule"))
    assert symbol["top", "u", "p"] == symbol["top", "bus[1]"]


def test_each_instance_binds_its_own_bits(tmp_path):
    symbol = names(build(tmp_path, CHILD + "module top; electrical [1:0] b, c; electrical y, z; "
                         "child u(b, y); child v(c, z); endmodule"))
    assert len({symbol["top", unit, f"a[{i}]"] for unit in "uv" for i in (0, 1)}) == 4


SCALAR_OUT = "module leaf(q); output integer q; initial q = 5; endmodule\n"
SCALAR_IN = "module leaf(q); input integer q; endmodule\n"


@pytest.mark.parametrize(("source", "message"), [
    (CHILD + "module top; electrical [2:0] b; electrical y; child u(b, y); endmodule", "has 2 bits but the connection has 3"),
    (CHILD + "module top; electrical b, y; child u(b, y); endmodule", "requires a whole vector connection"),
    (CHILD + "module top; electrical [1:0] b; electrical y; child u(b[0], y); endmodule", "requires a whole vector connection"),
    (CHILD + "module top; electrical [1:0] b; child u(b, b); endmodule", "cannot connect to scalar port 'y'"),
    (CHILD + "module top; electrical [1:0] b; electrical y; child u(b, y, y); endmodule", "too many positional connections"),
    (CHILD + "module top; electrical [1:0] b; child u(b); endmodule", "missing connection"),
    (CHILD + "module top; electrical [1:0] b; electrical y; child u(.z(b), .y(y)); endmodule", "unknown port 'z'"),
    (CHILD + "module top; logic [1:0] b; electrical y; child u(b, y); endmodule", "type mismatch"),
    (CHILD + "module top; electrical [1:0] b; electrical y; child u(b[2], y); endmodule", "outside"),
    (SCALAR_OUT + "module top; logic [1:0] b; leaf u(b[0]); endmodule", "cannot drive a discrete vector bit"),
])
def test_invalid_vector_connections_fail(tmp_path, source, message):
    design = build(tmp_path, source)
    assert design.module is None
    assert message in design.diagnostics[0].message


def test_discrete_bit_can_feed_a_scalar_input(tmp_path):
    symbol = names(build(tmp_path, SCALAR_IN + "module top; logic [1:0] b; leaf u(b[0]); endmodule"))
    assert symbol["top", "u", "q"] == symbol["top", "b[0]"]
