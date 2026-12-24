# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir.model import IRDeclaration, IRExpr, IRModule
from amsforge.runtime.event_values import (
    EventExecutionError,
    convert_for_target,
    evaluate_expression,
    initialize_state,
)


SPAN = SourceSpan("events.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))


def declaration(name, kind="variable", value_type=ValueType.INTEGER, initializer=None):
    return IRDeclaration(name, name, kind, value_type, Domain.NONE, SPAN, initializer)


def literal(value, value_type=ValueType.INTEGER, span=SPAN):
    return IRExpr("literal", "literal", value_type, span, literal_value=value)


def reference(name, span=SPAN):
    return IRExpr(name, "reference", ValueType.INTEGER, span, symbol=name)


def unary(operator, operand, span=SPAN):
    return IRExpr("unary", "unary", ValueType.INTEGER, span, (operand,), operator=operator)


def binary(operator, left, right, value_type=ValueType.INTEGER, span=SPAN):
    return IRExpr("binary", "binary", value_type, span, (left, right), operator=operator)


def module(*declarations):
    return IRModule("1.2", "events", (), tuple(declarations), (), SPAN)


def test_parameters_are_evaluated_in_dependency_order():
    base = declaration("BASE", "parameter", initializer=literal(4))
    derived = declaration("DERIVED", "parameter", initializer=binary("*", reference("BASE"), literal(3)))

    assert initialize_state(module(derived, base)) == {"DERIVED": 12, "BASE": 4}


def test_parameter_cycle_is_rejected_at_reference_span():
    ref_a = reference("A")
    a = declaration("A", "parameter", initializer=reference("B"))
    b = declaration("B", "parameter", initializer=ref_a)

    with pytest.raises(EventExecutionError, match="cycle") as error:
        initialize_state(module(a, b))
    assert error.value.span == ref_a.span


def test_sequential_assignments_read_the_latest_state_value():
    x = declaration("x")
    declarations = {"x": x}
    state = {"x": None}
    state["x"] = convert_for_target(evaluate_expression(literal(1), state, declarations), x, SPAN)
    state["x"] = convert_for_target(
        evaluate_expression(binary("+", reference("x"), literal(2)), state, declarations), x, SPAN
    )

    assert state["x"] == 3


def test_uninitialized_reference_reports_reference_span():
    ref_span = SourceSpan("events.vams", SourcePosition(8, 2, 3), SourcePosition(9, 2, 4))
    expr = reference("x", ref_span)

    with pytest.raises(EventExecutionError, match="uninitialized") as error:
        evaluate_expression(expr, {"x": None}, {"x": declaration("x")})
    assert error.value.span == ref_span


def test_integer_value_converts_to_real_target():
    real = declaration("r", value_type=ValueType.REAL)
    assert convert_for_target(3, real, SPAN) == 3.0
    assert type(convert_for_target(3, real, SPAN)) is float


def test_unary_minus_accepts_minimum_signed_integer():
    result = evaluate_expression(unary("-", literal(1 << 31)), {}, {})
    assert result == -(1 << 31)


def test_positive_integer_out_of_range_is_rejected():
    expr = literal(1 << 31)
    with pytest.raises(EventExecutionError, match="signed 32-bit") as error:
        evaluate_expression(expr, {}, {})
    assert error.value.span == expr.span


def test_each_integer_operation_is_range_checked():
    overflowing = binary("+", literal((1 << 31) - 1), literal(1))
    expr = binary("-", overflowing, literal(1))

    with pytest.raises(EventExecutionError, match="signed 32-bit") as error:
        evaluate_expression(expr, {}, {})
    assert error.value.span == overflowing.span


def test_non_finite_real_result_is_rejected():
    expr = binary("*", literal(1e308, ValueType.REAL), literal(1e308, ValueType.REAL), ValueType.REAL)

    with pytest.raises(EventExecutionError, match="finite") as error:
        evaluate_expression(expr, {}, {})
    assert error.value.span == expr.span


def test_malformed_operator_fails_closed_with_expression_span():
    expr = binary("/", literal(4), literal(2))

    with pytest.raises(EventExecutionError, match="unsupported") as error:
        evaluate_expression(expr, {}, {})
    assert error.value.span == expr.span


@pytest.mark.parametrize("bad", [True, float("inf"), float("nan")])
def test_target_conversion_rejects_boolean_or_non_finite_values(bad):
    real = declaration("r", value_type=ValueType.REAL)
    with pytest.raises(EventExecutionError):
        convert_for_target(bad, real, SPAN)
