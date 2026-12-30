# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validation boundary and stable naming for ngspice lowering."""

from __future__ import annotations

from typing import Mapping

from amsforge.frontend.source import SourceSpan
from amsforge.ir import IRAnalogAssignment, IRContribution, IRDeclaration, IRExpr, IRIf, IRModule, IRProcess, IRValidationError, validate_ir

from amsforge.backends.ngspice.model import BackendContext, BackendDeclaration, BackendExpr, BackendModule, BackendStatement


_UNARY_OPERATORS = frozenset({"+", "-", "!"})
_BINARY_OPERATORS = frozenset({
    "+", "-", "*", "/", "%", "**", "==", "!=", "<", "<=", ">", ">=", "&&", "||",
})
# INP2N in the locked ngspice reads at most this many nodes for one OSDI device.
MAX_DEVICE_TERMINALS = 20
_OPERAND_KINDS = frozenset({"literal", "unary", "binary", "conditional", "probe_v", "probe_i", "transition", "ddt", "idtmod"})


class BackendLoweringError(ValueError):
    """An IR error reported at the originating source span."""

    def __init__(self, message: str, span: SourceSpan):
        super().__init__(message)
        self.span = span


def prepare_backend(module: IRModule) -> BackendContext:
    """Validate analog IR and assign deterministic backend declaration names."""
    if module.schema_version == "1.2" or module.event_processes:
        span = module.event_processes[0].span if module.event_processes else module.span
        raise BackendLoweringError("ngspice backend cannot lower event IR", span)
    if module.schema_version == "1.0" and module.ports:
        raise BackendLoweringError(
            "schema 1.0 does not encode port direction", module.span
        )
    try:
        validate_ir(module)
    except IRValidationError as exc:
        raise BackendLoweringError(str(exc), exc.span or module.span) from exc
    names = {
        item.name: f"af_d{index}"
        for index, item in enumerate(module.declarations)
    }
    return BackendContext(module=module, names=names)


def _parameter_order(declarations: tuple[IRDeclaration, ...]) -> tuple[IRDeclaration, ...]:
    """Topologically order parameters, using IR order to break independent ties."""
    parameters = {item.name: item for item in declarations if item.kind == "parameter"}
    ordered: list[IRDeclaration] = []
    visited: set[str] = set()

    def visit(item: IRDeclaration) -> None:
        if item.name in visited:
            return
        visited.add(item.name)
        if item.initializer is not None:
            for reference in _references(item.initializer):
                dependency = parameters.get(reference.symbol)
                if dependency is not None:
                    visit(dependency)
        ordered.append(item)

    for declaration in declarations:
        if declaration.kind == "parameter":
            visit(declaration)
    return tuple(ordered)


def _references(expr: IRExpr):
    if expr.kind == "reference":
        yield expr
    for child in expr.operands:
        yield from _references(child)


def _lower_declaration(item: IRDeclaration, names: Mapping[str, str]) -> BackendDeclaration:
    if item.kind == "port" and item.domain.value != "analog":
        raise BackendLoweringError("ngspice backend requires electrical ports", item.span)
    if item.kind == "variable":
        backend_kind = item.value_type.value
    elif item.kind in {"port", "electrical", "parameter", "real", "integer"}:
        backend_kind = item.kind
    else:
        raise BackendLoweringError(f"unmapped declaration kind: {item.kind}", item.span)
    initializer = _lower_expr(item.initializer, names) if item.initializer else None
    return BackendDeclaration(backend_kind, names[item.name], item.value_type,
                              item.span, item.port_direction, initializer)


def _lower_statement(item, names: Mapping[str, str]) -> BackendStatement:
    if isinstance(item, IRContribution):
        return BackendStatement("contribution", item.span,
                                target=_lower_expr(item.target, names),
                                value=_lower_expr(item.value, names), ir_id=item.id, origin_id=item.origin_id)
    if isinstance(item, IRAnalogAssignment):
        return BackendStatement("analog_assignment", item.span,
                                target=_lower_expr(item.target, names),
                                value=_lower_expr(item.value, names), ir_id=item.id, origin_id=item.origin_id)
    if isinstance(item, IRIf):
        return BackendStatement(
            "if", item.span, condition=_lower_expr(item.condition, names),
            then_statements=tuple(_lower_statement(child, names) for child in item.then_statements),
            else_statements=tuple(_lower_statement(child, names) for child in item.else_statements),
            ir_id=item.id, origin_id=item.origin_id,
        )
    raise BackendLoweringError(f"unmapped statement kind: {type(item).__name__}", item.span)


def _lower_process(item: IRProcess, names: Mapping[str, str]) -> tuple[BackendStatement, ...]:
    return tuple(_lower_statement(statement, names) for statement in item.statements)


def lower_ngspice(module: IRModule) -> BackendModule:
    """Lower validated analog IR into immutable backend-only records."""
    context = prepare_backend(module)
    if len(module.ports) > MAX_DEVICE_TERMINALS:
        first = module.ports[MAX_DEVICE_TERMINALS]
        span = next(item.span for item in module.declarations if item.name == first)
        raise BackendLoweringError(
            f"model needs {len(module.ports)} terminals but ngspice binds at most "
            f"{MAX_DEVICE_TERMINALS} to one device", span)
    ordered_parameters = iter(_parameter_order(module.declarations))
    declaration_order = tuple(
        next(ordered_parameters) if item.kind == "parameter" else item
        for item in module.declarations
    )
    from amsforge.backends.ngspice.integral import lower_integrals

    return lower_integrals(BackendModule(
        name="af_model", ports=tuple(context.names[name] for name in module.ports),
        declarations=tuple(_lower_declaration(item, context.names) for item in declaration_order),
        processes=tuple(_lower_process(process, context.names)
                        for process in module.analog_processes),
        names=context.names,
    ))


def _lower_expr(expr: IRExpr, names: Mapping[str, str]) -> BackendExpr:
    """Map one validated IR expression into source-mapped backend records."""
    if expr.kind == "unary" and expr.operator not in _UNARY_OPERATORS:
        raise BackendLoweringError(f"unmapped unary operator: {expr.operator!r}", expr.span)
    if expr.kind == "binary" and expr.operator not in _BINARY_OPERATORS:
        raise BackendLoweringError(f"unmapped binary operator: {expr.operator!r}", expr.span)
    if expr.kind == "reference":
        try:
            name = names[expr.symbol]
        except KeyError as exc:
            raise BackendLoweringError(f"unmapped reference: {expr.symbol!r}", expr.span) from exc
        return BackendExpr("reference", expr.span, name=name, ir_id=expr.id, origin_id=expr.origin_id)
    if expr.kind not in _OPERAND_KINDS:
        raise BackendLoweringError(f"unmapped expression {expr.kind!r}", expr.span)
    operands = tuple(_lower_expr(child, names) for child in expr.operands)
    return BackendExpr(expr.kind, expr.span, operands, expr.literal_value, operator=expr.operator, ir_id=expr.id, origin_id=expr.origin_id)
