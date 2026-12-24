# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Numeric evaluation and initialization for validated event IR."""

from __future__ import annotations

import math

from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import IREventCase, IREventIf, IRDeclaration, IRExpr, IRModule


class EventExecutionError(ValueError):
    """An event runtime value error associated with its source span."""

    def __init__(self, message: str, span: SourceSpan) -> None:
        super().__init__(message)
        self.span = span


def _checked_integer(value: int, span: SourceSpan) -> int:
    if type(value) is not int or not -(1 << 31) <= value <= (1 << 31) - 1:
        raise EventExecutionError("integer result is outside signed 32-bit range", span)
    return value


def _checked_real(value: int | float, span: SourceSpan) -> float:
    if type(value) not in (int, float):
        raise EventExecutionError("real result must be numeric", span)
    try:
        result = float(value)
    except OverflowError as exc:
        raise EventExecutionError("real result must be finite", span) from exc
    if not math.isfinite(result):
        raise EventExecutionError("real result must be finite", span)
    return result


def _evaluate_numeric_expression(
    expr: IRExpr,
    state: dict[str, int | float | None],
    declarations: dict[str, IRDeclaration],
) -> int | float:
    """Evaluate checked numeric arithmetic for the selected event schema."""
    if expr.kind == "literal":
        value = expr.literal_value
        if expr.value_type == "integer":
            return _checked_integer(value, expr.span) if type(value) is int else _invalid(expr)
        if expr.value_type == "real":
            return _checked_real(value, expr.span)
        return _invalid(expr)

    if expr.kind == "reference":
        name = expr.symbol
        if not isinstance(name, str) or name not in declarations or name not in state:
            raise EventExecutionError("unknown reference", expr.span)
        value = state[name]
        if value is None:
            raise EventExecutionError(f"reference to uninitialized value {name}", expr.span)
        if type(value) not in (int, float):
            raise EventExecutionError("reference is not numeric", expr.span)
        return _checked_integer(value, expr.span) if type(value) is int else _checked_real(value, expr.span)

    if expr.kind == "unary" and len(expr.operands) == 1 and expr.operator in ("+", "-"):
        operand_expr = expr.operands[0]
        if (
            expr.operator == "-"
            and operand_expr.kind == "literal"
            and operand_expr.value_type == "integer"
            and type(operand_expr.literal_value) is int
            and operand_expr.literal_value == 1 << 31
        ):
            return -(1 << 31)
        value = _evaluate_numeric_expression(operand_expr, state, declarations)
        result = value if expr.operator == "+" else -value
        return _checked_integer(result, expr.span) if type(result) is int else _checked_real(result, expr.span)

    if expr.kind == "ceil" and len(expr.operands)==1:
        value=_evaluate_numeric_expression(expr.operands[0],state,declarations)
        return _checked_integer(math.ceil(value),expr.span)

    if expr.kind == 'binary' and len(expr.operands) == 2 and expr.operator in {'&','|','^','<<','>>'}:
        left = _evaluate_numeric_expression(expr.operands[0], state, declarations)
        right = _evaluate_numeric_expression(expr.operands[1], state, declarations)
        if type(left) is not int or type(right) is not int:
            raise EventExecutionError('bitwise operands must be integers',expr.span)
        if expr.operator in {'<<','>>'} and not 0 <= right < 32:
            raise EventExecutionError('shift count must be between 0 and 31',expr.span)
        result = {'&': lambda: left & right, '|': lambda: left | right,
                  '^': lambda: left ^ right, '<<': lambda: left << right,
                  '>>': lambda: left >> right}[expr.operator]()
        return _checked_integer(result,expr.span)
    if expr.kind == "binary" and len(expr.operands) == 2 and expr.operator in ("+", "-", "*", "/"):
        left = _evaluate_numeric_expression(expr.operands[0], state, declarations)
        right = _evaluate_numeric_expression(expr.operands[1], state, declarations)
        if expr.operator == "+":
            result = left + right
        elif expr.operator == "-":
            result = left - right
        elif expr.operator=="*":
            result = left * right
        else:
            if right==0:
                raise EventExecutionError("division by zero",expr.span)
            if expr.value_type=="integer":
                quotient=abs(left)//abs(right)
                result=-quotient if (left<0)!=(right<0) else quotient
            else:
                result=left/right
        return _checked_integer(result, expr.span) if type(result) is int else _checked_real(result, expr.span)

    return _invalid(expr)



def evaluate_expression(expr: IRExpr, state: dict[str,int|float|None], declarations: dict[str,IRDeclaration], *, extended: bool = False) -> int | float:
    if not extended:
        def legacy(node):
            if node.kind=='ceil' or node.kind=='binary' and node.operator in {'/','&','|','^','<<','>>'}:
                return _invalid(node)
            for child in node.operands:
                legacy(child)
        legacy(expr)
    return _evaluate_numeric_expression(expr,state,declarations)

def evaluate_condition(
    expr: IRExpr,
    state: dict[str, int | float | None],
    declarations: dict[str, IRDeclaration],
    *, extended: bool = False,
) -> bool:
    """Evaluate event conditions with exact comparisons and logical short-circuiting."""
    if expr.kind == "unary" and len(expr.operands) == 1 and expr.operator == "!":
        operand = expr.operands[0]
        if operand.kind == "unary" and operand.operator == "!" or (
            operand.kind == "binary" and operand.operator in {"==", "!=", "<", "<=", ">", ">=", "&&", "||"}
        ):
            value = evaluate_condition(operand, state, declarations, extended=extended)
        else:
            value = evaluate_expression(operand, state, declarations, extended=extended) != 0
        return not value

    if expr.kind == "binary" and len(expr.operands) == 2:
        left_expr, right_expr = expr.operands
        if expr.operator == "&&":
            return evaluate_condition(left_expr, state, declarations, extended=extended) and evaluate_condition(
                right_expr, state, declarations, extended=extended,
            )
        if expr.operator == "||":
            return evaluate_condition(left_expr, state, declarations, extended=extended) or evaluate_condition(
                right_expr, state, declarations, extended=extended,
            )
        if expr.operator in {"==", "!=", "<", "<=", ">", ">="}:
            left = evaluate_expression(left_expr, state, declarations, extended=extended)
            right = evaluate_expression(right_expr, state, declarations, extended=extended)
            return {
                "==": lambda: left == right,
                "!=": lambda: left != right,
                "<": lambda: left < right,
                "<=": lambda: left <= right,
                ">": lambda: left > right,
                ">=": lambda: left >= right,
            }[expr.operator]()

    return evaluate_expression(expr, state, declarations, extended=extended) != 0


def prepare_case_labels(
    module: IRModule,
    state: dict[str, int | float | None],
    declarations: dict[str, IRDeclaration],
) -> dict[str, tuple[tuple[int, ...] | None, ...]]:
    """Evaluate every case label before dispatch and reject duplicate values."""
    prepared: dict[str, tuple[tuple[int, ...] | None, ...]] = {}

    def visit(statements) -> None:
        for statement in statements:
            if isinstance(statement, IREventIf):
                visit(statement.then_statements)
                visit(statement.else_statements)
            elif isinstance(statement, IREventCase):
                seen: set[int] = set()
                item_values: list[tuple[int, ...] | None] = []
                for item in statement.items:
                    if item.labels is None:
                        item_values.append(None)
                    else:
                        values: list[int] = []
                        for label in item.labels:
                            value = evaluate_expression(label, state, declarations, extended=module.schema_version in {"1.10","1.11","1.12"})
                            if type(value) is not int:
                                raise EventExecutionError("case label must be integer", label.span)
                            if value in seen:
                                raise EventExecutionError("duplicate case label", label.span)
                            seen.add(value)
                            values.append(value)
                        item_values.append(tuple(values))
                    visit(item.statements)
                prepared[statement.id] = tuple(item_values)

    for process in module.event_processes:
        visit(process.statements)
    return prepared


def _invalid(expr: IRExpr):
    raise EventExecutionError("unsupported or malformed event expression", expr.span)


def convert_for_target(
    value: int | float, declaration: IRDeclaration, span: SourceSpan
) -> int | float:
    """Convert a numeric value to the declared scalar type with range checks."""
    if type(value) not in (int, float):
        raise EventExecutionError("assignment value must be numeric", span)
    if declaration.value_type == "integer":
        if type(value) is not int:
            raise EventExecutionError("integer target requires an integer result", span)
        return _checked_integer(value, span)
    if declaration.value_type == "real":
        return _checked_real(value, span)
    raise EventExecutionError("target declaration must be integer or real", span)


def initialize_state(module: IRModule) -> dict[str, int | float | None]:
    """Initialize variables as uninitialized and evaluate parameters in dependency order."""
    declarations = {declaration.name: declaration for declaration in module.declarations}
    state: dict[str, int | float | None] = {name: None for name in declarations}
    visiting: set[str] = set()
    visited: set[str] = set()

    def evaluate_parameter(name: str, reference_span: SourceSpan | None = None) -> None:
        if name in visited:
            return
        if name in visiting:
            raise EventExecutionError("parameter dependency cycle", reference_span or declarations[name].span)
        declaration = declarations[name]
        visiting.add(name)
        initializer = declaration.initializer
        if initializer is None:
            raise EventExecutionError("parameter requires an initializer", declaration.span)
        for dependency, span in _references(initializer):
            target = declarations.get(dependency)
            if target is None:
                raise EventExecutionError("unknown parameter reference", span)
            if target.kind == "parameter":
                evaluate_parameter(dependency, span)
        value = evaluate_expression(initializer, state, declarations, extended=module.schema_version in {"1.10","1.11","1.12"})
        state[name] = convert_for_target(value, declaration, initializer.span)
        visiting.remove(name)
        visited.add(name)

    for declaration in module.declarations:
        if declaration.kind == "parameter":
            evaluate_parameter(declaration.name)
    if module.schema_version in {"1.10","1.11","1.12"}:
        for declaration in module.declarations:
            if (declaration.kind == "variable" or (declaration.kind == "port" and declaration.port_direction == "output")) and declaration.initializer is not None:
                value = evaluate_expression(declaration.initializer,state,declarations,extended=True)
                state[declaration.name] = convert_for_target(value,declaration,declaration.initializer.span)
    for cross_state in module.cross_states:
        state[cross_state.symbol] = cross_state.initial_value
    return state


def _references(expr: IRExpr):
    if expr.kind == "reference":
        yield expr.symbol, expr.span
    for operand in expr.operands:
        yield from _references(operand)
