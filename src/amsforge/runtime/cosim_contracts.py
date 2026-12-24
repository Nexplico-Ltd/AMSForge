# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Backend-neutral bridge bindings and analog adapter contracts."""

from dataclasses import dataclass
from fractions import Fraction
import math
from typing import Protocol

from amsforge.frontend.semantic import ValueType
from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import (
    IRBlockingAssignment, IRModule, IRNonblockingAssignment, IREventCase,
    IREventIf,
)
from amsforge.runtime.event_values import EventExecutionError
from amsforge.ir.extended import IRDelayedUpdate


@dataclass(frozen=True, slots=True)
class A2DBinding:
    id: str
    target: str
    channel: str
    span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class D2ABinding:
    id: str
    source: str
    channel: str
    value_map: tuple[tuple[int | float, int | float], ...]
    span: SourceSpan | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "value_map", tuple(tuple(pair) for pair in self.value_map))


@dataclass(frozen=True, slots=True)
class A2DNotification:
    bridge_id: str
    value: int


@dataclass(frozen=True, slots=True)
class AnalogArrival:
    time: Fraction
    notifications: tuple[A2DNotification, ...]
    cross_notifications: tuple = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "notifications", tuple(self.notifications))
        object.__setattr__(self, "cross_notifications", tuple(self.cross_notifications))


@dataclass(frozen=True, slots=True)
class D2AUpdate:
    bridge_id: str
    channel: str
    value: int | float


class AnalogAdapter(Protocol):
    def initialize(
        self, a2d: tuple[A2DBinding, ...], d2a: tuple[D2ABinding, ...]
    ) -> AnalogArrival: ...

    def advance(self, limit: Fraction) -> AnalogArrival: ...

    def apply_updates(self, time: Fraction, updates: tuple[D2AUpdate, ...]) -> None: ...

    def reevaluate(self, time: Fraction) -> AnalogArrival: ...


class CosimError(ValueError):
    """Co-simulation contract failure with boundary and source context."""

    def __init__(
        self, message: str, *, time: Fraction | None = None,
        iteration: int | None = None, bridge_ids: tuple[str, ...] = (),
        span: SourceSpan | None = None,
    ) -> None:
        super().__init__(message)
        self.time = time
        self.iteration = iteration
        self.bridge_ids = tuple(bridge_ids)
        self.span = span


@dataclass(frozen=True, slots=True)
class CosimRun:
    final_time: Fraction
    state: tuple[tuple[str, int | float | None], ...]
    synchronization_ndjson: bytes
    events_ndjson: bytes
    assignments_ndjson: bytes


def snapshot_bindings(a2d, d2a) -> tuple[tuple[A2DBinding, ...], tuple[D2ABinding, ...]]:
    """Copy binding sequences and nested value tables into immutable tuples."""
    return tuple(a2d), tuple(
        D2ABinding(item.id, item.source, item.channel, item.value_map, item.span)
        for item in d2a
    )


def _walk(statements):
    for statement in statements:
        yield statement
        if isinstance(statement, IREventIf):
            yield from _walk(statement.then_statements)
            yield from _walk(statement.else_statements)
        elif isinstance(statement, IREventCase):
            for item in statement.items:
                yield from _walk(item.statements)


def _finite_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def validate_bindings(
    module: IRModule,
    a2d: tuple[A2DBinding, ...],
    d2a: tuple[D2ABinding, ...],
    sampled_real: tuple = (),
) -> None:
    if not isinstance(a2d, tuple) or not isinstance(d2a, tuple):
        raise EventExecutionError("bridge bindings must be immutable tuples", module.span)
    if module.schema_version not in {"1.7","1.10","1.11","1.12"}:
        raise EventExecutionError("co-simulation requires event IR schema 1.7", module.span)
    if not isinstance(sampled_real,tuple) or sampled_real and module.schema_version not in {'1.10','1.11','1.12'}:
        raise EventExecutionError("sampled-real bindings require schema 1.10 immutable tuples",module.span)
    declarations = {declaration.name: declaration for declaration in module.declarations}
    ids: set[str] = set()
    targets: set[str] = set()
    channels: set[str] = set()
    for binding in a2d:
        if not isinstance(binding, A2DBinding) or not binding.id or not binding.target or not binding.channel:
            raise EventExecutionError("invalid A2D binding", getattr(binding, "span", None) or module.span)
        if binding.id in ids:
            raise EventExecutionError(f"duplicate bridge id {binding.id}", binding.span or module.span)
        ids.add(binding.id)
        if binding.target in targets:
            raise EventExecutionError(f"duplicate A2D target {binding.target}", binding.span or module.span)
        targets.add(binding.target)
        declaration = declarations.get(binding.target)
        if declaration is None or declaration.kind != "variable" or declaration.value_type is not ValueType.INTEGER:
            raise EventExecutionError(f"A2D target {binding.target} must be a mutable integer", binding.span or module.span)
        if declaration.initializer is not None:
            raise EventExecutionError("A2D target cannot have an initializer",declaration.span)
        if binding.span is not None and not isinstance(binding.span, SourceSpan):
            raise EventExecutionError("A2D source span is invalid", module.span)
        for process in module.event_processes:
            writer = next((statement for statement in _walk(process.statements)
                           if isinstance(statement, (IRBlockingAssignment, IRNonblockingAssignment, IRDelayedUpdate))
                           and statement.target.symbol == binding.target), None)
            if writer is not None:
                raise EventExecutionError(
                    f"A2D target {binding.target} has a source-process writer", writer.span,
                )
    for binding in d2a:
        if not isinstance(binding, D2ABinding) or not binding.id or not binding.source or not binding.channel:
            raise EventExecutionError("invalid D2A binding", getattr(binding, "span", None) or module.span)
        if binding.id in ids:
            raise EventExecutionError(f"duplicate bridge id {binding.id}", binding.span or module.span)
        ids.add(binding.id)
        if binding.channel in channels:
            raise EventExecutionError(f"duplicate D2A channel {binding.channel}", binding.span or module.span)
        channels.add(binding.channel)
        declaration = declarations.get(binding.source)
        if declaration is None or declaration.kind != "variable" or declaration.value_type not in (ValueType.INTEGER, ValueType.REAL):
            raise EventExecutionError(f"D2A source {binding.source} must be a mutable numeric variable", binding.span or module.span)
        if binding.span is not None and not isinstance(binding.span, SourceSpan):
            raise EventExecutionError("D2A source span is invalid", declaration.span)
        seen: set[int | float] = set()
        for pair in binding.value_map:
            if len(pair) != 2 or not all(_finite_number(value) for value in pair):
                raise EventExecutionError("D2A mapping must contain finite numeric pairs", binding.span or declaration.span)
            key, mapped = pair
            if key in seen:
                raise EventExecutionError("duplicate mapping key in D2A value map", binding.span or declaration.span)
            seen.add(key)

    from .sampled_voltage import SampledRealBinding
    observation_channels={b.channel for b in a2d} | channels
    for binding in sampled_real:
        if not isinstance(binding,SampledRealBinding) or any(not isinstance(v,str) or not v for v in (binding.id,binding.target,binding.channel)):
            raise EventExecutionError("invalid sampled-real binding",module.span)
        if binding.id in ids or binding.target in targets or binding.channel in observation_channels:
            raise EventExecutionError("duplicate sampled-real bridge ID, target, or channel",binding.span or module.span)
        ids.add(binding.id); targets.add(binding.target); observation_channels.add(binding.channel)
        declaration=declarations.get(binding.target)
        if declaration is None or declaration.kind!='variable' or declaration.value_type is not ValueType.REAL:
            raise EventExecutionError("sampled-real target must be a mutable real",binding.span or module.span)
        if binding.span is not None and not isinstance(binding.span,SourceSpan):
            raise EventExecutionError("invalid sampled-real source span",module.span)
        if declaration.initializer is not None:
            raise EventExecutionError("sampled-real target cannot have an initializer",declaration.span)
        for process in module.event_processes:
            writer=next((s for s in _walk(process.statements) if isinstance(s,(IRBlockingAssignment,IRNonblockingAssignment,IRDelayedUpdate)) and s.target.symbol==binding.target),None)
            if writer is not None:
                raise EventExecutionError("sampled-real target has a source-process writer",writer.span)
