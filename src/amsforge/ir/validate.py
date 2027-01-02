# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Structural and semantic validation for constructed and decoded AMS-IR."""

from __future__ import annotations

from amsforge.analog_derivatives import (DerivativeError, contains_derivative, normalize_expression, validate_derivative_value)

import math

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.syntax import PortDirection
from amsforge.ir.model import (
    IRAnalogAssignment, IRBlockingAssignment, IRContribution, IRDeclaration, IRDelay, IREventCase,
    IREventIf, IREventProcess, IRExpr,
    IRNonblockingAssignment, IREventTrigger,
    IRIf, IRModule, IRProcess,
)


class IRValidationError(ValueError):
    def __init__(self, message: str, span: SourceSpan | None = None):
        super().__init__(message)
        self.span = span


_NUMERIC = {ValueType.INTEGER, ValueType.REAL}
_ARITHMETIC = {"+", "-", "*", "/", "%", "**"}
_COMPARE = {"==", "!=", "<", "<=", ">", ">="}
_LOGICAL = {"&&", "||"}
INT_MIN, INT_MAX = -(1 << 31), (1 << 31) - 1


def _fail(message: str, span: SourceSpan | None = None) -> None:
    raise IRValidationError(message, span if isinstance(span, SourceSpan) else None)


def _span(span: SourceSpan | None) -> None:
    if not isinstance(span, SourceSpan):
        _fail("missing or invalid source span")
    if not isinstance(span.path, str) or not span.path:
        _fail("invalid source span path", span)
    for point in (span.start, span.end):
        if not isinstance(point, SourcePosition) or any(
            type(value) is not int for value in (point.offset, point.line, point.column)
        ) or point.offset < 0 or point.line < 1 or point.column < 1:
            _fail("invalid source span position", span)
    if (span.end.offset < span.start.offset or
            (span.end.line, span.end.column) < (span.start.line, span.start.column)):
        _fail("reversed source span", span)


def _identifier(value: str, label: str, span: SourceSpan | None) -> None:
    if not isinstance(value, str) or not value:
        _fail(f"invalid {label}", span)


def _items(value: tuple, label: str, span: SourceSpan | None) -> None:
    if not isinstance(value, tuple):
        _fail(f"{label} must be a tuple", span)


def _event_expression(expr: IRExpr, *, extended: bool = False, bitwise: bool = False) -> None:
    """Restrict schema expressions to the implemented event expression subset."""
    if expr.kind in {"literal", "reference"}:
        return
    if expr.kind == "unary":
        if expr.operator not in {"+", "-"}:
            _fail("unsupported event expression operator", expr.span)
    elif expr.kind == "binary":
        if expr.operator not in (({"+", "-", "*", "/"} if extended else {"+", "-", "*"}) | ({"&", "|", "^", "<<", ">>"} if bitwise else set())):
            _fail("unsupported event expression operator", expr.span)
    elif expr.kind == "ceil" and extended:
        pass
    else:
        _fail("unsupported event expression kind", expr.span)
    for operand in expr.operands:
        _event_expression(operand, extended=extended, bitwise=bitwise)


def validate_ir(module: IRModule) -> None:
    """Reject malformed or unsupported versioned analog and event IR."""
    if not isinstance(module, IRModule):
        _fail("expected IRModule")
    if module.schema_version == "1.12":
        from amsforge.ir.cross import validate_cross_ir
        validate_cross_ir(module)
        return
    if module.cross_events or module.cross_states or module.cross_electrical:
        _fail("cross metadata requires schema 1.12", module.span)
    if module.schema_version in {"1.10", "1.11"} and module.origins:
        from amsforge.ir.extended_validate import validate_extended_ir
        validate_extended_ir(module)
        return
    if module.origins:
        _fail("origin metadata requires schema 1.10", module.span)
    from amsforge.ir.extended_validate import walk_nodes
    for node in walk_nodes(module):
        if getattr(node, "origin_id", None) is not None or getattr(node, "triggers", ()):
            _fail("extended node metadata requires schema 1.10", node.span)
    if module.schema_version == "1.8":
        from amsforge.ir.mixed_validate import validate_mixed_ir
        validate_mixed_ir(module)
        return
    if module.bridges:
        _fail("bridges require schema 1.8", module.span)
    _validate_plain_ir(module)


def _validate_plain_ir(module: IRModule, *, extended: bool = False) -> None:
    """Shared domain validator; extended use is gated by the outer validator."""
    _span(module.span)
    if (not isinstance(module.schema_version, str)
            or module.schema_version not in ({"1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.9", "1.11"} | ({"1.10"} if extended else set()))):
        _fail("unsupported AMS-IR schema version", module.span)
    _identifier(module.name, "module name", module.span)
    _items(module.ports, "ports", module.span)
    _items(module.declarations, "declarations", module.span)
    _items(module.analog_processes, "analog processes", module.span)
    _items(module.event_processes, "event processes", module.span)
    event_schema = extended or module.schema_version in {"1.2", "1.3", "1.4", "1.5", "1.6", "1.7"}
    conditional_schema = extended or module.schema_version in {"1.5", "1.6", "1.7"}
    trigger_schema = extended or module.schema_version == "1.7"
    if not event_schema and module.event_processes:
        _fail("event processes require schema 1.2", module.span)
    if event_schema and (module.ports or module.analog_processes):
        _fail("schema 1.2 event modules must be portless with no analog processes", module.span)

    ids: set[str] = set()
    declarations: dict[str, IRDeclaration] = {}

    def register(node) -> None:
        _span(node.span)
        _identifier(node.id, "node id", node.span)
        if node.id in ids:
            _fail(f"duplicate node id '{node.id}'", node.span)
        ids.add(node.id)

    for declaration in module.declarations:
        if not isinstance(declaration, IRDeclaration):
            _fail("invalid declaration", module.span)
        register(declaration)
        _identifier(declaration.name, "declaration name", declaration.span)
        if declaration.name in declarations:
            _fail(f"duplicate declaration '{declaration.name}'", declaration.span)
        if (not isinstance(declaration.kind, str)
                or declaration.kind not in {"electrical", "port", "parameter", "real", "integer", "variable", "net"}):
            _fail("unsupported declaration kind", declaration.span)
        if event_schema and declaration.kind not in {"parameter", "variable"}:
            _fail("schema 1.2 event declaration kind is unsupported", declaration.span)
        if event_schema and declaration.domain is not Domain.NONE:
            _fail("schema 1.2 event declarations require no domain", declaration.span)
        if (not isinstance(declaration.value_type, ValueType)
                or declaration.value_type not in _NUMERIC
                or not isinstance(declaration.domain, Domain)
                or declaration.domain not in {Domain.ANALOG, Domain.NONE}):
            _fail("invalid declaration value type or domain", declaration.span)
        if declaration.domain is Domain.ANALOG and declaration.kind not in {"electrical", "port"}:
            _fail("only electrical declarations and electrical ports may have analog domain", declaration.span)
        if declaration.kind == "electrical" and (
            declaration.value_type is not ValueType.REAL or declaration.domain is not Domain.ANALOG
        ):
            _fail("electrical declaration requires real analog type", declaration.span)
        if declaration.kind == "port" and declaration.domain is Domain.ANALOG and declaration.value_type is not ValueType.REAL:
            _fail("analog port requires real type", declaration.span)
        if declaration.kind in {"real", "integer", "parameter"} and declaration.domain is not Domain.NONE:
            _fail("scalar declaration requires no domain", declaration.span)
        if declaration.kind == "real" and declaration.value_type is not ValueType.REAL:
            _fail("real declaration requires real type", declaration.span)
        if declaration.kind == "integer" and declaration.value_type is not ValueType.INTEGER:
            _fail("integer declaration requires integer type", declaration.span)
        if module.schema_version == "1.0" and declaration.port_direction is not None:
            _fail("schema 1.0 declarations cannot encode port direction", declaration.span)
        if module.schema_version in {"1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.9", "1.10", "1.11"}:
            if declaration.kind == "port":
                if not isinstance(declaration.port_direction, PortDirection):
                    _fail("schema 1.1 port requires a valid port direction", declaration.span)
            elif declaration.port_direction is not None:
                _fail("non-port declaration cannot have a port direction", declaration.span)
        declarations[declaration.name] = declaration

    parameter_declarations = {
        name: item for name, item in declarations.items() if item.kind == "parameter"
    }

    for port in module.ports:
        _identifier(port, "port name", module.span)
        if port not in declarations:
            _fail(f"undeclared port '{port}'", module.span)
        if declarations[port].kind != "port":
            _fail(f"port '{port}' must refer to a port declaration", declarations[port].span)
    if len(set(module.ports)) != len(module.ports):
        _fail("duplicate port", module.span)

    def expression(
        expr: IRExpr, allow_min_magnitude: bool = False, condition_context: bool = False,
    ) -> None:
        if not isinstance(expr, IRExpr):
            _fail("invalid expression")
        register(expr)
        _items(expr.operands, "expression operands", expr.span)
        if not isinstance(expr.kind, str):
            _fail("invalid expression kind", expr.span)
        if expr.operator is not None and not isinstance(expr.operator, str):
            _fail("invalid expression operator", expr.span)
        if not isinstance(expr.value_type, ValueType) or expr.value_type is ValueType.UNKNOWN:
            _fail("invalid expression value type", expr.span)
        if any(not isinstance(item, IRExpr) for item in expr.operands):
            _fail("invalid expression operand", expr.span)
        for operand in expr.operands:
            expression(operand, expr.kind == "unary" and expr.operator == "-", condition_context)
        arity = len(expr.operands)
        if expr.kind == "literal":
            if arity or expr.symbol is not None or expr.operator is not None:
                _fail("unexplained literal payload", expr.span)
            if (type(expr.literal_value) not in (int, float)
                    or (type(expr.literal_value) is float and not math.isfinite(expr.literal_value))):
                _fail("literal must be a finite number", expr.span)
            if (event_schema and type(expr.literal_value) is int and
                    not INT_MIN <= expr.literal_value <= INT_MAX and
                    not (allow_min_magnitude and expr.literal_value == 1 << 31)):
                _fail("integer literal is outside the 32-bit range", expr.span)
            expected = ValueType.INTEGER if type(expr.literal_value) is int else ValueType.REAL
            if expr.value_type is not expected:
                _fail("literal value type mismatch", expr.span)
        elif expr.kind == "reference":
            if arity or expr.literal_value is not None or expr.operator is not None:
                _fail("unexplained reference payload", expr.span)
            _identifier(expr.symbol, "reference symbol", expr.span)
            target = declarations.get(expr.symbol)
            if target is None:
                _fail(f"unknown reference '{expr.symbol}'", expr.span)
            if expr.value_type is not target.value_type:
                _fail("reference value type mismatch", expr.span)
        else:
            if expr.literal_value is not None or expr.symbol is not None:
                _fail("unexplained expression payload", expr.span)
            if expr.kind == "unary":
                if arity != 1 or expr.operator not in {"+", "-", "!"}:
                    _fail("unsupported unary operator or operand count", expr.span)
                operand_type = expr.operands[0].value_type
                allowed = _NUMERIC | ({ValueType.BOOLEAN} if condition_context and expr.operator == "!" else set())
                if operand_type not in allowed or expr.value_type is not (
                    ValueType.BOOLEAN if expr.operator == "!" else operand_type
                ):
                    _fail("unary operator value type mismatch", expr.span)
            elif expr.kind == "binary":
                if arity != 2 or expr.operator not in _ARITHMETIC | _COMPARE | _LOGICAL | ({"&","|","^","<<",">>"} if event_schema and module.schema_version=="1.11" else set()):
                    _fail("unsupported binary operator or operand count", expr.span)
                left, right = (item.value_type for item in expr.operands)
                if expr.operator in {'&','|','^','<<','>>'} and (left is not ValueType.INTEGER or right is not ValueType.INTEGER):
                    _fail('bitwise operands must be integers',expr.span)
                allowed = _NUMERIC | ({ValueType.BOOLEAN} if condition_context and expr.operator in _LOGICAL else set())
                if left not in allowed or right not in allowed:
                    _fail("binary operator requires numeric operands", expr.span)
                result = (ValueType.BOOLEAN if expr.operator in _COMPARE | _LOGICAL else
                          ValueType.REAL if ValueType.REAL in {left, right} else ValueType.INTEGER)
                if expr.value_type is not result:
                    _fail("binary operator value type mismatch", expr.span)
            elif expr.kind == "conditional":
                if arity != 3 or expr.operator is not None:
                    _fail("invalid conditional payload", expr.span)
                condition, true, false = (item.value_type for item in expr.operands)
                if condition not in _NUMERIC | {ValueType.BOOLEAN} or true not in _NUMERIC or false not in _NUMERIC:
                    _fail("invalid conditional operand type", expr.span)
                result = ValueType.REAL if ValueType.REAL in {true, false} else ValueType.INTEGER
                if expr.value_type is not result:
                    _fail("conditional value type mismatch", expr.span)
            elif expr.kind in {"probe_v", "probe_i"}:
                if arity not in (1, 2) or expr.operator is not None or expr.value_type is not ValueType.REAL:
                    _fail("invalid probe payload", expr.span)
                for operand in expr.operands:
                    if (operand.kind != "reference"
                            or declarations[operand.symbol].domain is not Domain.ANALOG
                            or declarations[operand.symbol].kind not in {"electrical", "port"}):
                        _fail("probe requires electrical references", expr.span)
                    if declarations[operand.symbol].value_type is not ValueType.REAL:
                        _fail("probe requires electrical references", expr.span)
            elif expr.kind == "ceil" and extended:
                if arity != 1 or expr.operator is not None or expr.value_type is not ValueType.INTEGER or expr.operands[0].value_type not in _NUMERIC:
                    _fail("invalid ceil payload",expr.span)
            elif expr.kind == "ddt":
                if (module.schema_version not in {"1.9", "1.11"} or arity != 1 or expr.operator is not None
                        or expr.value_type is not ValueType.REAL or expr.operands[0].kind != "probe_v"):
                    _fail("invalid ddt payload or schema", expr.span)
            elif expr.kind == "idtmod":
                from amsforge.ir.extended_validate import walk_nodes
                if any(isinstance(n, IRExpr) and n.kind == 'idtmod'
                       for n in walk_nodes(expr.operands)):
                    _fail('nested idtmod is unsupported', expr.span)
                if (module.schema_version != "1.11" or arity != 3 or expr.operator is not None
                        or expr.value_type is not ValueType.REAL
                        or expr.operands[0].value_type not in _NUMERIC
                        or any(item.kind != "literal" for item in expr.operands[1:])
                        or expr.operands[2].literal_value <= 0):
                    _fail("invalid idtmod payload or schema", expr.span)
            elif expr.kind == "transition":
                if arity not in (1, 2, 3, 4) or expr.operator is not None or expr.value_type is not ValueType.REAL:
                    _fail("invalid transition payload", expr.span)
                if any(item.value_type not in _NUMERIC for item in expr.operands):
                    _fail("transition requires numeric operands", expr.span)
            else:
                _fail(f"unsupported expression kind '{expr.kind}'", expr.span)

    for declaration in module.declarations:
        if event_schema and declaration.kind == "parameter" and declaration.initializer is None:
            _fail("schema 1.2 parameter requires an initializer", declaration.span)
        if declaration.initializer is not None:
            if declaration.kind != "parameter" and not (extended and declaration.kind == "variable"):
                _fail("initializer is supported only for parameters", declaration.span)
            expression(declaration.initializer)
            if event_schema:
                _event_expression(declaration.initializer, extended=extended, bitwise=module.schema_version=="1.11")
            def parameter_safe(expr: IRExpr) -> bool:
                if expr.kind == "reference":
                    return declarations[expr.symbol].kind == "parameter"
                if expr.kind in {"probe_v", "probe_i", "transition", "ddt"}:
                    return False
                return all(parameter_safe(item) for item in expr.operands)

            if not parameter_safe(declaration.initializer):
                _fail("initializer may reference immutable parameters only" if extended else "parameter initializer cannot depend on analog nodes", declaration.span)
            if declaration.initializer.value_type not in _NUMERIC or (
                declaration.value_type is ValueType.INTEGER and declaration.initializer.value_type is not ValueType.INTEGER
            ):
                _fail("initializer value type mismatch", declaration.span)

    state: dict[str, int] = {}

    def references(expr: IRExpr):
        if expr.kind == "reference":
            yield expr
        for operand in expr.operands:
            yield from references(operand)

    def condition_expression(expr: IRExpr) -> None:
        expression(expr, condition_context=True)

        def check(node: IRExpr) -> None:
            if node.kind in {"literal", "reference"}:
                _event_expression(node, extended=extended, bitwise=module.schema_version=="1.11")
            elif node.kind == "unary" and node.operator == "!":
                check(node.operands[0])
            elif node.kind == "binary" and node.operator in _LOGICAL:
                check(node.operands[0])
                check(node.operands[1])
            elif node.kind == "binary" and node.operator in _COMPARE:
                _event_expression(node.operands[0], extended=extended, bitwise=module.schema_version=="1.11")
                _event_expression(node.operands[1], extended=extended, bitwise=module.schema_version=="1.11")
            else:
                _event_expression(node, extended=extended, bitwise=module.schema_version=="1.11")

        check(expr)

    def visit_parameter(name: str) -> None:
        state[name] = 1
        declaration = parameter_declarations[name]
        if declaration.initializer is not None:
            for reference in references(declaration.initializer):
                dependency = reference.symbol
                if dependency not in parameter_declarations:
                    continue
                if state.get(dependency) == 1:
                    _fail("parameter dependency cycle", reference.span)
                if state.get(dependency, 0) == 0:
                    visit_parameter(dependency)
        state[name] = 2

    for name in parameter_declarations:
        if state.get(name, 0) == 0:
            visit_parameter(name)

    derivative_parameters = {name: normalize_expression(d.initializer) for name, d in parameter_declarations.items() if d.initializer is not None}

    def statement(node, unconditional: bool = True) -> None:
        if not isinstance(node, (IRContribution, IRAnalogAssignment, IRIf)):
            _fail("unsupported statement")
        register(node)
        if isinstance(node, IRAnalogAssignment):
            if module.schema_version != '1.11':
                _fail('analog assignment requires schema 1.11', node.span)
            expression(node.target)
            expression(node.value)
            if contains_derivative(normalize_expression(node.value)):
                _fail('ddt requires an unconditional current contribution',node.value.span)
            target=declarations.get(node.target.symbol) if node.target.kind=='reference' else None
            if (target is None or target.kind not in {'variable','real'}
                    or target.value_type is not ValueType.REAL or node.value.value_type not in _NUMERIC):
                _fail('analog assignment requires a real local target and numeric value',node.span)
        elif isinstance(node, IRContribution):
            expression(node.target)
            expression(node.value)
            if node.target.kind not in {"probe_v", "probe_i"}:
                _fail("contribution target must be a V/I probe", node.span)
            # A current into an input is a load; only a voltage contribution would drive it.
            for operand in node.target.operands if node.target.kind == "probe_v" else ():
                if operand.kind != "reference":
                    continue
                declaration = declarations.get(operand.symbol)
                if (declaration is not None and declaration.kind == "port"
                        and declaration.port_direction is PortDirection.INPUT
                        and declaration.domain is Domain.ANALOG):
                    _fail("electrical input port cannot be a voltage contribution target", node.span)
            derivative_value = normalize_expression(node.value)
            if contains_derivative(derivative_value):
                if not unconditional or node.target.kind != 'probe_i':
                    _fail('ddt requires an unconditional current contribution', node.value.span)
                try:
                    validate_derivative_value(derivative_value, derivative_parameters)
                except DerivativeError as error:
                    _fail(str(error), error.span)
            if node.value.value_type not in _NUMERIC:
                _fail("contribution value must be numeric", node.span)
        else:
            expression(node.condition, condition_context=True)
            if contains_derivative(normalize_expression(node.condition)):
                _fail("ddt cannot appear in a condition", node.condition.span)
            if node.condition.value_type not in _NUMERIC | {ValueType.BOOLEAN}:
                _fail("if condition must be numeric or boolean", node.span)
            _items(node.then_statements, "then statements", node.span)
            _items(node.else_statements, "else statements", node.span)
            for child in (*node.then_statements, *node.else_statements):
                statement(child, False)

    for process in module.analog_processes:
        if not isinstance(process, IRProcess):
            _fail("invalid analog process", module.span)
        register(process)
        _items(process.statements, "process statements", process.span)
        for item in process.statements:
            statement(item)

    if event_schema:
        if not module.event_processes:
            _fail("schema 1.2 requires at least one event process", module.span)

        def positive_delay_paths_ir(statements, incoming=frozenset({False})):
            states = incoming
            for item in statements:
                if isinstance(item, IRDelay):
                    if item.ticks > 0:
                        states = frozenset({True})
                elif isinstance(item, IREventIf):
                    states = (positive_delay_paths_ir(item.then_statements, states)
                              | positive_delay_paths_ir(item.else_statements, states))
                elif isinstance(item, IREventCase):
                    arms = [positive_delay_paths_ir(arm.statements, states) for arm in item.items]
                    if not any(arm.labels is None for arm in item.items):
                        arms.append(states)
                    states = frozenset().union(*arms)
            return states

        def event_references(expr: IRExpr):
            if expr.kind == "reference":
                yield expr
            for child in expr.operands:
                yield from event_references(child)

        process_accesses: list[tuple[set[str], dict[str, IRExpr]]] = []
        single_writers: dict[str, list[int]] = {}
        for process in module.event_processes:
            if not isinstance(process, IREventProcess):
                _fail("invalid event process", module.span)
            register(process)
            if process.kind == "always" and module.schema_version not in {"1.6", "1.7", "1.10", "1.11"}:
                _fail("unsupported event process kind", process.span)
            if process.kind not in {"initial", "always"}:
                _fail("unsupported event process kind", process.span)
            _items(process.statements, "event process statements", process.span)
            triggers = process.triggers if extended else (() if process.trigger is None else (process.trigger,))
            if extended and (not isinstance(triggers,tuple) or process.trigger is not None):
                _fail("schema 1.10 requires immutable trigger lists",process.span)
            trigger_keys = set()
            if trigger_schema:
                for trigger in triggers:
                    if not isinstance(trigger, IREventTrigger):
                        _fail("invalid event trigger", process.span)
                    _span(trigger.span)
                    if process.kind != "always":
                        _fail("event trigger is only valid on always processes", trigger.span)
                    if not isinstance(trigger.edge, str) or trigger.edge not in ({"posedge", "negedge", "change"} if extended else {"posedge", "negedge"}):
                        _fail("invalid event trigger edge", trigger.span)
                    _identifier(trigger.symbol, "trigger symbol", trigger.span)
                    trigger_declaration = declarations.get(trigger.symbol)
                    if trigger_declaration is None:
                        _fail(f"unknown event trigger symbol '{trigger.symbol}'", trigger.span)
                    if trigger_declaration.kind != "variable" or trigger_declaration.value_type is not ValueType.INTEGER:
                        _fail("event trigger symbol must be a scalar integer variable", trigger.span)
                    key = (trigger.edge,trigger.symbol)
                    if key in trigger_keys:
                        _fail("duplicate trigger term",trigger.span)
                    trigger_keys.add(key)
            elif process.trigger is not None:
                _fail("event triggers require schema 1.7", process.span)
            writes: set[str] = set()
            write_targets: dict[str, IRExpr] = {}
            accesses: dict[str, IRExpr] = {}
            def track_reads(expr: IRExpr) -> None:
                for reference in event_references(expr):
                    declaration = declarations[reference.symbol]
                    if declaration.kind == "variable":
                        accesses.setdefault(reference.symbol, reference)

            for trigger in triggers:
                accesses.setdefault(trigger.symbol, IRExpr(
                    f"trigger:{process.id}:{trigger.symbol}", "reference", ValueType.INTEGER,
                    trigger.span, symbol=trigger.symbol,
                ))

            def event_statement(node) -> bool:
                from amsforge.ir.extended import IRComputedDelay, IRDelayedUpdate
                if isinstance(node,IRComputedDelay) and extended:
                    register(node)
                    expression(node.ticks_expr)
                    _event_expression(node.ticks_expr,extended=True,bitwise=module.schema_version=="1.11")
                    if node.ticks_expr.value_type is not ValueType.INTEGER:
                        _fail("computed delay requires integer expression",node.span)
                    track_reads(node.ticks_expr)
                    return False
                if isinstance(node, IRDelay):
                    if module.schema_version not in {"1.3", "1.4", "1.5", "1.6", "1.7", "1.10", "1.11"}:
                        _fail("delays require schema 1.3", node.span)
                    register(node)
                    if type(node.ticks) is not int or node.ticks < 0:
                        _fail("delay ticks must be a nonnegative integer", node.span)
                    return False
                if isinstance(node, IREventIf):
                    if not conditional_schema:
                        _fail("event conditionals require schema 1.5", node.span)
                    register(node)
                    condition_expression(node.condition)
                    if node.condition.value_type not in _NUMERIC | {ValueType.BOOLEAN}:
                        _fail("if condition must be numeric or boolean", node.condition.span)
                    track_reads(node.condition)
                    _items(node.then_statements, "then statements", node.span)
                    _items(node.else_statements, "else statements", node.span)
                    assigned = False
                    for child in (*node.then_statements, *node.else_statements):
                        assigned = event_statement(child) or assigned
                    return assigned
                if isinstance(node, IREventCase):
                    if not conditional_schema:
                        _fail("event conditionals require schema 1.5", node.span)
                    register(node)
                    expression(node.selector)
                    if node.selector.value_type is not ValueType.INTEGER:
                        _fail("case selector must be integer", node.selector.span)
                    _event_expression(node.selector, extended=extended, bitwise=module.schema_version=="1.11")
                    track_reads(node.selector)
                    _items(node.items, "case items", node.span)
                    if not node.items:
                        _fail("case requires at least one item", node.span)
                    default_seen = False
                    assigned = False
                    for item in node.items:
                        register(item)
                        if item.labels is None:
                            if default_seen:
                                _fail("case has more than one default item", item.span)
                            default_seen = True
                        else:
                            _items(item.labels, "case labels", item.span)
                            if not item.labels:
                                _fail("case item requires at least one label", item.span)
                            for label in item.labels:
                                expression(label)
                                if label.value_type is not ValueType.INTEGER:
                                    _fail("case labels must be integer", label.span)
                                _event_expression(label, extended=extended, bitwise=module.schema_version=="1.11")
                                for reference in event_references(label):
                                    if declarations[reference.symbol].kind != "parameter":
                                        _fail("case labels may reference parameters only", reference.span)
                                track_reads(label)
                        _items(item.statements, "case item statements", item.span)
                        for child in item.statements:
                            assigned = event_statement(child) or assigned
                    return assigned
                if isinstance(node,IRDelayedUpdate) and extended:
                    expression(node.ticks_expr)
                    _event_expression(node.ticks_expr,extended=True,bitwise=module.schema_version=="1.11")
                    if node.ticks_expr.value_type is not ValueType.INTEGER:
                        _fail("delayed update requires integer ticks",node.ticks_expr.span)
                    track_reads(node.ticks_expr)
                if not isinstance(node, (IRBlockingAssignment, IRNonblockingAssignment, IRDelayedUpdate)) or isinstance(node,IRDelayedUpdate) and not extended:
                    _fail("invalid event statement", process.span)
                if isinstance(node, IRNonblockingAssignment) and module.schema_version not in {"1.4", "1.5", "1.6", "1.7", "1.10", "1.11"}:
                    _fail("nonblocking assignments require schema 1.4", node.span)
                register(node)
                expression(node.target)
                expression(node.value)
                if node.target.kind != "reference" or declarations[node.target.symbol].kind != "variable":
                    _fail("event assignment target must be a variable reference", node.target.span)
                if node.value.value_type not in _NUMERIC:
                    _fail("event assignment value must be numeric", node.value.span)
                if node.target.value_type is ValueType.INTEGER and node.value.value_type is not ValueType.INTEGER:
                    _fail("integer assignment requires an integer expression", node.value.span)
                _event_expression(node.target, extended=extended, bitwise=module.schema_version=="1.11")
                _event_expression(node.value, extended=extended, bitwise=module.schema_version=="1.11")
                track_reads(node.target)
                track_reads(node.value)
                for reference in event_references(node.target):
                    if declarations[reference.symbol].kind == "variable":
                        writes.add(reference.symbol)
                        write_targets[reference.symbol] = reference
                        accesses[reference.symbol] = reference
                return True

            has_assignment = False
            for item in process.statements:
                has_assignment = event_statement(item) or has_assignment
            if not has_assignment:
                _fail("event process body requires an assignment", process.span)
            if (process.kind == "always" and process.trigger is None
                    and not extended and False in positive_delay_paths_ir(process.statements)):
                _fail("always process has a path without a positive delay", process.span)
            if trigger_schema:
                if not extended and process.trigger is not None and process.trigger.symbol in writes:
                    _fail("edge-triggered process cannot write its trigger variable",
                          process.trigger.span)
                for name in writes:
                    if name in single_writers:
                        from amsforge.frontend.edge_ownership import complementary_writers
                        previous = [module.event_processes[i] for i in single_writers[name]]
                        if module.schema_version == '1.11' and complementary_writers((*previous,process),name):
                            single_writers[name].append(len(process_accesses))
                            continue
                        _fail(f"multiple event process writers for variable '{name}'",
                              write_targets[name].span)
                    single_writers[name] = [len(process_accesses)]
            process_accesses.append((writes, accesses))

        if not trigger_schema:
            for later_index, (later_writes, later_accesses) in enumerate(process_accesses):
                for earlier_writes, earlier_accesses in process_accesses[:later_index]:
                    overlap = (later_writes & set(earlier_accesses)) | (earlier_writes & set(later_accesses))
                    if overlap:
                        name = next(name for name in declarations if name in overlap)
                        _fail(f"process-order conflict on variable '{name}'", later_accesses[name].span)
