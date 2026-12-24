# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic module scopes and source-level symbols."""

from __future__ import annotations

from dataclasses import dataclass, replace

from amsforge.frontend.diagnostics import (
    Diagnostic,
    DiagnosticCategory,
    Severity,
    SupportStatus,
)
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.syntax import PortDirection


@dataclass(frozen=True, slots=True)
class Symbol:
    name: str
    kind: str
    value_type: ValueType
    domain: Domain
    span: SourceSpan
    port_direction: PortDirection | None = None


class Scope:
    """A single lexical scope with explicit declaration ordering."""

    def __init__(self) -> None:
        self._symbols: dict[str, Symbol] = {}
        self._ordered: list[str] = []
        self._facets: dict[str, set[str]] = {}

    @property
    def symbols(self) -> tuple[Symbol, ...]:
        return tuple(self._symbols[name] for name in self._ordered)

    def define(self, symbol: Symbol) -> Diagnostic | None:
        previous = self._symbols.get(symbol.name)
        if previous is not None:
            return Diagnostic(
                "AF2001", Severity.ERROR, DiagnosticCategory.SEMANTIC,
                f"duplicate declaration of '{symbol.name}'", symbol.span,
                symbol.name, SupportStatus.INVALID,
            )
        self._symbols[symbol.name] = symbol
        self._ordered.append(symbol.name)
        self._facets[symbol.name] = {symbol.kind}
        return None

    def merge_facet(self, symbol: Symbol) -> bool:
        """Merge a compatible port/electrical facet into an existing signal."""
        previous = self._symbols.get(symbol.name)
        if previous is None:
            return False
        if symbol.kind in self._facets[symbol.name]:
            return False
        compatible = (
            {previous.kind, symbol.kind} == {"port", "electrical"}
            or {previous.kind, symbol.kind} == {"port_header", "port"}
            or {previous.kind, symbol.kind} == {"port_header", "electrical"}
        )
        if not compatible:
            return False
        self._symbols[symbol.name] = replace(
            previous,
            kind="port",
            value_type=(symbol.value_type if previous.value_type is ValueType.UNKNOWN else previous.value_type),
            domain=(symbol.domain if previous.domain is Domain.NONE else previous.domain),
            span=symbol.span,
            port_direction=symbol.port_direction or previous.port_direction,
        )
        self._facets[symbol.name].add(symbol.kind)
        return True

    def resolve(self, name: str) -> Symbol | None:
        return self._symbols.get(name)
