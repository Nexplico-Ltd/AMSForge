# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.backends.ngspice.compile import render_backend_source_text
from amsforge.backends.ngspice.lower import MAX_DEVICE_TERMINALS, BackendLoweringError


def source(width):
    return (f"module m(a, y); input [{width - 1}:0] a; output y; electrical [{width - 1}:0] a; electrical y; "
            "analog begin V(y) <+ V(a[0]); end endmodule")


def test_netlist_records_the_terminal_map():
    _, netlist = render_backend_source_text(source(2), "m.vams")
    assert "* af_port0 af_d0 a[1]\n* af_port1 af_d1 a[0]\n* af_port2 af_d2 y\nN1 af_port0" in netlist


def test_scalar_netlist_has_no_map():
    _, netlist = render_backend_source_text(
        "module m(a); inout a; electrical a; analog begin V(a) <+ 1; end endmodule", "m.vams")
    assert "*" not in netlist


def test_terminal_capacity_is_exact_and_located():
    render_backend_source_text(source(MAX_DEVICE_TERMINALS - 1), "m.vams")
    with pytest.raises(BackendLoweringError, match="needs 21 terminals.*at most 20") as failure:
        render_backend_source_text(source(MAX_DEVICE_TERMINALS), "m.vams")
    assert failure.value.span.path == "m.vams"
