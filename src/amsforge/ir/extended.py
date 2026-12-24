# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable entities reserved for schema 1.10 execution."""
from dataclasses import dataclass
from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import IRExpr


@dataclass(frozen=True, slots=True)
class IROrigin:
    id: str
    instance_path: tuple[str, ...]
    module_name: str
    original_symbol: str | None
    declaration_span: SourceSpan
    override_span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class IRComputedDelay:
    id: str
    ticks_expr: IRExpr
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRDelayedUpdate:
    id: str
    target: IRExpr
    value: IRExpr
    ticks_expr: IRExpr
    span: SourceSpan
    origin_id: str | None = None


@dataclass(frozen=True, slots=True)
class IRTriggerList:
    terms: tuple
