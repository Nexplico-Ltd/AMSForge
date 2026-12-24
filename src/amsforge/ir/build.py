# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Lower eligible, resolved pure-analog semantics to AMS-IR 1.0."""

from __future__ import annotations

from amsforge.frontend.analyzer import AnalysisResult
from amsforge.frontend.diagnostics import (
    Diagnostic, DiagnosticCategory, Severity, SupportStatus,
)
from amsforge.frontend.semantic import (
    Domain, SemanticExpr, SemanticStatement, ValueType,
)
from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import (
    IRContribution, IRDeclaration, IRExpr, IRIf, IRModule, IRProcess, IRStatement,
)
from amsforge.ir.validate import IRValidationError, validate_ir


class IRBuildError(ValueError):
    """A source-located reason why no executable IR can be emitted."""

    def __init__(self, diagnostic: Diagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


def _fail(message: str, span: SourceSpan, construct: str, code: str = "AF5001") -> None:
    raise IRBuildError(Diagnostic(
        code, Severity.ERROR, DiagnosticCategory.SEMANTIC, message,
        span, construct, SupportStatus.INVALID,
    ))


class _Ids:
    """One allocator, traversed in source order with parents before children."""

    def __init__(self) -> None:
        self._next: dict[str, int] = {}

    def take(self, prefix: str) -> str:
        number = self._next.get(prefix, 0)
        self._next[prefix] = number + 1
        return f"{prefix}{number}"


_UNARY = {"+", "-", "!"}
_BINARY = {"+", "-", "*", "/", "%", "**", "==", "!=", "<", "<=", ">", ">=", "&&", "||"}
_KINDS = {"literal", "reference", "unary", "binary", "conditional", "call:V", "call:I", "call:transition", "call:ddt"}


def _eligible(result: AnalysisResult) -> None:
    """Check all frontend inventory, including nodes not reached by IR mapping."""
    if result.semantic_ast is None or result.semantic_module is None:
        if result.diagnostics:
            raise IRBuildError(result.diagnostics[0])
        raise ValueError("analysis result has no semantic module or diagnostic")

    rejected = {SupportStatus.DEFERRED, SupportStatus.UNSUPPORTED, SupportStatus.INVALID}
    for diagnostic in result.diagnostics:
        if diagnostic.support_status in rejected or diagnostic.severity is Severity.ERROR:
            raise IRBuildError(diagnostic)

    module = result.semantic_module
    nodes = [module, *module.declarations, *module.processes,
             *result.semantic_ast.expressions, *result.classified_constructs]

    def walk(statement: SemanticStatement) -> None:
        nodes.append(statement)
        for expression in statement.expressions:
            nodes.append(expression)
        for child in (*statement.then_statements, *statement.else_statements):
            walk(child)

    for process in module.processes:
        for statement in process.statements:
            walk(statement)

    blocked = [node for node in nodes if node.support_status in rejected]
    if blocked:
        node = min(blocked, key=lambda item: (
            item.span.end.offset - item.span.start.offset, item.span.start.offset,
        ))
        status = node.support_status
        construct = getattr(node, "kind", "module")
        milestone = node.target_milestone if status is SupportStatus.DEFERRED else None
        raise IRBuildError(Diagnostic(
            "AF3002" if status is SupportStatus.DEFERRED else
            "AF3003" if status is SupportStatus.UNSUPPORTED else "AF2003",
            Severity.WARNING if status is SupportStatus.DEFERRED else Severity.ERROR,
            DiagnosticCategory.SEMANTIC if status is SupportStatus.INVALID else DiagnosticCategory.SUPPORT,
            f"{construct} is {status.value}", node.span, construct, status, milestone,
        ))


def _expression(expr: SemanticExpr, ids: _Ids) -> IRExpr:
    if expr.value_type is ValueType.UNKNOWN or expr.domain is Domain.UNKNOWN:
        _fail("expression has unknown type or domain", expr.span, expr.kind)
    if expr.kind not in _KINDS:
        _fail(f"no AMS-IR mapping for expression '{expr.kind}'", expr.span, expr.kind)
    if expr.kind == "unary" and expr.operator not in _UNARY:
        _fail(f"no AMS-IR mapping for unary operator '{expr.operator}'", expr.span, expr.kind)
    if expr.kind == "binary" and expr.operator not in _BINARY:
        _fail(f"no AMS-IR mapping for binary operator '{expr.operator}'", expr.span, expr.kind)
    kind = {
        "call:V": "probe_v", "call:I": "probe_i", "call:transition": "transition", "call:ddt": "ddt",
    }.get(expr.kind, expr.kind)
    node_id = ids.take("e")
    if kind == "literal" and type(expr.literal_value) not in (int, float):
        _fail("numeric literal value is missing", expr.span, expr.kind)
    if kind == "reference" and expr.resolved_symbol is None:
        _fail("reference has no resolved symbol", expr.span, expr.kind)
    if kind in {"unary", "binary"} and expr.operator is None:
        _fail("expression operator is missing", expr.span, expr.kind)
    operands = tuple(_expression(item, ids) for item in expr.operands)
    return IRExpr(
        node_id, kind, ValueType.REAL if kind in {"transition", "ddt"} else expr.value_type,
        expr.span, operands,
        literal_value=expr.literal_value if kind == "literal" else None,
        symbol=expr.resolved_symbol.name if kind == "reference" else None,
        operator=expr.operator if kind in {"unary", "binary"} else None,
    )


def _statement(statement: SemanticStatement, ids: _Ids) -> IRStatement:
    if statement.kind == "contribution":
        if len(statement.expressions) != 2 or statement.then_statements or statement.else_statements:
            _fail("contribution requires target and value", statement.span, statement.kind)
        node_id = ids.take("s")
        target, value = (_expression(item, ids) for item in statement.expressions)
        if target.kind not in {"probe_v", "probe_i"}:
            _fail("contribution target must be a V/I probe", statement.span, statement.kind)
        return IRContribution(node_id, target, value, statement.span)
    if statement.kind == "if":
        if len(statement.expressions) != 1:
            _fail("analog if requires one condition", statement.span, statement.kind)
        node_id = ids.take("s")
        condition = _expression(statement.expressions[0], ids)
        then = tuple(_statement(item, ids) for item in statement.then_statements)
        otherwise = tuple(_statement(item, ids) for item in statement.else_statements)
        return IRIf(node_id, condition, then, otherwise, statement.span)
    _fail(f"no AMS-IR mapping for statement '{statement.kind}'", statement.span, statement.kind)


def _map_module(result: AnalysisResult, ids: _Ids | None = None) -> IRModule:
    ast = result.semantic_ast
    source = result.semantic_module
    assert ast is not None and source is not None
    ids = ids if ids is not None else _Ids()
    declaration_by_name = {}
    for statement in source.declarations:
        if len(statement.writes) != 1 or not statement.kind.startswith("declaration:"):
            _fail("declaration has no resolved name or kind", statement.span, statement.kind)
        name = statement.writes[0]
        if name in declaration_by_name:
            # A port and its electrical facet share one resolved symbol.
            if statement.expressions:
                _fail("merged declaration facet has an initializer", statement.span, name)
            continue
        declaration_by_name[name] = statement

    symbols = {symbol.name: symbol for symbol in ast.symbols}
    for port in source.ports:
        symbol = symbols.get(port)
        if symbol is None or symbol.kind != "port" or port not in declaration_by_name:
            _fail(f"undeclared header port '{port}'", ast.span, port)

    declarations = []
    processes = []
    items = [(statement.span.start.offset, "declaration", name, statement)
             for name, statement in declaration_by_name.items()]
    items.extend((process.span.start.offset, "process", None, process)
                 for process in source.processes)
    for _, kind, name, item in sorted(items, key=lambda entry: entry[0]):
        if kind == "declaration":
            symbol = symbols.get(name)
            if symbol is None or symbol.value_type is ValueType.UNKNOWN or symbol.domain is Domain.UNKNOWN:
                _fail(f"declaration '{name}' has unknown type or domain", item.span, name)
            if symbol.kind == "port_header":
                _fail(f"undeclared header port '{name}'", symbol.span, name)
            if len(item.expressions) > 1:
                _fail("declaration has unmapped expressions", item.span, name)
            node_id = ids.take("d")
            initializer = _expression(item.expressions[0], ids) if item.expressions else None
            declarations.append(IRDeclaration(
                node_id, name, symbol.kind, symbol.value_type, symbol.domain,
                symbol.span, initializer, symbol.port_direction,
            ))
        else:
            if item.kind != "analog" or item.domain is not Domain.ANALOG:
                _fail(f"no AMS-IR mapping for process '{item.kind}'", item.span, item.kind)
            node_id = ids.take("p")
            processes.append(IRProcess(
                node_id, tuple(_statement(statement, ids) for statement in item.statements), item.span,
            ))
    version = "1.9" if any(e.kind == "call:ddt" for e in result.semantic_ast.expressions) else "1.1"
    return IRModule(version, source.name, source.ports, tuple(declarations), tuple(processes), source.span)


def build_analog_ir(result: AnalysisResult) -> IRModule:
    """Build complete analog IR, or raise a source-located IRBuildError."""
    _eligible(result)
    module = _map_module(result)
    try:
        validate_ir(module)
    except IRValidationError as error:
        _fail(str(error), error.span or module.span, "AMS-IR", "AF5002")
    return module
