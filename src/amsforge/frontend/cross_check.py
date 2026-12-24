# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Restricted analog cross source syntax; no backend decisions."""
from dataclasses import fields, is_dataclass
from amsforge.frontend.syntax import SyntaxConstruct, SyntaxCall, SyntaxBinary, SyntaxReference, SyntaxAssignment, SyntaxIf, SyntaxCase, SyntaxCaseItem, AssignmentKind
from amsforge.ir.build import _fail


def classify_cross_statement(statement) -> bool:
    return isinstance(statement,SyntaxConstruct) and statement.kind=='event_statement'


def check_cross_form(statement):
    if len(statement.events)!=1 or statement.events[0].edge is not None:
        _fail('cross requires exactly one monitored event',statement.span,'cross')
    call=statement.events[0].expression
    if not isinstance(call,SyntaxCall) or call.function!='cross' or len(call.arguments)!=2:
        _fail('source cross requires expression and direction only',statement.span,'cross')
    expr=call.arguments[0]
    if not isinstance(expr,SyntaxBinary) or expr.operator!='-' or not isinstance(expr.left,SyntaxCall) or expr.left.function!='V' or len(expr.left.arguments)!=1 or not isinstance(expr.left.arguments[0],SyntaxReference):
        _fail('source cross requires V(node) - immutable threshold',call.span,'cross')
    def check(items):
        for item in items:
            if isinstance(item,SyntaxAssignment):
                if item.kind is not AssignmentKind.BLOCKING or item.delay is not None or item.indices:
                    _fail('cross body requires scalar immediate blocking assignments',item.span,'cross')
            elif isinstance(item,SyntaxIf):
                check(item.then_statements);check(item.else_statements)
            elif isinstance(item,SyntaxCase):
                for arm in item.items:check(arm.statements)
            else:
                _fail('unsupported source cross body statement',item.span,'cross')
    if not statement.statements:_fail('cross body must be nonempty',statement.span,'cross')
    check(statement.statements)
    return call
