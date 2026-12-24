# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable, backend-neutral semantic nodes for source-level analysis."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from amsforge.frontend.diagnostics import SupportStatus
from amsforge.frontend.source import SourceSpan

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from amsforge.frontend.symbols import Symbol
    from amsforge.frontend.syntax import PortDirection


class ValueType(str, Enum):
    REAL = "real"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    UNKNOWN = "unknown"


class Domain(str, Enum):
    ANALOG = "analog"
    EVENT = "event"
    MIXED = "mixed"
    NONE = "none"
    UNKNOWN = "unknown"


def _validate_support(status: SupportStatus, target_milestone: str | None) -> None:
    if not isinstance(status, SupportStatus):
        raise TypeError("semantic node support status must be a SupportStatus")
    if status is SupportStatus.DEFERRED and not target_milestone:
        raise ValueError("deferred semantic nodes require a target milestone")
    if status is not SupportStatus.DEFERRED and target_milestone is not None:
        raise ValueError("only deferred semantic nodes may have a target milestone")


@dataclass(frozen=True, slots=True)
class SemanticExpr:
    kind: str
    value_type: ValueType
    domain: Domain
    operands: tuple[SemanticExpr, ...]
    span: SourceSpan
    support_status: SupportStatus
    target_milestone: str | None = None
    resolved_symbol: Symbol | None = None
    literal_value: int | float | None = None
    operator: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.span, SourceSpan):
            raise TypeError("semantic expressions require a SourceSpan")
        if not isinstance(self.operands, tuple):
            raise TypeError("semantic expression operands must be a tuple")
        _validate_support(self.support_status, self.target_milestone)


@dataclass(frozen=True, slots=True)
class SemanticAST:
    """Resolved, typed source expressions and declarations before process analysis."""

    name: str
    ports: tuple[str, ...]
    symbols: tuple[Symbol, ...]
    expressions: tuple[SemanticExpr, ...]
    span: SourceSpan

    def __post_init__(self) -> None:
        if not isinstance(self.span, SourceSpan):
            raise TypeError("semantic AST requires a SourceSpan")
        if not all(isinstance(value, tuple) for value in (self.ports, self.symbols, self.expressions)):
            raise TypeError("semantic AST collections must be tuples")


@dataclass(frozen=True, slots=True)
class SemanticCaseItem:
    labels: tuple[SemanticExpr, ...] | None
    statements: tuple[SemanticStatement, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class SemanticTrigger:
    edge: str
    symbol: str
    span: SourceSpan

    def __post_init__(self) -> None:
        if self.edge not in {"posedge", "negedge"}:
            raise ValueError("semantic triggers require posedge or negedge")
        if not self.symbol:
            raise ValueError("semantic triggers require a symbol name")
        if not isinstance(self.span, SourceSpan):
            raise TypeError("semantic triggers require a SourceSpan")


@dataclass(frozen=True, slots=True)
class SemanticStatement:
    kind: str
    expressions: tuple[SemanticExpr, ...]
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    span: SourceSpan
    support_status: SupportStatus
    target_milestone: str | None = None
    declaration_kind: str | None = None
    then_statements: tuple[SemanticStatement, ...] = ()
    else_statements: tuple[SemanticStatement, ...] = ()
    case_items: tuple[SemanticCaseItem, ...] = ()
    port_direction: PortDirection | None = None
    control_span: SourceSpan | None = None
    delay_ticks: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.span, SourceSpan):
            raise TypeError("semantic statements require a SourceSpan")
        if not all(isinstance(value, tuple) for value in (
            self.expressions, self.reads, self.writes,
            self.then_statements, self.else_statements,
        )):
            raise TypeError("semantic statement collections must be tuples")
        _validate_support(self.support_status, self.target_milestone)


@dataclass(frozen=True, slots=True)
class SemanticProcess:
    kind: str
    domain: Domain
    statements: tuple[SemanticStatement, ...]
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    span: SourceSpan
    support_status: SupportStatus
    target_milestone: str | None = None
    trigger: SemanticTrigger | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.span, SourceSpan):
            raise TypeError("semantic processes require a SourceSpan")
        if self.trigger is not None and not isinstance(self.trigger, SemanticTrigger):
            raise TypeError("semantic process triggers must be SemanticTrigger values")
        if not all(isinstance(value, tuple) for value in (self.statements, self.reads, self.writes)):
            raise TypeError("semantic process collections must be tuples")
        _validate_support(self.support_status, self.target_milestone)


@dataclass(frozen=True, slots=True)
class SemanticModule:
    name: str
    ports: tuple[str, ...]
    declarations: tuple[SemanticStatement, ...]
    processes: tuple[SemanticProcess, ...]
    span: SourceSpan
    support_status: SupportStatus
    target_milestone: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.span, SourceSpan):
            raise TypeError("semantic modules require a SourceSpan")
        if not all(isinstance(value, tuple) for value in (self.ports, self.declarations, self.processes)):
            raise TypeError("semantic module collections must be tuples")
        _validate_support(self.support_status, self.target_milestone)
