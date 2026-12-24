# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Lower supported event processes to validated AMS-IR."""

from __future__ import annotations

from amsforge.frontend.analyzer import AnalysisResult
from amsforge.frontend.diagnostics import (
    Diagnostic, DiagnosticCategory, Severity, SupportStatus,
)
from amsforge.frontend.semantic import Domain, SemanticStatement, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir.build import IRBuildError, _Ids, _expression, _fail
from amsforge.ir.model import (
    IRBlockingAssignment, IRDeclaration, IRDelay, IREventCase, IREventCaseItem,
    IREventIf, IREventProcess, IREventTrigger, IRModule, IRNonblockingAssignment,
)
from amsforge.ir.validate import IRValidationError, validate_ir


def _reject(message: str, span: SourceSpan, construct: str) -> None:
    raise IRBuildError(Diagnostic(
        "AF5001", Severity.ERROR, DiagnosticCategory.SEMANTIC, message,
        span, construct, SupportStatus.INVALID,
    ))


def _check_event_eligibility(result: AnalysisResult) -> None:
    if result.semantic_ast is None or result.semantic_module is None:
        if result.diagnostics:
            diagnostic = result.diagnostics[0]
            raise IRBuildError(diagnostic)
        position = SourcePosition(0, 1, 1)
        _reject("analysis result has no semantic module or diagnostic",
                SourceSpan("<analysis>", position, position), "analysis")

    rejected = {SupportStatus.DEFERRED, SupportStatus.UNSUPPORTED, SupportStatus.INVALID}
    for diagnostic in result.diagnostics:
        if diagnostic.support_status in rejected or diagnostic.severity is Severity.ERROR:
            if diagnostic.support_status is SupportStatus.DEFERRED:
                owner = next((
                    process for process in result.semantic_module.processes
                    if process.span.start.offset <= diagnostic.span.start.offset < process.span.end.offset
                ), None)
                if owner is not None:
                    _reject(diagnostic.message, owner.span, diagnostic.construct)
            _reject(diagnostic.message, diagnostic.span, diagnostic.construct)

    for construct in result.classified_constructs:
        if construct.support_status in rejected:
            _reject(f"{construct.kind} is {construct.support_status.value}", construct.span, construct.kind)
    for expression in result.semantic_ast.expressions:
        if expression.support_status in rejected:
            _reject(f"expression '{expression.kind}' is {expression.support_status.value}",
                    expression.span, expression.kind)

    module = result.semantic_module
    if module.ports:
        declaration = next((
            item for item in module.declarations
            if item.writes and item.writes[0] in module.ports
        ), None)
        span = declaration.span if declaration is not None else module.span
        _reject("schema 1.2 event IR does not support ports", span, "port")
    if any(process.domain is Domain.ANALOG or process.kind == "analog" for process in module.processes):
        process = next(item for item in module.processes if item.domain is Domain.ANALOG or item.kind == "analog")
        _reject("schema 1.2 event IR does not support analog processes", process.span, "analog")
    for process in module.processes:
        if process.kind not in {"initial", "always"} or process.domain is not Domain.EVENT:
            _reject(f"event IR cannot map process '{process.kind}'", process.span, process.kind)
        if process.support_status is not SupportStatus.SUPPORTED:
            _reject(f"{process.kind} process contains {process.support_status.value} semantics",
                    process.span, process.kind)

    allowed_declaration_kinds = {"parameter", "variable"}
    allowed_source_types = {"integer", "real"}
    for declaration in module.declarations:
        if declaration.support_status in rejected:
            _reject(f"declaration is {declaration.support_status.value}",
                    declaration.span, declaration.kind)
        if not declaration.writes:
            _reject("declaration has no resolved name", declaration.span, "declaration")
        symbol = next((item for item in result.semantic_ast.symbols if item.name == declaration.writes[0]), None)
        if symbol is None:
            _reject("declaration has no resolved symbol", declaration.span, declaration.writes[0])
        source_type = declaration.kind.partition(":")[2]
        if (symbol.kind not in allowed_declaration_kinds
                or source_type not in allowed_source_types
                or symbol.value_type not in {ValueType.INTEGER, ValueType.REAL}):
            _reject(f"declaration kind '{symbol.kind}' is not eligible for event IR", symbol.span, symbol.kind)
        if symbol.kind == "variable" and declaration.expressions:
            _reject("variable initializers are not supported in event IR", declaration.span, symbol.name)
        if len(declaration.expressions) > 1:
            _reject("declaration has unmapped expressions", declaration.span, symbol.name)

    def check_statements(statements: tuple[SemanticStatement, ...]) -> None:
        for statement in statements:
            if statement.support_status is not SupportStatus.SUPPORTED:
                _reject(f"event statement '{statement.kind}' is not eligible", statement.span, statement.kind)
            if statement.kind == "delay":
                if statement.delay_ticks is None or statement.control_span is None or len(statement.expressions) != 1:
                    _reject("delay requires a validated integer literal", statement.span, "delay")
            elif statement.kind == "if":
                if len(statement.expressions) != 1:
                    _reject("if requires exactly one condition", statement.span, "if")
                check_statements(statement.then_statements)
                check_statements(statement.else_statements)
            elif statement.kind == "case":
                if len(statement.expressions) != 1:
                    _reject("case requires exactly one selector", statement.span, "case")
                for item in statement.case_items:
                    check_statements(item.statements)
            elif statement.kind in {"blocking_assignment", "nonblocking_assignment"}:
                if statement.then_statements or statement.else_statements or statement.case_items or len(statement.expressions) != 2:
                    _reject("event assignment requires exactly target and value expressions", statement.span, statement.kind)
            else:
                _reject(f"event statement '{statement.kind}' is not eligible", statement.span, statement.kind)

    for process in module.processes:
        check_statements(process.statements)


def _map_event_module(result: AnalysisResult, ids: _Ids | None = None) -> IRModule:
    ast = result.semantic_ast
    source = result.semantic_module
    assert ast is not None and source is not None
    ids = ids if ids is not None else _Ids()
    symbols = {symbol.name: symbol for symbol in ast.symbols}

    declarations_by_name: dict[str, SemanticStatement] = {}
    for item in source.declarations:
        name = item.writes[0]
        if name in declarations_by_name:
            _reject("duplicate declaration cannot be represented in event IR", item.span, name)
        declarations_by_name[name] = item

    declarations: list[IRDeclaration] = []
    processes: list[IREventProcess] = []
    items = [(item.span.start.offset, "declaration", name, item)
             for name, item in declarations_by_name.items()]
    items.extend((process.span.start.offset, "process", None, process) for process in source.processes)
    for _, kind, name, item in sorted(items, key=lambda entry: (entry[0], entry[1])):
        if kind == "declaration":
            symbol = symbols[name]
            initializer = _expression(item.expressions[0], ids) if item.expressions else None
            declarations.append(IRDeclaration(
                ids.take("d"), name, symbol.kind, symbol.value_type, symbol.domain,
                symbol.span, initializer, symbol.port_direction,
            ))
            continue

        process_id = ids.take("p")
        statements = _map_statements(item.statements, ids)
        if not _contains_assignment(statements):
            _reject(f"{item.kind} process body must contain an assignment", item.span, item.kind)
        trigger = None if item.trigger is None else IREventTrigger(
            item.trigger.edge, item.trigger.symbol, item.trigger.span,
        )
        processes.append(IREventProcess(process_id, item.kind, statements, item.span, trigger))

    all_statements = tuple(node for process in processes for node in _walk_event_statements(process.statements))
    has_conditional = any(isinstance(node, (IREventIf, IREventCase)) for node in all_statements)
    has_nonblocking = any(isinstance(node, IRNonblockingAssignment) for node in all_statements)
    has_delay = any(isinstance(node, IRDelay) for node in all_statements)
    version = (
        "1.7" if any(process.trigger is not None for process in processes)
        else "1.6" if any(process.kind == "always" for process in processes)
        else "1.5" if has_conditional
        else "1.4" if has_nonblocking
        else "1.3" if has_delay
        else "1.2"
    )
    return IRModule(version, source.name, (), tuple(declarations), (), source.span, tuple(processes))


def _map_statements(items: tuple[SemanticStatement, ...], ids: _Ids):
    mapped = []
    for item in items:
        node_id = ids.take("s")
        if item.kind == "delay":
            assert item.delay_ticks is not None and item.control_span is not None
            mapped.append(IRDelay(node_id, item.delay_ticks, item.control_span))
        elif item.kind in {"blocking_assignment", "nonblocking_assignment"}:
            target, value = (_expression(expression, ids) for expression in item.expressions)
            node_type = IRNonblockingAssignment if item.kind == "nonblocking_assignment" else IRBlockingAssignment
            mapped.append(node_type(node_id, target, value, item.span))
        elif item.kind == "if":
            mapped.append(IREventIf(
                node_id, _expression(item.expressions[0], ids),
                _map_statements(item.then_statements, ids),
                _map_statements(item.else_statements, ids), item.span,
            ))
        elif item.kind == "case":
            selector = _expression(item.expressions[0], ids)
            case_items = []
            for case_item in item.case_items:
                item_id = ids.take("s")
                labels = None if case_item.labels is None else tuple(
                    _expression(label, ids) for label in case_item.labels
                )
                case_items.append(IREventCaseItem(
                    item_id, labels, _map_statements(case_item.statements, ids), case_item.span,
                ))
            mapped.append(IREventCase(node_id, selector, tuple(case_items), item.span))
        else:
            _reject(f"event statement '{item.kind}' is not eligible", item.span, item.kind)
    return tuple(mapped)


def _walk_event_statements(statements):
    for statement in statements:
        yield statement
        if isinstance(statement, IREventIf):
            yield from _walk_event_statements(statement.then_statements)
            yield from _walk_event_statements(statement.else_statements)
        elif isinstance(statement, IREventCase):
            for item in statement.items:
                yield from _walk_event_statements(item.statements)


def _contains_assignment(statements) -> bool:
    return any(isinstance(node, (IRBlockingAssignment, IRNonblockingAssignment))
               for node in _walk_event_statements(statements))


def build_event_ir(result: AnalysisResult) -> IRModule:
    """Build the lowest compatible version of the event IR."""
    _check_event_eligibility(result)
    module = _map_event_module(result)
    try:
        validate_ir(module)
    except IRValidationError as error:
        _fail(str(error), error.span or module.span, "AMS-IR", "AF5002")
    return module
