# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Parser-independent, source-located syntax nodes for Verilog-AMS."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from amsforge.frontend.source import SourceSpan


class ProcessKind(str, Enum):
    ANALOG = "analog"
    INITIAL = "initial"
    ALWAYS = "always"


class DeclarationKind(str, Enum):
    PORT = "port"
    PARAMETER = "parameter"
    VARIABLE = "variable"
    NET = "net"
    OTHER = "other"


class PortDirection(str, Enum):
    INPUT = "input"
    OUTPUT = "output"
    INOUT = "inout"


class AssignmentKind(str, Enum):
    BLOCKING = "blocking"
    NONBLOCKING = "nonblocking"


@dataclass(frozen=True, slots=True)
class SyntaxModule:
    name: str
    ports: tuple[str, ...]
    declarations: tuple[SyntaxDeclaration, ...]
    processes: tuple[SyntaxProcess, ...]
    span: SourceSpan
    other_constructs: tuple[SyntaxConstruct, ...] = ()
    instances: tuple[SyntaxInstance, ...] = ()


@dataclass(frozen=True, slots=True)
class SyntaxConstruct:
    """Recognized source construct retained for later support classification."""

    kind: str
    span: SourceSpan
    children: tuple[SyntaxConstruct, ...] = ()
    events: tuple[SyntaxEvent, ...] = ()
    statements: tuple[SyntaxStatement, ...] = ()


@dataclass(frozen=True, slots=True)
class SyntaxDeclaration:
    kind: DeclarationKind
    data_type: str
    declarators: tuple[SyntaxDeclarator, ...]
    span: SourceSpan
    port_direction: PortDirection | None = None


@dataclass(frozen=True, slots=True)
class SyntaxDeclarator:
    name: str
    dimensions: tuple[SyntaxExpression, ...]
    initializer: SyntaxExpression | None
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxProcess:
    kind: ProcessKind
    statements: tuple[SyntaxStatement, ...]
    sensitivity: tuple[SyntaxEvent, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxContribution:
    target: SyntaxExpression
    value: SyntaxExpression
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxAssignment:
    target: SyntaxExpression
    value: SyntaxExpression
    kind: AssignmentKind
    delay: SyntaxExpression | None
    span: SourceSpan
    indices: tuple[SyntaxExpression, ...] = ()


@dataclass(frozen=True, slots=True)
class SyntaxIf:
    condition: SyntaxExpression
    then_statements: tuple[SyntaxStatement, ...]
    else_statements: tuple[SyntaxStatement, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxCaseItem:
    labels: tuple[SyntaxExpression, ...] | None
    statements: tuple[SyntaxStatement, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxCase:
    expression: SyntaxExpression
    items: tuple[SyntaxCaseItem, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxDelay:
    duration: SyntaxExpression
    statements: tuple[SyntaxStatement, ...]
    span: SourceSpan
    control_span: SourceSpan
    literal_ticks: int | None


@dataclass(frozen=True, slots=True)
class SyntaxCall:
    function: str
    arguments: tuple[SyntaxExpression, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxReference:
    name: str
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxIndexedReference:
    reference: SyntaxReference
    indices: tuple[SyntaxExpression, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxLiteral:
    value: int | float | str
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxUnary:
    operator: str
    operand: SyntaxExpression
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxBinary:
    operator: str
    left: SyntaxExpression
    right: SyntaxExpression
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxConditional:
    condition: SyntaxExpression
    if_true: SyntaxExpression
    if_false: SyntaxExpression
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxConcatenation:
    elements: tuple[SyntaxExpression, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxEvent:
    edge: str | None
    expression: SyntaxExpression
    span: SourceSpan


SyntaxExpression = (
    SyntaxCall
    | SyntaxReference
    | SyntaxIndexedReference
    | SyntaxLiteral
    | SyntaxUnary
    | SyntaxBinary
    | SyntaxConditional
    | SyntaxConcatenation
)
SyntaxStatement = (
    SyntaxContribution | SyntaxAssignment | SyntaxIf | SyntaxCase | SyntaxDelay | SyntaxConstruct
)


@dataclass(frozen=True, slots=True)
class SyntaxNamedBinding:
    name: str | None  # None marks a positional connection.
    value: SyntaxExpression
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SyntaxInstance:
    module_name: str
    name: str
    overrides: tuple[SyntaxNamedBinding, ...]
    connections: tuple[SyntaxNamedBinding, ...]
    span: SourceSpan
