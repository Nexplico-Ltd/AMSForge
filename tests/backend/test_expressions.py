# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace

import pytest

from amsforge.backends.ngspice.lower import BackendLoweringError, _lower_expr, prepare_backend
from amsforge.backends.ngspice.model import BackendExpr
from amsforge.backends.ngspice.render import _render_expr
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir


def _value(source_value: str):
    source = (
        "module m; electrical a,b,out; parameter real gain=1.25; "
        f"analog begin V(out)<+{source_value}; end endmodule"
    )
    ir = build_analog_ir(analyze_text(source, "m.vams"))
    value = ir.analog_processes[0].statements[0].value
    return value, prepare_backend(ir).names


@pytest.mark.parametrize("source_value, expected", [
    ("1", "1"),
    ("1.25", "1.25"),
    ("-0.0", "-0.0"),
    ("gain", "af_d3"),
    ("-V(a)", "(-V(af_d0))"),
    ("+V(a)", "(+V(af_d0))"),
    ("V(a)", "V(af_d0)"),
    ("V(a,b)", "V(af_d0, af_d1)"),
    ("I(a)", "I(af_d0)"),
    ("I(a,b)", "I(af_d0, af_d1)"),
    ("1 ? 2 : 3", "(1 ? 2 : 3)"),
    ("2*transition(1,0,1)", "(2 * transition(1, 0, 1))"),
    ("transition(1)", "transition(1)"),
    ("transition(1,0)", "transition(1, 0)"),
    ("transition(1,0,1)", "transition(1, 0, 1)"),
    ("transition(1,0,1,2)", "transition(1, 0, 1, 2)"),
    ("1 + 2", "(1 + 2)"),
    ("1 - 2", "(1 - 2)"),
    ("1 * 2", "(1 * 2)"),
    ("1 / 2", "(1 / 2)"),
    ("1 % 2", "(1 % 2)"),
    ("1 ** 2", "(1 ** 2)"),
    ("(1 + 2) * 3", "((1 + 2) * 3)"),
])
def test_expression_text(source_value, expected):
    value, names = _value(source_value)
    lowered = _lower_expr(value, names)
    assert _render_expr(lowered) == expected
    assert lowered.span == value.span


@pytest.mark.parametrize("source_condition, expected", [
    ("!V(a)", "(!V(af_d0))"),
    ("1 == 2", "(1 == 2)"),
    ("1 != 2", "(1 != 2)"),
    ("1 < 2", "(1 < 2)"),
    ("1 <= 2", "(1 <= 2)"),
    ("1 > 2", "(1 > 2)"),
    ("1 >= 2", "(1 >= 2)"),
    ("1 && 2", "(1 && 2)"),
    ("1 || 2", "(1 || 2)"),
])
def test_boolean_expression_text(source_condition, expected):
    value, names = _value(f"{source_condition} ? 1 : 0")
    condition = value.operands[0]
    lowered = _lower_expr(condition, names)
    assert _render_expr(lowered) == expected
    assert lowered.span == condition.span


def test_nested_expression_retains_each_source_span():
    value, names = _value("-V(a,b)")
    lowered = _lower_expr(value, names)
    assert lowered.span == value.span
    assert lowered.operands[0].span == value.operands[0].span
    assert tuple(child.span for child in lowered.operands[0].operands) == tuple(
        child.span for child in value.operands[0].operands
    )


def test_forward_parameter_initializer_reference_uses_stable_names():
    source = (
        "module m; parameter real gain=bias; parameter real bias=2.0; "
        "electrical out; analog begin V(out)<+gain; end endmodule"
    )
    ir = build_analog_ir(analyze_text(source, "m.vams"))
    names = prepare_backend(ir).names
    gain, bias = ir.declarations[:2]
    assert _render_expr(_lower_expr(gain.initializer, names)) == names["bias"]
    assert _render_expr(_lower_expr(bias.initializer, names)) == "2.0"
    assert _render_expr(_lower_expr(ir.analog_processes[0].statements[0].value, names)) == names["gain"]


@pytest.mark.parametrize("kind,operator", [
    ("unary", "~"),
    ("binary", "<<"),
])
def test_unmapped_operator_reports_own_span(kind, operator):
    value, names = _value("-V(a)" if kind == "unary" else "1 + 2")
    bad = replace(value, operator=operator)
    with pytest.raises(BackendLoweringError, match="unmapped .* operator") as error:
        _lower_expr(bad, names)
    assert error.value.span == bad.span


def test_unmapped_expression_kind_reports_own_span():
    value, names = _value("1")
    bad = replace(value, kind="call:unknown")
    with pytest.raises(BackendLoweringError, match="unmapped expression") as error:
        _lower_expr(bad, names)
    assert error.value.span == bad.span


def test_missing_name_reports_reference_span():
    value, names = _value("gain")
    with pytest.raises(BackendLoweringError, match="unmapped reference") as error:
        _lower_expr(value, {})
    assert error.value.span == value.span


def test_renderer_rejects_unmapped_backend_kind():
    value, _ = _value("1")
    with pytest.raises(ValueError, match="unrendered backend expression kind"):
        _render_expr(BackendExpr("unknown", value.span))
