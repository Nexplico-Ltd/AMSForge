# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable intermediate records for ngspice backend lowering."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from amsforge.frontend.semantic import ValueType
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.syntax import PortDirection
from amsforge.ir import IRModule


def _immutable_names(names: Mapping[str, str]) -> Mapping[str, str]:
    return MappingProxyType(dict(names))


@dataclass(frozen=True, slots=True)
class BackendExpr:
    kind: str
    span: SourceSpan
    operands: tuple[BackendExpr, ...] = ()
    value: int | float | bool | None = None
    name: str | None = None
    operator: str | None = None
    ir_id: str | None = None
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class BackendStatement:
    kind: str
    span: SourceSpan
    target: BackendExpr | None = None
    value: BackendExpr | None = None
    condition: BackendExpr | None = None
    then_statements: tuple[BackendStatement, ...] = ()
    else_statements: tuple[BackendStatement, ...] = ()
    ir_id: str | None = None
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class BackendDeclaration:
    kind: str
    name: str
    value_type: ValueType
    span: SourceSpan
    port_direction: PortDirection | None = None
    initializer: BackendExpr | None = None


@dataclass(frozen=True, slots=True)
class BackendIntegral:
    helper_name: str
    ir_expr_id: str
    origin_id: str | None
    span: SourceSpan
    constant_frequency_ir_expr_id: str | None = None


@dataclass(frozen=True, slots=True)
class BackendModule:
    name: str
    ports: tuple[str, ...]
    declarations: tuple[BackendDeclaration, ...]
    processes: tuple[tuple[BackendStatement, ...], ...]
    names: Mapping[str, str]
    integrals: tuple[BackendIntegral, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "names", _immutable_names(self.names))


@dataclass(frozen=True, slots=True)
class BackendContext:
    module: IRModule
    names: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "names", _immutable_names(self.names))
