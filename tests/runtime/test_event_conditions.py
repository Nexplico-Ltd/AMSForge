# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir.model import (
    IRBlockingAssignment, IRDeclaration, IREventCase, IREventCaseItem,
    IREventIf, IREventProcess, IRExpr, IRModule,
)
from amsforge.runtime.event_values import (
    EventExecutionError, evaluate_condition, prepare_case_labels,
)


SPAN = SourceSpan("conditions.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))
LATER = SourceSpan("conditions.vams", SourcePosition(8, 1, 9), SourcePosition(9, 1, 10))


def declaration(name, kind="variable", initializer=None):
    return IRDeclaration(name, name, kind, ValueType.INTEGER, Domain.NONE, SPAN, initializer)


def literal(value, value_type=ValueType.INTEGER, span=SPAN):
    return IRExpr("e", "literal", value_type, span, literal_value=value)


def reference(name, span=SPAN):
    return IRExpr("e", "reference", ValueType.INTEGER, span, symbol=name)


def unary(operator, operand):
    return IRExpr("e", "unary", ValueType.BOOLEAN, SPAN, (operand,), operator=operator)


def binary(operator, left, right, value_type=ValueType.BOOLEAN):
    return IRExpr("e", "binary", value_type, SPAN, (left, right), operator=operator)


def test_numeric_boolean_truthiness_and_exact_comparison():
    assert evaluate_condition(literal(0), {}, {}) is False
    assert evaluate_condition(literal(-2), {}, {}) is True
    assert evaluate_condition(literal(0.0, ValueType.REAL), {}, {}) is False
    assert evaluate_condition(binary("<", literal(1), literal(2)), {}, {}) is True
    comparison = binary("==", literal(0.1, ValueType.REAL), literal(0.1, ValueType.REAL))
    assert evaluate_condition(comparison, {}, {}) is True


def test_short_circuit_skips_uninitialized_rhs_for_and_and_or():
    rhs = reference("x")
    conjunction = binary("&&", literal(0), rhs)
    disjunction = binary("||", literal(1), rhs)
    assert evaluate_condition(conjunction, {"x": None}, {"x": declaration("x")}) is False
    assert evaluate_condition(disjunction, {"x": None}, {"x": declaration("x")}) is True


def test_required_boolean_rhs_reports_its_reference_span():
    rhs = reference("x", LATER)
    expression = binary("&&", literal(1), rhs)
    with pytest.raises(EventExecutionError, match="uninitialized") as error:
        evaluate_condition(expression, {"x": None}, {"x": declaration("x")})
    assert error.value.span == LATER


def test_nested_logical_condition_and_integer_minimum():
    minimum = IRExpr("e_min", "unary", ValueType.INTEGER, SPAN,
                     (literal(1 << 31),), operator="-")
    condition = unary("!", binary("||", literal(0), binary("<", minimum, literal(0))))
    assert evaluate_condition(condition, {}, {}) is False


def test_condition_arithmetic_overflow_reports_operator_span():
    overflowing = IRExpr(
        "e_overflow", "binary", ValueType.INTEGER, LATER,
        (literal((1 << 31) - 1), literal(1)), operator="+",
    )
    with pytest.raises(EventExecutionError, match="signed 32-bit") as error:
        evaluate_condition(overflowing, {}, {})
    assert error.value.span == LATER


def test_case_label_preflight_rejects_parameter_alias_duplicates_at_later_label():
    a_value = literal(5)
    b_value = literal(2)
    parameter_a = declaration("A", "parameter", a_value)
    parameter_b = declaration("B", "parameter", b_value)
    assignment = IRBlockingAssignment("s_assign", reference("x"), literal(1), SPAN)
    item_a = IREventCaseItem("s_a", (reference("A"),), (assignment,), SPAN)
    item_b = IREventCaseItem("s_b", (reference("B", LATER),), (), LATER)
    case = IREventCase("s_case", reference("x"), (item_a, item_b), SPAN)
    process = IREventProcess("p", "initial", (case,), SPAN)
    module = IRModule(
        "1.5", "m", (), (declaration("x"), parameter_a, parameter_b), (), SPAN, (process,),
    )
    state = {"x": None, "A": 5, "B": 5}
    declarations = {item.name: item for item in module.declarations}
    with pytest.raises(EventExecutionError, match="duplicate case label") as error:
        prepare_case_labels(module, state, declarations)
    assert error.value.span == LATER
