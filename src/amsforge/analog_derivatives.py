# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Shared, backend-neutral eligibility for linear voltage time derivatives."""
from __future__ import annotations
from dataclasses import dataclass
import math
import operator
from typing import Mapping
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.semantic import ValueType


@dataclass(frozen=True, slots=True)
class DerivativeExpr:
    kind: str
    operands: tuple[DerivativeExpr, ...]
    span: SourceSpan
    symbol: str | None = None
    operator: str | None = None
    literal_value: int | float | None = None
    value_type: ValueType = ValueType.UNKNOWN


class DerivativeError(ValueError):
    def __init__(self, message: str, span: SourceSpan):
        super().__init__(message)
        self.span = span


def normalize_expression(expr) -> DerivativeExpr:
    kind = {'call:ddt':'ddt', 'call:V':'probe_v', 'call:I':'probe_i'}.get(expr.kind, expr.kind)
    symbol = getattr(expr, 'symbol', None)
    resolved = getattr(expr, 'resolved_symbol', None)
    if resolved is not None:
        symbol = resolved.name
    return DerivativeExpr(kind, tuple(normalize_expression(c) for c in expr.operands),
                          expr.span, symbol, expr.operator, expr.literal_value, expr.value_type)


def contains_derivative(value: DerivativeExpr) -> bool:
    return value.kind == 'ddt' or any(contains_derivative(c) for c in value.operands)


def validate_derivative_value(value: DerivativeExpr, parameters: Mapping[str, DerivativeExpr]) -> None:
    cache: dict[str, int | float] = {}
    visiting: set[str] = set()
    operations = {'+':operator.add, '-':operator.sub, '*':operator.mul, '/':operator.truediv,
                  '%':operator.mod, '**':operator.pow, '==':operator.eq, '!=':operator.ne,
                  '<':operator.lt, '<=':operator.le, '>':operator.gt, '>=':operator.ge}

    def fail(message, node):
        raise DerivativeError(message, node.span)

    def constant(node):
        try:
            if node.kind == 'literal' and type(node.literal_value) in (int,float):
                result = node.literal_value
            elif node.kind == 'reference':
                name = node.symbol
                if name in cache:
                    return cache[name]
                if name in visiting:
                    fail('derivative coefficient has a parameter cycle', node)
                if name not in parameters:
                    fail('derivative coefficient requires numeric parameters or literals', node)
                visiting.add(name)
                result = constant(parameters[name])
                visiting.remove(name)
            elif node.kind == 'unary' and len(node.operands)==1 and node.operator in {'+','-','!'}:
                operand = constant(node.operands[0])
                result = int(not operand) if node.operator=='!' else operand * (-1 if node.operator=='-' else 1)
            elif node.kind == 'conditional' and len(node.operands)==3:
                condition, yes, no = node.operands
                result = constant(yes if constant(condition) else no)
            elif node.kind == 'binary' and len(node.operands)==2 and node.operator in {'&&','||'}:
                left = constant(node.operands[0])
                result = int(bool(left) and bool(constant(node.operands[1]))) if node.operator=='&&' else int(bool(left) or bool(constant(node.operands[1])))
            elif node.kind == 'binary' and len(node.operands)==2 and node.operator in operations:
                left, right = (constant(c) for c in node.operands)
                if node.operator in {'/', '%'} and node.value_type is ValueType.INTEGER:
                    # Integer division truncates toward zero without a float round trip.
                    quotient = abs(left) // abs(right)
                    if (left < 0) != (right < 0):
                        quotient = -quotient
                    result = quotient if node.operator == '/' else left - quotient * right
                else:
                    result = operations[node.operator](left, right)
            else:
                fail('derivative coefficient requires a finite numeric constant expression', node)
            if node.value_type is ValueType.REAL:
                result = float(result)
            if not math.isfinite(result):
                fail('derivative coefficient must be finite', node)
            if node.kind == 'reference':
                cache[node.symbol] = result
            return result
        except (OverflowError,ZeroDivisionError,TypeError,ValueError) as error:
            if isinstance(error,DerivativeError):
                raise
            fail('invalid or non-finite derivative coefficient',node)

    def visit(node):
        if not contains_derivative(node):
            return
        if node.kind == 'ddt':
            if len(node.operands)!=1:
                fail('ddt requires exactly one voltage probe',node)
            probe = node.operands[0]
            if (probe.kind!='probe_v' or len(probe.operands) not in (1,2)
                    or any(c.kind!='reference' for c in probe.operands)):
                fail('ddt requires V(node) or V(a,b)',node)
        elif node.kind=='unary' and len(node.operands)==1 and node.operator in {'+','-'}:
            visit(node.operands[0])
        elif node.kind=='binary' and len(node.operands)==2:
            left,right=node.operands
            if node.operator in {'+','-'}:
                visit(left); visit(right)
            elif node.operator=='*' and contains_derivative(left)!=contains_derivative(right):
                term,coefficient=(left,right) if contains_derivative(left) else (right,left)
                constant(coefficient); visit(term)
            elif node.operator=='/' and contains_derivative(left) and not contains_derivative(right):
                if constant(right)==0:
                    fail('derivative coefficient denominator must be nonzero',right)
                visit(left)
            else:
                fail('unsupported nonlinear or dynamic derivative expression',node)
        else:
            fail('unsupported derivative expression context',node)
    visit(value)
