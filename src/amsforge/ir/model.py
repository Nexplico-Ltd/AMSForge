# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable entities of the M1.2 analog AMS-IR."""

from __future__ import annotations

from dataclasses import dataclass
from amsforge.bridges.model import BridgeSpec

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.syntax import PortDirection


@dataclass(frozen=True, slots=True)
class IRExpr:
    id: str
    kind: str
    value_type: ValueType
    span: SourceSpan
    operands: tuple[IRExpr, ...] = ()
    literal_value: int | float | None = None
    symbol: str | None = None
    operator: str | None = None
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRDeclaration:
    id: str
    name: str
    kind: str
    value_type: ValueType
    domain: Domain
    span: SourceSpan
    initializer: IRExpr | None = None
    port_direction: PortDirection | None = None
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRContribution:
    id: str
    target: IRExpr
    value: IRExpr
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRAnalogAssignment:
    id: str
    target: IRExpr
    value: IRExpr
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRIf:
    id: str
    condition: IRExpr
    then_statements: tuple[IRStatement, ...]
    else_statements: tuple[IRStatement, ...]
    span: SourceSpan
    origin_id: str | None = None


IRStatement = IRContribution | IRAnalogAssignment | IRIf


@dataclass(frozen=True, slots=True)
class IRProcess:
    id: str
    statements: tuple[IRStatement, ...]
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRBlockingAssignment:
    id: str
    target: IRExpr
    value: IRExpr
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRNonblockingAssignment:
    id: str
    target: IRExpr
    value: IRExpr
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRDelay:
    id: str
    ticks: int
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IREventIf:
    id: str
    condition: IRExpr
    then_statements: tuple[IREventStatement, ...]
    else_statements: tuple[IREventStatement, ...]
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IREventCaseItem:
    id: str
    labels: tuple[IRExpr, ...] | None
    statements: tuple[IREventStatement, ...]
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IREventCase:
    id: str
    selector: IRExpr
    items: tuple[IREventCaseItem, ...]
    span: SourceSpan
    origin_id: str | None = None


IREventStatement = IRBlockingAssignment | IRNonblockingAssignment | IRDelay | IREventIf | IREventCase


@dataclass(frozen=True, slots=True)
class IREventTrigger:
    edge: str
    symbol: str
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class IREventProcess:
    id: str
    kind: str
    statements: tuple[IREventStatement, ...]
    span: SourceSpan
    trigger: IREventTrigger | None = None
    origin_id: str | None = None
    triggers: tuple[IREventTrigger, ...] = ()


@dataclass(frozen=True, slots=True)
class IRModule:
    schema_version: str
    name: str
    ports: tuple[str, ...]
    declarations: tuple[IRDeclaration, ...]
    analog_processes: tuple[IRProcess, ...]
    span: SourceSpan
    event_processes: tuple[IREventProcess, ...] = ()
    bridges: tuple[BridgeSpec, ...] = ()
    origins: tuple = ()
    cross_events: tuple = ()
    cross_states: tuple = ()
    cross_electrical: tuple = ()
