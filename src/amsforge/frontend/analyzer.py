# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic source-level semantic and support analysis."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from amsforge.frontend.diagnostics import (
    Diagnostic,
    DiagnosticCategory,
    Severity,
    SupportStatus,
)
from amsforge.frontend.parser import parse_source, parse_text
from amsforge.frontend.semantic import (
    Domain, SemanticAST, SemanticExpr, SemanticModule, SemanticProcess,
    SemanticCaseItem, SemanticStatement, SemanticTrigger, ValueType,
)
from amsforge.frontend.support import SupportDecision, classify_construct
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.symbols import Scope, Symbol
from amsforge.frontend.syntax import (
    DeclarationKind,
    SyntaxAssignment,
    SyntaxBinary,
    SyntaxCase,
    SyntaxCall,
    SyntaxConcatenation,
    SyntaxConditional,
    SyntaxDelay,
    SyntaxExpression,
    SyntaxIf,
    SyntaxLiteral,
    SyntaxModule,
    SyntaxReference,
    SyntaxIndexedReference,
    SyntaxContribution,
    SyntaxUnary,
    SyntaxConstruct,
    SyntaxProcess,
    ProcessKind,
    AssignmentKind,
)
from amsforge.frontend.vectors import expand_vectors


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    semantic_ast: SemanticAST | None
    diagnostics: tuple[Diagnostic, ...]
    semantic_module: SemanticModule | None = None
    classified_constructs: tuple[ClassifiedConstruct, ...] = ()


@dataclass(frozen=True, slots=True)
class ClassifiedConstruct:
    kind: str
    span: SourceSpan
    support_status: SupportStatus
    target_milestone: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.support_status, SupportStatus):
            raise TypeError("classified construct support status must be a SupportStatus")
        if self.support_status is SupportStatus.DEFERRED and not self.target_milestone:
            raise ValueError("deferred classified constructs require a target milestone")
        if self.support_status is not SupportStatus.DEFERRED and self.target_milestone is not None:
            raise ValueError("only deferred classified constructs may have a target milestone")


def _diagnostic(code: str, message: str, span: SourceSpan, construct: str) -> Diagnostic:
    return Diagnostic(
        code, Severity.ERROR, DiagnosticCategory.SEMANTIC,
        message, span, construct, SupportStatus.INVALID,
    )


def _symbol_for(name: str, kind: str, data_type: str, span: SourceSpan,
                port_direction=None) -> Symbol:
    type_name = data_type.strip().lower()
    domain = Domain.ANALOG if type_name == "electrical" else (
        Domain.EVENT if type_name in {"reg", "logic", "bit", "wire", "tri"} else Domain.NONE
    )
    value_type = (
        ValueType.REAL if type_name in {"real", "electrical", "wreal"}
        else ValueType.INTEGER if type_name in {"integer", "reg", "logic", "bit", "wire", "tri"}
        else ValueType.UNKNOWN
    )
    return Symbol(name, kind, value_type, domain, span, port_direction)


def _collect_symbols(module: SyntaxModule) -> tuple[Scope, tuple[Diagnostic, ...]]:
    scope = Scope()
    diagnostics: list[Diagnostic] = []
    header_span = SourceSpan(module.span.path, module.span.start, module.span.start)
    for name in module.ports:
        duplicate = scope.define(Symbol(name, "port_header", ValueType.UNKNOWN, Domain.NONE, header_span))
        if duplicate:
            diagnostics.append(duplicate)

    kind_map = {
        DeclarationKind.PORT: "port",
        DeclarationKind.PARAMETER: "parameter",
        DeclarationKind.VARIABLE: "variable",
        DeclarationKind.NET: "net",
        DeclarationKind.OTHER: "declaration",
    }
    for declaration in sorted(module.declarations, key=lambda item: item.span.start.offset):
        type_name = declaration.data_type.strip().lower()
        kind = "electrical" if type_name == "electrical" else kind_map[declaration.kind]
        for declarator in declaration.declarators:
            symbol = _symbol_for(
                declarator.name, kind, type_name, declarator.span, declaration.port_direction
            )
            existing = scope.resolve(symbol.name)
            if (existing is not None and existing.port_direction is not None
                    and symbol.port_direction is not None
                    and existing.port_direction is not symbol.port_direction):
                diagnostics.append(_diagnostic(
                    "AF2001", f"conflicting port direction for '{symbol.name}'",
                    declaration.span, symbol.name,
                ))
                continue
            if existing is not None and scope.merge_facet(symbol):
                continue
            duplicate = scope.define(symbol)
            if duplicate:
                diagnostics.append(duplicate)
    diagnostics.sort(key=lambda item: (item.span.path, item.span.start.offset, item.span.end.offset, item.code))
    return scope, tuple(diagnostics)


def _children(expression: SyntaxExpression) -> tuple[SyntaxExpression, ...]:
    if isinstance(expression, SyntaxIndexedReference):
        return (expression.reference, *expression.indices)
    if isinstance(expression, SyntaxUnary):
        return (expression.operand,)
    if isinstance(expression, SyntaxBinary):
        return (expression.left, expression.right)
    if isinstance(expression, SyntaxConditional):
        return (expression.condition, expression.if_true, expression.if_false)
    if isinstance(expression, SyntaxConcatenation):
        return expression.elements
    if isinstance(expression, SyntaxCall):
        return tuple(
            item for argument in expression.arguments
            for item in (argument if isinstance(argument, tuple) else (argument,))
        )
    return ()


def _has_unresolved_reference(expression: SemanticExpr) -> bool:
    return (
        expression.kind == "reference" and expression.resolved_symbol is None
    ) or any(_has_unresolved_reference(child) for child in expression.operands)


def _has_type_diagnostic(span: SourceSpan, diagnostics: list[Diagnostic]) -> bool:
    return any(
        item.code == "AF2003"
        and item.span.path == span.path
        and span.start.offset <= item.span.start.offset
        and item.span.end.offset <= span.end.offset
        for item in diagnostics
    )


def _analyze_expression(
    expression: SyntaxExpression,
    scope: Scope,
    diagnostics: list[Diagnostic],
) -> SemanticExpr:
    operands = tuple(_analyze_expression(item, scope, diagnostics) for item in _children(expression))
    symbol: Symbol | None = None
    kind = "expression"
    value_type = ValueType.UNKNOWN
    domain = Domain.NONE
    if isinstance(expression, SyntaxLiteral):
        kind = "literal"
        if isinstance(expression.value, bool):
            value_type = ValueType.BOOLEAN
        elif isinstance(expression.value, int):
            value_type = ValueType.INTEGER
        elif isinstance(expression.value, float):
            value_type = ValueType.REAL
    elif isinstance(expression, SyntaxReference):
        kind = "reference"
        symbol = scope.resolve(expression.name)
        if symbol is None:
            diagnostics.append(_diagnostic(
                "AF2002", f"undefined symbol '{expression.name}'", expression.span, expression.name
            ))
        else:
            value_type, domain = symbol.value_type, symbol.domain
    elif isinstance(expression, SyntaxCall):
        kind = f"call:{expression.function}"
        if expression.function.lower() in {"v", "i"}:
            value_type, domain = ValueType.REAL, Domain.ANALOG
        elif expression.function.lower() in {"transition", "ddt"}:
            value_type = ValueType.REAL
            domain = Domain.ANALOG if expression.function.lower() == "ddt" else (operands[0].domain if operands else Domain.NONE)
        elif operands:
            value_type = operands[0].value_type
            domain = operands[0].domain
    elif isinstance(expression, SyntaxConcatenation):
        kind = "concatenation"
    elif isinstance(expression, SyntaxIndexedReference):
        kind = "indexed reference"
        value_type, domain = operands[0].value_type, operands[0].domain
    elif isinstance(expression, SyntaxUnary):
        kind = "unary"
        operand = operands[0]
        if expression.operator in {"!", "~"}:
            value_type = ValueType.BOOLEAN if expression.operator == "!" else operand.value_type
        elif operand.value_type in {ValueType.INTEGER, ValueType.REAL}:
            value_type = operand.value_type
            domain = operand.domain
        elif not _has_unresolved_reference(operand):
            diagnostics.append(_diagnostic("AF2003", "unary arithmetic requires a numeric operand", expression.span, expression.operator))
    elif isinstance(expression, SyntaxBinary):
        kind = "binary"
        left, right = operands
        operator = expression.operator
        numeric_pair = left.value_type in {ValueType.INTEGER, ValueType.REAL} and right.value_type in {ValueType.INTEGER, ValueType.REAL}
        if operator in {"==", "!=", "===", "!==", "<", "<=", ">", ">=", "&&", "||"}:
            logical_pair = all(item.value_type in {ValueType.INTEGER, ValueType.REAL, ValueType.BOOLEAN} for item in (left, right))
            valid_pair = logical_pair if operator in {"&&", "||"} else numeric_pair
            if not valid_pair and not (_has_unresolved_reference(left) or _has_unresolved_reference(right)):
                diagnostics.append(_diagnostic("AF2003", "comparison and logical operators require numeric operands", expression.span, operator))
            value_type = ValueType.BOOLEAN if valid_pair else ValueType.UNKNOWN
        elif operator in {"+", "-", "*", "/", "%", "**", "<<", ">>", "&", "|", "^"}:
            if not numeric_pair and not (_has_unresolved_reference(left) or _has_unresolved_reference(right)):
                diagnostics.append(_diagnostic("AF2003", "arithmetic operators require numeric operands", expression.span, operator))
            elif numeric_pair:
                value_type = ValueType.REAL if ValueType.REAL in {left.value_type, right.value_type} else ValueType.INTEGER
                domain = Domain.ANALOG if Domain.ANALOG in {left.domain, right.domain} else Domain.NONE
    elif isinstance(expression, SyntaxConditional):
        kind = "conditional"
        condition, when_true, when_false = operands
        if (
            condition.value_type not in {ValueType.INTEGER, ValueType.REAL, ValueType.BOOLEAN}
            and not _has_unresolved_reference(condition)
        ):
            diagnostics.append(_diagnostic(
                "AF2003", "conditional test must be numeric or boolean",
                expression.condition.span, "conditional test",
            ))
        if when_true.value_type in {ValueType.INTEGER, ValueType.REAL} and when_false.value_type in {ValueType.INTEGER, ValueType.REAL}:
            value_type = ValueType.REAL if ValueType.REAL in {when_true.value_type, when_false.value_type} else ValueType.INTEGER
            domain = Domain.ANALOG if Domain.ANALOG in {when_true.domain, when_false.domain} else Domain.NONE
        else:
            for syntax_branch, semantic_branch in (
                (expression.if_true, when_true), (expression.if_false, when_false)
            ):
                if (
                    semantic_branch.value_type not in {ValueType.INTEGER, ValueType.REAL}
                    and not _has_unresolved_reference(semantic_branch)
                ):
                    diagnostics.append(_diagnostic(
                        "AF2003", "conditional branches must be numeric",
                        syntax_branch.span, "conditional branch",
                    ))

    return SemanticExpr(
        kind, value_type, domain, operands, expression.span,
        SupportStatus.SUPPORTED, resolved_symbol=symbol,
        literal_value=expression.value if isinstance(expression, SyntaxLiteral)
        and type(expression.value) in (int, float) else None,
        operator=expression.operator if isinstance(expression, (SyntaxUnary, SyntaxBinary)) else None,
    )


def _module_expressions(module: SyntaxModule) -> tuple[SyntaxExpression, ...]:
    result: list[SyntaxExpression] = []

    for declaration in module.declarations:
        for declarator in declaration.declarators:
            result.extend(declarator.dimensions)
            if declarator.initializer is not None:
                result.append(declarator.initializer)
    for process in sorted(module.processes, key=lambda item: item.span.start.offset):
        result.extend(event.expression for event in process.sensitivity)
        for statement in _walk_statements(process.statements):
            if isinstance(statement, SyntaxIf):
                result.append(statement.condition)
            elif isinstance(statement, SyntaxCase):
                result.append(statement.expression)
                for item in statement.items:
                    result.extend(item.labels or ())
            elif isinstance(statement, SyntaxDelay):
                result.append(statement.duration)
            elif isinstance(statement, (SyntaxContribution, SyntaxAssignment)):
                result.extend((statement.target, statement.value))
                if isinstance(statement, SyntaxAssignment):
                    result.extend(statement.indices)
                if isinstance(statement, SyntaxAssignment) and statement.delay is not None:
                    result.append(statement.delay)
    return tuple(result)


def _walk_statements(statements: tuple[object, ...]):
    for statement in statements:
        if isinstance(statement, tuple):
            yield from _walk_statements(statement)
            continue
        yield statement
        if isinstance(statement, SyntaxIf):
            yield from _walk_statements((*statement.then_statements, *statement.else_statements))
        elif isinstance(statement, SyntaxCase):
            for item in statement.items:
                yield from _walk_statements(item.statements)
        elif isinstance(statement, SyntaxDelay):
            yield from _walk_statements(statement.statements)


_STATUS_PRIORITY = {
    SupportStatus.SUPPORTED: 0,
    SupportStatus.DEFERRED: 1,
    SupportStatus.UNSUPPORTED: 2,
    SupportStatus.INVALID: 3,
}


def _aggregate_status(*nodes: object) -> tuple[SupportStatus, str | None]:
    status = max((node.support_status for node in nodes), key=_STATUS_PRIORITY.get, default=SupportStatus.SUPPORTED)
    milestone = next((node.target_milestone for node in nodes if node.support_status is SupportStatus.DEFERRED), None)
    return status, milestone if status is SupportStatus.DEFERRED else None


def _support_diagnostic(
    diagnostics: list[Diagnostic], code: str, construct: str, span: SourceSpan,
    status: SupportStatus, milestone: str | None = None,
) -> None:
    category = DiagnosticCategory.DOMAIN if code.startswith("AF4") else DiagnosticCategory.SUPPORT
    severity = Severity.WARNING if status is SupportStatus.DEFERRED else Severity.ERROR
    message = f"{construct} is deferred to {milestone}" if milestone else f"{construct} is {status.value}"
    diagnostics.append(Diagnostic(
        code, severity, category, message, span, construct, status, milestone,
    ))


def _classify_expression(
    expression: SemanticExpr, context: Domain, diagnostics: list[Diagnostic],
) -> SemanticExpr:
    operands = tuple(_classify_expression(item, context, diagnostics) for item in expression.operands)
    status, milestone = _aggregate_status(*operands)
    if expression.kind.startswith("call:"):
        name = expression.kind[5:]
        decision = classify_construct(name, context="call")
        if decision.status is not SupportStatus.SUPPORTED:
            code = "AF3002" if decision.status is SupportStatus.DEFERRED else "AF3003"
            _support_diagnostic(diagnostics, code, name, expression.span, decision.status, decision.target_milestone)
        invalid_access = name.lower() in {"v", "i"} and (
            context is Domain.EVENT or any(
                operand.kind == "reference" and operand.resolved_symbol is not None
                and operand.resolved_symbol.domain is not Domain.ANALOG
                for operand in operands
            )
        )
        if invalid_access:
            _support_diagnostic(diagnostics, "AF4001", name, expression.span, SupportStatus.INVALID)
            status, milestone = SupportStatus.INVALID, None
        elif _STATUS_PRIORITY[decision.status] > _STATUS_PRIORITY[status]:
            status, milestone = decision.status, decision.target_milestone
    elif expression.kind in {"concatenation", "indexed reference"}:
        _support_diagnostic(
            diagnostics, "AF3003", expression.kind, expression.span,
            SupportStatus.UNSUPPORTED,
        )
        if _STATUS_PRIORITY[SupportStatus.UNSUPPORTED] > _STATUS_PRIORITY[status]:
            status, milestone = SupportStatus.UNSUPPORTED, None
    if any(
        item.code.startswith("AF2") and item.span == expression.span
        for item in diagnostics
    ):
        status, milestone = SupportStatus.INVALID, None
    return replace(expression, operands=operands, support_status=status, target_milestone=milestone)


def _expression_references(expression: SyntaxExpression) -> tuple[SyntaxReference, ...]:
    if isinstance(expression, SyntaxReference):
        return (expression,)
    if isinstance(expression, tuple):
        return tuple(ref for item in expression for ref in _expression_references(item))
    return tuple(ref for child in _children(expression) for ref in _expression_references(child))


def _ordered_names(references: list[SyntaxReference]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ref.name for ref in sorted(references, key=lambda ref: ref.span.start.offset)))


def _classify_construct(
    construct: SyntaxConstruct, diagnostics: list[Diagnostic],
    classified: list[ClassifiedConstruct],
) -> tuple[SupportStatus, str | None]:
    if construct.kind.startswith("call:"):
        name = construct.kind[5:]
        decision = classify_construct(name, context="call")
        if decision.status is not SupportStatus.SUPPORTED:
            _support_diagnostic(
                diagnostics, "AF3002" if decision.status is SupportStatus.DEFERRED else "AF3003",
                name, construct.span, decision.status, decision.target_milestone,
            )
        children = [_classify_construct(item, diagnostics, classified) for item in construct.children]
        statuses = [(decision.status, decision.target_milestone), *children]
    else:
        children = [_classify_construct(item, diagnostics, classified) for item in construct.children]
        cross_event = construct.kind == "event_statement" and any(
            item.kind == "call:cross" for item in construct.children
        )
        decision = SupportDecision(SupportStatus.DEFERRED, "v0.3") if cross_event else SupportDecision(SupportStatus.UNSUPPORTED)
        code = "AF3002" if cross_event else "AF3004" if construct.kind == "event_statement" else "AF3001"
        _support_diagnostic(diagnostics, code, construct.kind, construct.span, decision.status, decision.target_milestone)
        statuses = [(decision.status, decision.target_milestone), *children]
    status = max((item[0] for item in statuses), key=_STATUS_PRIORITY.get)
    milestone = next((item[1] for item in statuses if item[0] is SupportStatus.DEFERRED), None)
    final_milestone = milestone if status is SupportStatus.DEFERRED else None
    classified.append(ClassifiedConstruct(construct.kind, construct.span, status, final_milestone))
    return status, final_milestone


def _build_statements(
    statements: tuple[object, ...], expressions: dict[SourceSpan, SemanticExpr],
    domain: Domain, diagnostics: list[Diagnostic], classified: list[ClassifiedConstruct],
) -> tuple[SemanticStatement, ...]:
    result: list[SemanticStatement] = []
    for statement in statements:
        if isinstance(statement, tuple):
            result.extend(_build_statements(statement, expressions, domain, diagnostics, classified))
            continue
        syntax_expressions: list[SyntaxExpression] = []
        reads: list[SyntaxReference] = []
        writes: list[SyntaxReference] = []
        children: tuple[object, ...] = ()
        then_statements: tuple[SemanticStatement, ...] = ()
        else_statements: tuple[SemanticStatement, ...] = ()
        case_items: tuple[SemanticCaseItem, ...] = ()
        kind = "statement"
        decision = SupportDecision(SupportStatus.SUPPORTED)
        control_span: SourceSpan | None = None
        delay_ticks: int | None = None
        if isinstance(statement, SyntaxContribution):
            kind = "contribution"
            syntax_expressions.extend((statement.target, statement.value))
            reads.extend(_expression_references(statement.value))
            writes.extend(_expression_references(statement.target))
            if domain is Domain.EVENT:
                _support_diagnostic(diagnostics, "AF4001", kind, statement.span, SupportStatus.INVALID)
                decision = SupportDecision(SupportStatus.INVALID)
        elif isinstance(statement, SyntaxAssignment):
            kind = "nonblocking_assignment" if statement.kind is AssignmentKind.NONBLOCKING else "blocking_assignment"
            syntax_expressions.extend((statement.target, statement.value))
            syntax_expressions.extend(statement.indices)
            reads.extend(ref for index in statement.indices for ref in _expression_references(index))
            reads.extend(_expression_references(statement.value))
            writes.extend(_expression_references(statement.target))
            if statement.delay is not None:
                syntax_expressions.append(statement.delay)
                reads.extend(_expression_references(statement.delay))
        elif isinstance(statement, SyntaxIf):
            kind = "if"
            syntax_expressions.append(statement.condition)
            reads.extend(_expression_references(statement.condition))
            then_statements = _build_statements(
                statement.then_statements, expressions, domain, diagnostics, classified,
            )
            else_statements = _build_statements(
                statement.else_statements, expressions, domain, diagnostics, classified,
            )
        elif isinstance(statement, SyntaxCase):
            kind = "case"
            syntax_expressions.append(statement.expression)
            reads.extend(_expression_references(statement.expression))
            seen_default = False
            built_items: list[SemanticCaseItem] = []
            for case_item in statement.items:
                if case_item.labels is None:
                    if seen_default:
                        diagnostics.append(_diagnostic(
                            "AF2007", "case statement has more than one default item",
                            case_item.span, "duplicate default",
                        ))
                    seen_default = True
                    semantic_labels = None
                else:
                    reads.extend(
                        ref for label in case_item.labels for ref in _expression_references(label)
                    )
                    semantic_labels = tuple(
                        expressions[label.span] for label in case_item.labels
                        if label.span in expressions
                    )
                built_items.append(SemanticCaseItem(
                    semantic_labels,
                    _build_statements(case_item.statements, expressions, domain, diagnostics, classified),
                    case_item.span,
                ))
            case_items = tuple(built_items)
        elif isinstance(statement, SyntaxDelay):
            kind = "delay"
            syntax_expressions.append(statement.duration)
            reads.extend(_expression_references(statement.duration))
            children = statement.statements
            control_span = statement.control_span
            delay_ticks = statement.literal_ticks
        elif isinstance(statement, SyntaxConstruct):
            kind = statement.kind
            status, milestone = _classify_construct(statement, diagnostics, classified)
            decision = SupportDecision(status, milestone)

        if kind in {"blocking_assignment", "nonblocking_assignment", "if", "case", "delay"}:
            if kind == "delay" and domain is Domain.EVENT and (
                delay_ticks is None or not statement.statements
            ):
                diagnostics.append(_diagnostic(
                    "AF2005",
                    "event delay requires a nonnegative decimal integer literal and a nonempty body",
                    control_span or statement.span, "delay",
                ))
                decision = SupportDecision(SupportStatus.INVALID)
            else:
                context = "event_process" if domain is Domain.EVENT else "analog_process"
                decision = classify_construct(kind, context=context)
                if decision.status is SupportStatus.UNSUPPORTED and domain is Domain.ANALOG:
                    _support_diagnostic(diagnostics, "AF4002", kind, statement.span, SupportStatus.INVALID)
                    decision = SupportDecision(SupportStatus.INVALID)
                elif decision.status is SupportStatus.DEFERRED:
                    _support_diagnostic(diagnostics, "AF3002", kind, statement.span, decision.status, decision.target_milestone)

        if isinstance(statement, SyntaxAssignment) and statement.indices and domain is Domain.EVENT:
            diagnostics.append(_diagnostic(
                "AF2006", "indexed assignment target is unsupported", statement.target.span, "indexed_assignment",
            ))
            decision = SupportDecision(SupportStatus.INVALID)
        semantic_expressions = tuple(expressions[item.span] for item in syntax_expressions if item.span in expressions)
        expression_status, expression_milestone = _aggregate_status(*semantic_expressions)
        statuses = [
            (decision.status, decision.target_milestone),
            (expression_status, expression_milestone),
        ]
        statuses.extend(
            (item.support_status, item.target_milestone)
            for item in (*then_statements, *else_statements)
        )
        statuses.extend(
            (child.support_status, child.target_milestone)
            for case_item in case_items for child in case_item.statements
        )
        statuses.extend(
            (label.support_status, label.target_milestone)
            for case_item in case_items for label in case_item.labels or ()
        )
        status = max((item[0] for item in statuses), key=_STATUS_PRIORITY.get)
        milestone = next((item[1] for item in statuses if item[0] is SupportStatus.DEFERRED), None)
        result.append(SemanticStatement(
            kind, semantic_expressions, _ordered_names(reads), _ordered_names(writes),
            statement.span, status, milestone if status is SupportStatus.DEFERRED else None,
            then_statements=then_statements, else_statements=else_statements,
            case_items=case_items,
            control_span=control_span, delay_ticks=delay_ticks,
        ))
        result.extend(_build_statements(children, expressions, domain, diagnostics, classified))
    return tuple(result)


def _positive_delay_paths(
    statements: tuple[SemanticStatement, ...],
    incoming: frozenset[bool] = frozenset({False}),
) -> frozenset[bool]:
    states = incoming
    for statement in statements:
        if statement.kind == "delay" and statement.delay_ticks is not None:
            if statement.delay_ticks > 0:
                states = frozenset({True})
        elif statement.kind == "if":
            states = (
                _positive_delay_paths(statement.then_statements, states)
                | _positive_delay_paths(statement.else_statements, states)
            )
        elif statement.kind == "case":
            arms = [
                _positive_delay_paths(item.statements, states)
                for item in statement.case_items
            ]
            if not any(item.labels is None for item in statement.case_items):
                arms.append(states)
            states = frozenset().union(*arms)
    return states


def _build_process(
    process: SyntaxProcess, expressions: dict[SourceSpan, SemanticExpr],
    diagnostics: list[Diagnostic], classified: list[ClassifiedConstruct],
    edge_module_eligible: bool = False,
) -> SemanticProcess:
    domain = {
        ProcessKind.ANALOG: Domain.ANALOG,
        ProcessKind.INITIAL: Domain.EVENT,
        ProcessKind.ALWAYS: Domain.EVENT,
    }.get(process.kind, Domain.UNKNOWN)
    if domain is Domain.UNKNOWN:
        _support_diagnostic(diagnostics, "AF4003", str(process.kind), process.span, SupportStatus.INVALID)
        decision = SupportDecision(SupportStatus.INVALID)
    else:
        decision = classify_construct(process.kind.value, context="process")
        if decision.status is SupportStatus.DEFERRED:
            _support_diagnostic(diagnostics, "AF3002", process.kind.value, process.span, decision.status, decision.target_milestone)

    statements = _build_statements(process.statements, expressions, domain, diagnostics, classified)
    sensitivity = [ref for event in process.sensitivity for ref in _expression_references(event.expression)]
    reads = list(sensitivity)
    writes: list[SyntaxReference] = []
    for statement in process.statements:
        for item in _walk_statements((statement,)):
            if isinstance(item, SyntaxContribution):
                reads.extend(_expression_references(item.value))
                writes.extend(_expression_references(item.target))
            elif isinstance(item, SyntaxAssignment):
                reads.extend(ref for index in item.indices for ref in _expression_references(index))
                reads.extend(_expression_references(item.value))
                writes.extend(_expression_references(item.target))
            elif isinstance(item, SyntaxIf):
                reads.extend(_expression_references(item.condition))
            elif isinstance(item, SyntaxCase):
                reads.extend(_expression_references(item.expression))
                reads.extend(
                    ref for case_item in item.items for label in (case_item.labels or ())
                    for ref in _expression_references(label)
                )
            elif isinstance(item, SyntaxDelay):
                reads.extend(_expression_references(item.duration))
    write_names = _ordered_names(writes)
    trigger: SemanticTrigger | None = None
    is_edge_process = process.kind is ProcessKind.ALWAYS and any(
        event.edge in {"posedge", "negedge"} for event in process.sensitivity
    )
    nested_event = next((
        item for item in _walk_statements(process.statements)
        if isinstance(item, SyntaxConstruct) and item.kind == "event_statement"
    ), None)
    if is_edge_process:
        edge_event = process.sensitivity[0] if len(process.sensitivity) == 1 else None
        edge_expression = (
            expressions.get(edge_event.expression.span) if edge_event is not None else None
        )
        symbol = edge_expression.resolved_symbol if edge_expression is not None else None
        eligible = (
            edge_module_eligible
            and edge_event is not None
            and edge_event.edge in {"posedge", "negedge"}
            and isinstance(edge_event.expression, SyntaxReference)
            and symbol is not None
            and symbol.kind == "variable"
            and symbol.value_type is ValueType.INTEGER
            and symbol.name not in write_names
            and nested_event is None
        )
        if eligible:
            trigger = SemanticTrigger(edge_event.edge, symbol.name, edge_event.span)
        else:
            diagnostic_span = (
                nested_event.span if nested_event is not None
                else edge_event.span if edge_event is not None
                else process.sensitivity[0].span if process.sensitivity
                else process.span
            )
            diagnostics.append(_diagnostic(
                "AF2009",
                "edge process requires one posedge/negedge on a scalar integer variable that the process does not write",
                diagnostic_span,
                "edge trigger",
            ))
    else:
        for event in process.sensitivity:
            if process.kind is ProcessKind.ALWAYS:
                _support_diagnostic(
                    diagnostics, "AF3002", event.edge or "event control", event.span,
                    SupportStatus.DEFERRED, "v0.2",
                )
            elif event.edge:
                edge_decision = classify_construct(event.edge, context="event_process")
                _support_diagnostic(diagnostics, "AF3002", event.edge, event.span, edge_decision.status, edge_decision.target_milestone)
    for event in process.sensitivity:
        if event.edge in {"posedge", "negedge"}:
            classified.append(ClassifiedConstruct(
                event.edge, event.span,
                SupportStatus.SUPPORTED if trigger is not None else SupportStatus.INVALID,
            ))
    if (
        process.kind is ProcessKind.ALWAYS and not process.sensitivity
        and all(item.support_status is SupportStatus.SUPPORTED for item in statements)
        and False in _positive_delay_paths(statements)
    ):
        diagnostics.append(_diagnostic(
            "AF2008", "always process has a path without a positive delay",
            process.span, "always",
        ))
    statuses = [(decision.status, decision.target_milestone)]
    statuses.extend((item.support_status, item.target_milestone) for item in statements)
    for event in process.sensitivity:
        if process.kind is ProcessKind.ALWAYS and trigger is None:
            statuses.append((SupportStatus.INVALID, None) if is_edge_process else (SupportStatus.DEFERRED, "v0.2"))
        elif event.edge and trigger is None:
            statuses.append((SupportStatus.DEFERRED, "v0.2"))
        expression = expressions.get(event.expression.span)
        if expression is not None:
            statuses.append((expression.support_status, expression.target_milestone))
    if any(
        item.support_status is SupportStatus.INVALID
        and process.span.start.offset <= item.span.start.offset
        and item.span.end.offset <= process.span.end.offset
        for item in diagnostics
    ):
        statuses.append((SupportStatus.INVALID, None))
    status = max((item[0] for item in statuses), key=_STATUS_PRIORITY.get)
    milestone = next((item[1] for item in statuses if item[0] is SupportStatus.DEFERRED), None)
    if status is not SupportStatus.DEFERRED:
        milestone = None
    return SemanticProcess(
        process.kind.value if isinstance(process.kind, ProcessKind) else str(process.kind),
        domain, statements, _ordered_names(reads), write_names,
        process.span, status, milestone,
        trigger,
    )


def _analyze_module(module: SyntaxModule, *, mixed: bool = False) -> AnalysisResult:
    expansion = expand_vectors(module)
    if expansion.diagnostics:
        return _parse_failure_result(expansion.diagnostics)
    module = expansion.module
    scope, found = _collect_symbols(module)
    diagnostics = list(found)
    classified: list[ClassifiedConstruct] = []
    semantic_exprs = tuple(
        _analyze_expression(expression, scope, diagnostics)
        for expression in _module_expressions(module)
    )
    flat: list[SemanticExpr] = []

    def flatten(item: SemanticExpr) -> None:
        flat.append(item)
        for operand in item.operands:
            flatten(operand)

    for item in semantic_exprs:
        flatten(item)
    flat.sort(key=lambda item: (item.span.start.offset, item.span.end.offset, item.kind))
    from amsforge.frontend.derivative_check import check_source_derivatives
    diagnostics.extend(check_source_derivatives(module, flat, mixed=mixed))

    for process in module.processes:
        for statement in _walk_statements(process.statements):
            if isinstance(statement, SyntaxContribution):
                target = statement.target
                if not (isinstance(target, SyntaxCall) and target.function.lower() in {"v", "i"}):
                    diagnostics.append(_diagnostic("AF2004", "invalid contribution target", target.span, "contribution target"))
                value = next((item for item in flat if item.span == statement.value.span), None)
                if value is not None and (
                    value.value_type not in {ValueType.REAL, ValueType.INTEGER}
                    and not _has_unresolved_reference(value)
                    and value.kind != "concatenation"
                ) and not _has_type_diagnostic(value.span, diagnostics):
                    diagnostics.append(_diagnostic("AF2003", "contribution value must be numeric", value.span, "contribution value"))
            elif isinstance(statement, SyntaxAssignment):
                target_symbol = scope.resolve(statement.target.name) if isinstance(statement.target, SyntaxReference) else None
                if target_symbol is not None and target_symbol.kind not in {"variable", "net", "port"}:
                    diagnostics.append(_diagnostic("AF2004", "invalid assignment target", statement.target.span, statement.target.name))
                value = next((item for item in flat if item.span == statement.value.span), None)
                if value is not None and (
                    value.value_type not in {ValueType.REAL, ValueType.INTEGER}
                    and not _has_unresolved_reference(value)
                    and value.kind != "concatenation"
                ) and not _has_type_diagnostic(value.span, diagnostics):
                    diagnostics.append(_diagnostic("AF2003", "assignment value must be numeric", value.span, "assignment value"))

    process_contexts = [
        (process.span, Domain.ANALOG if process.kind is ProcessKind.ANALOG else Domain.EVENT)
        for process in module.processes
    ]

    def context_for(expression: SemanticExpr) -> Domain:
        return next((
            domain for span, domain in process_contexts
            if span.start.offset <= expression.span.start.offset
            and expression.span.end.offset <= span.end.offset
        ), Domain.NONE)

    classified_roots = tuple(
        _classify_expression(item, context_for(item), diagnostics) for item in semantic_exprs
    )
    classified_flat: list[SemanticExpr] = []

    def flatten_classified(item: SemanticExpr) -> None:
        classified_flat.append(item)
        for operand in item.operands:
            flatten_classified(operand)

    for item in classified_roots:
        flatten_classified(item)
    classified_flat.sort(key=lambda item: (item.span.start.offset, item.span.end.offset, item.kind))
    expression_lookup = {item.span: item for item in classified_flat}

    declarations: list[SemanticStatement] = []
    for declaration in module.declarations:
        for declarator in declaration.declarators:
            source_exprs = (*declarator.dimensions, *((declarator.initializer,) if declarator.initializer is not None else ()))
            values = tuple(expression_lookup[item.span] for item in source_exprs if item.span in expression_lookup)
            status, milestone = _aggregate_status(*values)
            if declarator.dimensions:
                _support_diagnostic(diagnostics, "AF3004", "array declaration", declarator.span, SupportStatus.UNSUPPORTED)
                status, milestone = SupportStatus.UNSUPPORTED, None
            declarations.append(SemanticStatement(
                f"declaration:{declaration.data_type}", values, (), (declarator.name,),
                declarator.span, status, milestone, declaration_kind=declaration.kind.value,
                port_direction=declaration.port_direction,
            ))

    edge_module_eligible = (
        (mixed or not module.ports)
        and not module.other_constructs
        and (mixed or all(process.kind is not ProcessKind.ANALOG for process in module.processes))
        and all(
            (declaration.data_type.strip().lower() in ({"integer", "real", "electrical"} if mixed else {"integer", "real"})
             or (mixed and declaration.kind is DeclarationKind.PORT))
            and all(not declarator.dimensions for declarator in declaration.declarators)
            for declaration in module.declarations
        )
    )
    processes = tuple(
        _build_process(process, expression_lookup, diagnostics, classified, edge_module_eligible)
        for process in module.processes
    )
    other_statuses: list[tuple[SupportStatus, str | None]] = [
        _classify_construct(item, diagnostics, classified) for item in module.other_constructs
    ]
    if any(item.support_status is SupportStatus.INVALID for item in diagnostics):
        module_status, module_milestone = SupportStatus.INVALID, None
    else:
        statuses = [
            *(item.support_status for item in declarations),
            *(item.support_status for item in processes),
            *(item[0] for item in other_statuses),
        ]
        module_status = max(statuses, key=_STATUS_PRIORITY.get, default=SupportStatus.SUPPORTED)
        module_milestone = next((
            item.target_milestone for item in (*declarations, *processes)
            if item.support_status is SupportStatus.DEFERRED
        ), None)
        if module_milestone is None:
            module_milestone = next((milestone for status, milestone in other_statuses if status is SupportStatus.DEFERRED), None)
        if module_status is not SupportStatus.DEFERRED:
            module_milestone = None
    semantic_module = SemanticModule(
        module.name, module.ports, tuple(declarations), processes,
        module.span, module_status, module_milestone,
    )
    diagnostics.sort(key=lambda item: (item.span.path, item.span.start.offset, item.span.end.offset, item.code, item.message))
    ast = SemanticAST(module.name, module.ports, scope.symbols, tuple(classified_flat), module.span)
    return AnalysisResult(ast, tuple(diagnostics), semantic_module, tuple(classified))


def analyze_text(text: str, path: str = "<memory>", *, mixed: bool = False) -> AnalysisResult:
    parsed = parse_text(text, path)
    if parsed.module is None:
        return _parse_failure_result(parsed.diagnostics)
    return _analyze_module(parsed.module, mixed=mixed)


def _parse_failure_result(diagnostics: tuple[Diagnostic, ...]) -> AnalysisResult:
    if not diagnostics:
        raise ValueError("a failed parse requires a source-located diagnostic")
    failed_source = ClassifiedConstruct(
        "source", diagnostics[0].span, SupportStatus.INVALID,
    )
    return AnalysisResult(None, diagnostics, None, (failed_source,))


def analyze_source(path: Path) -> AnalysisResult:
    parsed = parse_source(Path(path))
    if parsed.module is None:
        return _parse_failure_result(parsed.diagnostics)
    return _analyze_module(parsed.module)
