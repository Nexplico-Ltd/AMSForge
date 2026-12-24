# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Lark adapter that returns only AMSForge syntax and diagnostic values."""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass, replace
import hashlib
from importlib.resources import files
import io
import json
import re
import threading
from pathlib import Path
from typing import Any

import lark
from lark import Lark, Token, Transformer, Tree, UnexpectedInput, v_args
from lark.exceptions import VisitError
from amsforge.frontend.numeric import NumericLiteralError, parse_numeric_literal

from amsforge.frontend.diagnostics import (
    Diagnostic,
    DiagnosticCategory,
    Severity,
    SupportStatus,
)
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.prepare import prepare_source
from amsforge.frontend.syntax import (
    AssignmentKind,
    DeclarationKind,
    ProcessKind,
    PortDirection,
    SyntaxAssignment,
    SyntaxBinary,
    SyntaxCall,
    SyntaxCase,
    SyntaxCaseItem,
    SyntaxConcatenation,
    SyntaxConditional,
    SyntaxConstruct,
    SyntaxContribution,
    SyntaxDeclaration,
    SyntaxDeclarator,
    SyntaxDelay,
    SyntaxEvent,
    SyntaxExpression,
    SyntaxIf,
    SyntaxLiteral,
    SyntaxModule,
    SyntaxInstance,
    SyntaxNamedBinding,
    SyntaxProcess,
    SyntaxReference,
    SyntaxStatement,
    SyntaxUnary,
)


@dataclass(frozen=True, slots=True)
class ParseResult:
    module: SyntaxModule | None
    diagnostics: tuple[Diagnostic, ...]


def _call_constructs(value: Any) -> tuple[SyntaxConstruct, ...]:
    """Retain nested calls as source-located generic constructs for later analysis."""
    if isinstance(value, SyntaxCall):
        nested = _call_constructs(value.arguments)
        return (SyntaxConstruct(f"call:{value.function}", value.span, nested),)
    if isinstance(value, (tuple, list)):
        return tuple(item for child in value for item in _call_constructs(child))
    if is_dataclass(value) and not isinstance(value, type):
        return tuple(
            item
            for field in fields(value)
            if field.name != "span"
            for item in _call_constructs(getattr(value, field.name))
        )
    return ()


def _span(path: str, start: Any, end: Any) -> SourceSpan:
    return SourceSpan(
        path,
        SourcePosition(int(start.start_pos), int(start.line), int(start.column)),
        SourcePosition(int(end.end_pos), int(end.end_line), int(end.end_column)),
    )


def _token_span(path: str, token: Token) -> SourceSpan:
    return SourceSpan(
        path,
        SourcePosition(int(token.start_pos), int(token.line), int(token.column)),
        SourcePosition(int(token.end_pos), int(token.end_line), int(token.end_column)),
    )


class _AstBuilder(Transformer):
    """Build source-located AST nodes while the concrete tree is private."""

    def __init__(self, path: str, source: str):
        super().__init__(visit_tokens=True)
        self.path = path
        self.source = source

    def _span(self, meta: Any) -> SourceSpan:
        return _span(self.path, meta, meta)

    def _rule_span(self, meta: Any) -> SourceSpan:
        return SourceSpan(
            self.path,
            SourcePosition(int(meta.start_pos), int(meta.line), int(meta.column)),
            SourcePosition(int(meta.end_pos), int(meta.end_line), int(meta.end_column)),
        )

    def IDENTIFIER(self, token: Token) -> str:
        return token

    def NUMBER(self, token: Token) -> SyntaxLiteral:
        text = str(token)
        value = parse_numeric_literal(text, _token_span(self.path, token))
        return SyntaxLiteral(value, _token_span(self.path, token))

    def STRING(self, token: Token) -> SyntaxLiteral:
        return SyntaxLiteral(str(token)[1:-1], _token_span(self.path, token))

    def identifier_list(self, children: list[Any]) -> tuple[str, ...]:
        return tuple(children)

    def module_ports(self, children: list[Any]) -> tuple[str, ...]:
        return children[0] if children else ()

    @v_args(meta=True)
    def direction(self, meta: Any, children: list[Any]) -> PortDirection:
        return PortDirection(self.source[meta.start_pos:meta.end_pos])

    @v_args(meta=True)
    def data_type(self, meta: Any, children: list[Any]) -> str:
        return self.source[meta.start_pos:meta.end_pos]

    @v_args(meta=True)
    def variable_type(self, meta: Any, children: list[Any]) -> str:
        return self.source[meta.start_pos:meta.end_pos]

    @v_args(meta=True)
    def net_type(self, meta: Any, children: list[Any]) -> str:
        return self.source[meta.start_pos:meta.end_pos]

    @v_args(meta=True)
    def declarator(self, meta: Any, children: list[Any]) -> SyntaxDeclarator:
        name = str(children[0])
        dimensions: list[SyntaxExpression] = []
        initializer = None
        for item in children[1:]:
            if isinstance(item, (SyntaxBinary, SyntaxLiteral, SyntaxReference, SyntaxCall,
                                 SyntaxUnary, SyntaxConditional)):
                if initializer is None and isinstance(item, SyntaxBinary) and item.operator == ":":
                    dimensions.append(item)
                elif initializer is None:
                    initializer = item
                else:
                    initializer = item
            elif item is not None:
                initializer = item
        # The grammar wraps dimensions; retain each dimension's bound expressions.
        dims = tuple(x for x in dimensions)
        return SyntaxDeclarator(name, dims, initializer, self._rule_span(meta))

    def dimension(self, children: list[Any]) -> SyntaxBinary:
        left, right = children
        return SyntaxBinary(":", left, right, self._span_from(children))

    def declarator_list(self, children: list[Any]) -> tuple[SyntaxDeclarator, ...]:
        return tuple(children)

    def _declaration(self, meta: Any, children: list[Any], kind: DeclarationKind) -> SyntaxDeclaration:
        data_type = ""
        port_direction = None
        declarators: tuple[SyntaxDeclarator, ...] = ()
        prefix_dimensions: list[SyntaxExpression] = []
        for item in children:
            if isinstance(item, tuple):
                declarators = item
            elif isinstance(item, SyntaxBinary) and item.operator == ":":
                prefix_dimensions.append(item)
            elif isinstance(item, PortDirection):
                port_direction = item
            elif isinstance(item, (str, Token)):
                data_type = str(item)
        if prefix_dimensions:
            declarators = tuple(replace(d, dimensions=tuple(prefix_dimensions) + d.dimensions) for d in declarators)
        return SyntaxDeclaration(kind, data_type, declarators, self._rule_span(meta), port_direction)

    @v_args(meta=True)
    def port_declaration(self, meta: Any, children: list[Any]) -> SyntaxDeclaration:
        return self._declaration(meta, children, DeclarationKind.PORT)

    @v_args(meta=True)
    def parameter_declaration(self, meta: Any, children: list[Any]) -> SyntaxDeclaration:
        return self._declaration(meta, children, DeclarationKind.PARAMETER)

    @v_args(meta=True)
    def variable_declaration(self, meta: Any, children: list[Any]) -> SyntaxDeclaration:
        return self._declaration(meta, children, DeclarationKind.VARIABLE)

    @v_args(meta=True)
    def net_declaration(self, meta: Any, children: list[Any]) -> SyntaxDeclaration:
        return self._declaration(meta, children, DeclarationKind.NET)

    @v_args(meta=True)
    def analog_process(self, meta: Any, children: list[Any]) -> SyntaxProcess:
        return SyntaxProcess(ProcessKind.ANALOG, self._statements(children), (), self._rule_span(meta))

    @v_args(meta=True)
    def initial_process(self, meta: Any, children: list[Any]) -> SyntaxProcess:
        return SyntaxProcess(ProcessKind.INITIAL, self._statements(children), (), self._rule_span(meta))

    @v_args(meta=True)
    def always_process(self, meta: Any, children: list[Any]) -> SyntaxProcess:
        sensitivity = ()
        statements = children
        body = children[0] if len(children) == 1 and isinstance(children[0], tuple) else None
        if body and len(body) == 1 and isinstance(body[0], tuple) and body[0][:1] == ("event_statement",):
            _, sensitivity, nested_statements, _ = body[0]
            statements = nested_statements
        elif body and len(body) == 1 and isinstance(body[0], SyntaxConstruct) and body[0].kind == "event_statement":
            sensitivity, statements = body[0].events, body[0].statements
        elif children and isinstance(children[0], tuple) and children[0] and isinstance(children[0][0], SyntaxEvent):
            sensitivity, statements = children[0], children[1:]
        return SyntaxProcess(ProcessKind.ALWAYS, self._statements(statements), sensitivity, self._rule_span(meta))

    def _statements(self, children: list[Any]) -> tuple[SyntaxStatement, ...]:
        if (
            len(children) == 1
            and isinstance(children[0], tuple)
            and children[0][:1] != ("event_statement",)
        ):
            return children[0]
        result = []
        for item in children:
            if isinstance(item, tuple) and item[:1] == ("event_statement",):
                result.append(SyntaxConstruct("event_statement", item[3], _call_constructs(item[1:3]), item[1], self._statements(list(item[2]))))
            elif isinstance(item, SyntaxStatement.__args__):
                result.append(item)
        return tuple(result)

    def _span_from(self, children: list[Any]) -> SourceSpan:
        spans = []
        for item in children:
            if hasattr(item, "span"):
                spans.append(item.span)
            elif isinstance(item, Token) and item.line is not None:
                spans.append(_token_span(self.path, item))
            elif isinstance(item, tuple):
                nested = self._span_from(item)
                if nested.start.offset or nested.end.offset:
                    spans.append(nested)
        if spans:
            return SourceSpan(self.path, spans[0].start, spans[-1].end)
        return SourceSpan(self.path, SourcePosition(0, 1, 1), SourcePosition(0, 1, 1))

    def _clean_statement(self, value: Any) -> Any | None:
        if isinstance(value, tuple) and value[:1] == ("event_statement",):
            return SyntaxConstruct("event_statement", value[3], _call_constructs(value[1:3]), value[1], self._statements(list(value[2])))
        if isinstance(value, Tree) and value.data == "statement" and not value.children:
            return None
        if isinstance(value, (tuple, list)):
            return tuple(
                cleaned for item in value
                if (cleaned := self._clean_statement(item)) is not None
            )
        return value

    def _statement_tuple(self, value: Any) -> tuple[Any, ...]:
        cleaned = self._clean_statement(value)
        if cleaned is None:
            return ()
        if isinstance(cleaned, tuple):
            return cleaned
        return (cleaned,)

    def block(self, children: list[Any]) -> tuple[Any, ...]:
        return self._statement_tuple(children)

    def statement_or_block(self, children: list[Any]) -> tuple[Any, ...]:
        return self._statement_tuple(children)

    @v_args(meta=True)
    def contribution(self, meta: Any, children: list[Any]) -> SyntaxContribution:
        return SyntaxContribution(children[0], children[-1], self._rule_span(meta))

    @v_args(meta=True)
    def assignment_operator(self, meta: Any, children: list[Any]) -> str:
        return self.source[meta.start_pos:meta.end_pos]

    @v_args(meta=True)
    def assignment(self, meta: Any, children: list[Any]) -> SyntaxAssignment:
        target_name = str(children[0])
        operator_index = next(i for i, child in enumerate(children) if child in ("=", "<="))
        target_span = self._span_from(children[:operator_index])
        indices = tuple(children[1:operator_index])
        if indices:
            close_offset: int | None = None
            suffix_start = indices[-1].span.end.offset
            suffix = self.source[suffix_start:int(meta.end_pos)]
            for match in re.finditer(r"/\*[\s\S]*?\*/|//[^\n]*|\]", suffix):
                if match.group() == "]":
                    close_offset = suffix_start + match.end()
                    break
            if close_offset is not None:
                prefix = self.source[:close_offset]
                line = prefix.count("\n") + 1
                column = len(prefix.rsplit("\n", 1)[-1]) + 1
                target_span = SourceSpan(
                    self.path, target_span.start,
                    SourcePosition(close_offset, line, column),
                )
        target = SyntaxReference(target_name, target_span)
        assignment_kind = AssignmentKind.NONBLOCKING if children[operator_index] == "<=" else AssignmentKind.BLOCKING
        return SyntaxAssignment(
            target, children[-1], assignment_kind,
            children[operator_index+1][1] if isinstance(children[operator_index+1],tuple) else None,
            self._rule_span(meta), indices,
        )

    def assignment_delay(self, children: list[Any]):
        return ("assignment_delay", children[0])

    def if_statement(self, children: list[Any]) -> SyntaxIf:
        condition = children[0]
        then_body = children[1] if len(children) > 1 else ()
        else_body = (children[2] or ()) if len(children) > 2 else ()
        return SyntaxIf(
            condition, self._statement_tuple(then_body), self._statement_tuple(else_body),
            self._span_from(children),
        )

    @v_args(meta=True)
    def delay_statement(self, meta: Any, children: list[Any]) -> SyntaxDelay:
        duration = children[0]
        body = children[-1]
        if isinstance(body, tuple) and len(body) == 1 and isinstance(body[0], tuple):
            body = body[0]
        statements = body if isinstance(body, tuple) else (body,)
        span = self._rule_span(meta)
        control_span = SourceSpan(self.path, span.start, duration.span.end)
        spelling = self.source[control_span.start.offset:control_span.end.offset]
        literal_ticks = (
            duration.value
            if isinstance(duration, SyntaxLiteral)
            and type(duration.value) is int
            and duration.value >= 0
            and re.fullmatch(r"#\s*[0-9]+", spelling)
            else None
        )
        return SyntaxDelay(duration, statements, span, control_span, literal_ticks)

    @v_args(meta=True)
    def call(self, meta: Any, children: list[Any]) -> SyntaxCall:
        name = str(children[0])
        args = children[1] if len(children) > 1 and isinstance(children[1], tuple) else ()
        return SyntaxCall(name, args, self._rule_span(meta))

    def expression_list(self, children: list[Any]) -> tuple[Any, ...]:
        return tuple(children)

    @v_args(meta=True)
    def concatenation(self, meta: Any, children: list[Any]) -> SyntaxConcatenation:
        elements = children[0] if children else ()
        return SyntaxConcatenation(tuple(elements), self._rule_span(meta))

    def atom(self, children: list[Any]) -> Any:
        child = children[0]
        if isinstance(child, Token) and child.type == "IDENTIFIER":
            return SyntaxReference(str(child), _token_span(self.path, child))
        return child

    @v_args(meta=True)
    def function_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("function", self._rule_span(meta), _call_constructs(children))

    @v_args(meta=True)
    def task_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("task", self._rule_span(meta), _call_constructs(children))

    @v_args(meta=True)
    def complex_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("complex", self._rule_span(meta), _call_constructs(children))

    @v_args(meta=True)
    def class_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("class", self._rule_span(meta))

    @v_args(meta=True)
    def interface_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("interface", self._rule_span(meta))

    @v_args(meta=True)
    def discipline_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("discipline", self._rule_span(meta), _call_constructs(children))

    @v_args(meta=True)
    def nature_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("nature", self._rule_span(meta), _call_constructs(children))

    @v_args(meta=True)
    def connectmodule_declaration(self, meta: Any, children: list[Any]) -> SyntaxConstruct:
        return SyntaxConstruct("connectmodule", self._rule_span(meta), _call_constructs(children))

    @v_args(meta=True)
    def case_item(self, meta: Any, children: list[Any]) -> SyntaxCaseItem:
        body = children[-1] if children else ()
        statements = self._statement_tuple(body)
        leading = self.source[meta.start_pos:meta.end_pos].lstrip()
        if re.match(r"default(?![A-Za-z0-9_$])", leading):
            return SyntaxCaseItem(None, statements, self._rule_span(meta))
        labels = next((item for item in children if isinstance(item, tuple)), ())
        return SyntaxCaseItem(tuple(labels), statements, self._rule_span(meta))

    @v_args(meta=True)
    def case_statement(self, meta: Any, children: list[Any]) -> SyntaxCase:
        items = tuple(item for item in children[1:] if isinstance(item, SyntaxCaseItem))
        return SyntaxCase(children[0], items, self._rule_span(meta))

    @v_args(meta=True)
    def event_statement(self, meta: Any, children: list[Any]) -> tuple[Any, ...]:
        events = next((item for item in children if isinstance(item, tuple) and item and isinstance(item[0], SyntaxEvent)), ())
        body = next((item for item in children if isinstance(item, tuple) and item is not events), ())
        return ("event_statement", events, body, self._rule_span(meta))

    @v_args(meta=True)
    def edge(self, meta: Any, children: list[Any]) -> str:
        return self.source[meta.start_pos:meta.end_pos]

    def case_label_list(self, children: list[Any]) -> tuple[Any, ...]:
        return tuple(children)

    @v_args(meta=True)
    def event_expression(self, meta: Any, children: list[Any]) -> SyntaxEvent:
        if len(children) == 1:
            return SyntaxEvent(None, children[0], self._rule_span(meta))
        return SyntaxEvent(str(children[0]), children[1], self._rule_span(meta))

    def event_expression_list(self, children: list[Any]) -> tuple[SyntaxEvent, ...]:
        return tuple(x for x in children if isinstance(x, SyntaxEvent))

    def event_control(self, children: list[Any]) -> tuple[SyntaxEvent, ...]:
        if children and isinstance(children[0], tuple):
            return children[0]
        if children and isinstance(children[0], Token):
            token = children[0]
            expression = SyntaxReference(str(token), _token_span(self.path, token))
            return (SyntaxEvent(None, expression, expression.span),)
        return ()

    def _expr(self, children: list[Any]) -> Any:
        children = [child for child in children if child is not None]
        if len(children) == 1:
            child = children[0]
            if isinstance(child, Token) and child.type == "IDENTIFIER":
                return SyntaxReference(str(child), _token_span(self.path, child))
            return child
        if len(children) == 2 and str(children[0]) in {"+", "-", "!", "~"}:
            operand = self._expr([children[1]])
            return SyntaxUnary(str(children[0]), operand, self._span_from(children))
        result = children[0]
        has_operator_tokens = len(children) % 2 == 1 and all(
            isinstance(children[i], Token) and children[i].type != "IDENTIFIER"
            for i in range(1, len(children), 2)
        )
        index = 1
        while index < len(children):
            if has_operator_tokens:
                operator = str(children[index]) if isinstance(children[index], Token) else ""
                right = children[index + 1]
                index += 2
            else:
                operator = ""
                right = children[index]
                index += 1
            if not operator and hasattr(result, "span") and hasattr(right, "span"):
                between = self.source[result.span.end.offset:right.span.start.offset]
                candidates = (
                    "===", "!==", "**", "<=", ">=", "==", "!=", "||", "&&", "<<", ">>",
                    "+", "-", "*", "/", "%", "<", ">", "&", "|", "^",
                )
                operator = max((op for op in candidates if op in between), key=len, default="?")
            result = SyntaxBinary(operator, result, right, self._span_from([result, right]))
        return result

    def conditional(self, children: list[Any]) -> Any:
        if len(children) >= 3 and children[1] is not None:
            return SyntaxConditional(children[0], children[1], children[2], self._span_from(children))
        return children[0]

    def power(self, children: list[Any]) -> Any: return self._expr(children)
    def unary(self, children: list[Any]) -> Any: return self._expr(children)
    def logical_or(self, children: list[Any]) -> Any: return self._expr(children)
    def logical_and(self, children: list[Any]) -> Any: return self._expr(children)
    def bitwise_or(self, children: list[Any]) -> Any: return self._expr(children)
    def bitwise_xor(self, children: list[Any]) -> Any: return self._expr(children)
    def bitwise_and(self, children: list[Any]) -> Any: return self._expr(children)
    def equality(self, children: list[Any]) -> Any: return self._expr(children)
    def relational(self, children: list[Any]) -> Any: return self._expr(children)
    def shift(self, children: list[Any]) -> Any: return self._expr(children)
    def sum(self, children: list[Any]) -> Any: return self._expr(children)
    def product(self, children: list[Any]) -> Any: return self._expr(children)

    @v_args(meta=True)
    def module(self, meta: Any, children: list[Any]) -> SyntaxModule:
        name = str(children[0])
        ports: tuple[str, ...] = ()
        declarations: list[SyntaxDeclaration] = []
        processes: list[SyntaxProcess] = []
        for child in children[1:]:
            if isinstance(child, tuple) and (not child or isinstance(child[0], (str, Token))):
                ports = tuple(map(str, child))
            elif isinstance(child, SyntaxDeclaration):
                declarations.append(child)
            elif isinstance(child, SyntaxProcess):
                processes.append(child)
        instances = tuple(x for x in children if isinstance(x, SyntaxInstance))
        constructs = tuple(x for x in children if isinstance(x, SyntaxConstruct)) + tuple(
            SyntaxConstruct("module_instance", item.span) for item in instances
        )
        return SyntaxModule(name, ports, tuple(declarations), tuple(processes), self._rule_span(meta), constructs, instances)

    @v_args(meta=True)
    def named_binding(self, meta: Any, children: list[Any]) -> SyntaxNamedBinding:
        return SyntaxNamedBinding(str(children[0]), self._expr([children[1]]), self._rule_span(meta))

    def named_bindings(self, children: list[Any]) -> tuple[SyntaxNamedBinding, ...]:
        return tuple(children)

    def parameter_overrides(self, children: list[Any]) -> tuple:
        return ("overrides", children[0] if children and children[0] is not None else ())

    @v_args(meta=True)
    def module_instance(self, meta: Any, children: list[Any]) -> SyntaxInstance:
        module_name = str(children[0])
        overrides = ()
        index = 1
        if isinstance(children[index], tuple) and children[index][0] == "overrides":
            overrides = children[index][1]
            index += 1
        name = str(children[index])
        connections = children[index + 1] if len(children) > index + 1 and children[index + 1] is not None else ()
        return SyntaxInstance(module_name, name, overrides, connections, self._rule_span(meta))

    def compilation_unit(self, children: list[Any]) -> tuple[SyntaxModule, ...]:
        return tuple(children)

    def start(self, children: list[Any]) -> SyntaxModule:
        return children[0]


def _syntax_diagnostic(path: str, code: str, message: str, line: int, column: int, offset: int, source: str) -> Diagnostic:
    line = max(1, line)
    column = max(1, column)
    offset = max(0, offset)
    pos = SourcePosition(offset, line, column)
    span = SourceSpan(path, pos, pos)
    return Diagnostic(code, Severity.ERROR, DiagnosticCategory.SYNTAX, message, span, "syntax", SupportStatus.INVALID)


_PARSERS: dict[str, Lark] = {}
_PARSERS_LOCK = threading.Lock()


_TABLES_FORMAT = 1


def _load_tables(start: str, grammar: str) -> Lark | None:
    """Load the shipped LALR tables for ``start``, or return None so the caller builds them.

    The tables are used only when the metadata format, the installed Lark version, the grammar
    text and the blob bytes all match what ``scripts/parser_tables.py`` recorded. Anything else
    (missing, stale, damaged or foreign files) is not an error: the parser is built as before.
    """
    try:
        package = files("amsforge.frontend")
        metadata = json.loads(package.joinpath("parser-tables.json").read_text(encoding="utf-8"))
        if (metadata.get("format") != _TABLES_FORMAT or metadata.get("lark_version") != lark.__version__
                or metadata.get("grammar_sha256") != hashlib.sha256(grammar.encode("utf-8")).hexdigest()):
            return None
        entry = metadata["tables"][start]
        blob = package.joinpath(entry["file"]).read_bytes()
        if hashlib.sha256(blob).hexdigest() != entry["sha256"]:
            return None
        return Lark.load(io.BytesIO(blob))
    except Exception:  # any failure means "no usable tables"; building is always correct
        return None


def _parser(start: str) -> Lark:
    """Load or build the LALR parser once per start rule per process; instances hold no parse state."""
    parser = _PARSERS.get(start)
    if parser is None:
        with _PARSERS_LOCK:
            parser = _PARSERS.get(start)
            if parser is None:
                grammar = files("amsforge.frontend").joinpath("grammar.lark").read_text(encoding="utf-8")
                parser = _load_tables(start, grammar)
                if parser is None:
                    parser = Lark(grammar, parser="lalr", propagate_positions=True, start=start)
                _PARSERS[start] = parser
    return parser


def _parse_syntax(text: str, path: str, start: str) -> ParseResult:
    prepared = prepare_source(text, path)
    if prepared.diagnostics:
        return ParseResult(None, prepared.diagnostics)
    text = prepared.text
    parser = _parser(start)
    try:
        tree = parser.parse(text)
        module = _AstBuilder(path, text).transform(tree)
        return ParseResult(module, ())
    except VisitError as error:
        if not isinstance(error.orig_exc, NumericLiteralError):
            raise
        failure = error.orig_exc
        diagnostic = Diagnostic(
            "AF1005", Severity.ERROR, DiagnosticCategory.SYNTAX,
            str(failure), failure.span, "numeric literal", SupportStatus.INVALID,
        )
        return ParseResult(None, (diagnostic,))
    except UnexpectedInput as error:
        line = getattr(error, "line", None) or text.count("\n") + 1
        column = getattr(error, "column", None) or 1
        offset = getattr(error, "pos_in_stream", None)
        if offset is None:
            offset = len(text)
        token = getattr(error, "token", None)
        if token is not None and token.type == "$END":
            code, message = "AF1003", "unterminated construct"
        elif error.__class__.__name__ == "UnexpectedCharacters":
            code, message = "AF1002", "unexpected character"
        else:
            code, message = "AF1001", "invalid syntax"
        return ParseResult(None, (_syntax_diagnostic(path, code, message, line, column, offset, text),))


def parse_text(text: str, path: str) -> ParseResult:
    return _parse_syntax(text, path, "start")


def parse_source(path: Path) -> ParseResult:
    source_path = Path(path)
    try:
        text = source_path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as error:
        pos = SourcePosition(0, 1, 1)
        diagnostic = Diagnostic(
            "AF1001", Severity.ERROR, DiagnosticCategory.SYNTAX,
            f"unable to read source file: {error}",
            SourceSpan(str(source_path), pos, pos), "source file", SupportStatus.INVALID,
        )
        return ParseResult(None, (diagnostic,))
    return parse_text(text, str(source_path))
