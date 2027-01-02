# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validated immutable views for existing domain consumers."""
from collections import OrderedDict
import threading
from dataclasses import dataclass, replace, fields, is_dataclass
from amsforge.frontend.semantic import Domain
from amsforge.ir.model import IRModule, IRExpr
from amsforge.runtime.cosim_contracts import A2DBinding, D2ABinding
from amsforge.runtime.sampled_voltage import SampledRealBinding


@dataclass(frozen=True, slots=True)
class MixedPartitions:
    analog: IRModule
    event: IRModule
    a2d: tuple[A2DBinding, ...]
    d2a: tuple[D2ABinding, ...]
    sampled_real: tuple[SampledRealBinding, ...] = ()
    cross_events: tuple = ()


def _domain_views(module: IRModule) -> tuple[IRModule, IRModule]:
    def has_derivative(value):
        if isinstance(value, tuple):
            return any(has_derivative(item) for item in value)
        return is_dataclass(value) and (isinstance(value, IRExpr) and value.kind == 'ddt'
                                        or any(has_derivative(getattr(value, field.name)) for field in fields(value)))
    analog = replace(module, schema_version='1.9' if has_derivative(module.analog_processes) else '1.1',
        declarations=tuple(d for d in module.declarations if d.domain is Domain.ANALOG or d.kind == 'parameter'),
        event_processes=(), bridges=())
    parameter_names = {d.name for d in module.declarations if d.kind == 'parameter'}
    def references(value):
        if isinstance(value, tuple):
            for item in value:
                yield from references(item)
        elif is_dataclass(value):
            if isinstance(value, IRExpr) and value.kind == 'reference':
                yield value.symbol
            for field in fields(value):
                if field.name not in ('span',):
                    yield from references(getattr(value, field.name))
    needed = (set(references(module.event_processes)) | set(references(tuple(
        d.initializer for d in module.declarations if d.domain is Domain.NONE and d.kind != "parameter")))) & parameter_names
    pending = list(needed)
    params = {d.name: d for d in module.declarations if d.kind == 'parameter'}
    while pending:
        name = pending.pop()
        dependencies = set(references(params[name].initializer)) & parameter_names
        for dependency in dependencies - needed:
            needed.add(dependency)
            pending.append(dependency)
    event = replace(module, schema_version='1.7', ports=(), analog_processes=(), bridges=(),
        declarations=tuple(d for d in module.declarations if d.domain is Domain.NONE and (d.kind != 'parameter' or d.name in needed)))
    return analog, event


_PARTITION_CACHE: OrderedDict[int, tuple[IRModule, MixedPartitions]] = OrderedDict()
_PARTITION_CACHE_SIZE = 8
_PARTITION_LOCK = threading.Lock()


def clear_partition_cache() -> None:
    """Release every cached module, for callers that must not retain a parsed design."""
    with _PARTITION_LOCK:
        _PARTITION_CACHE.clear()


def partition_mixed_ir(module: IRModule) -> MixedPartitions:
    """Partition a mixed module, reusing the result for the same module object.

    IR modules and partitions are immutable, so the result is a pure function of the object.
    The cache holds a strong reference to each module (slotted dataclasses cannot be
    weak-referenced, and an id could otherwise be reused), is bounded, and never stores
    failures: an invalid module is validated and rejected on every call.
    """
    key = id(module)
    with _PARTITION_LOCK:
        entry = _PARTITION_CACHE.get(key)
        if entry is not None and entry[0] is module:
            _PARTITION_CACHE.move_to_end(key)
            return entry[1]
    result = _partition_mixed_ir(module)
    with _PARTITION_LOCK:
        _PARTITION_CACHE[key] = (module, result)
        _PARTITION_CACHE.move_to_end(key)
        while len(_PARTITION_CACHE) > _PARTITION_CACHE_SIZE:
            _PARTITION_CACHE.popitem(last=False)
    return result


def _partition_mixed_ir(module: IRModule) -> MixedPartitions:
    from amsforge.ir.validate import validate_ir, IRValidationError
    if module.schema_version == '1.12':
        from amsforge.ir.cross import cross_domain_views
        validate_ir(module)
        analog, event = cross_domain_views(module)
        a2d = tuple(A2DBinding(b.id,b.symbol,b.channel,module.span) for b in module.bridges if b.direction=='a2d')
        d2a = tuple(D2ABinding(b.id,b.symbol,b.channel,b.value_map,module.span) for b in module.bridges if b.direction=='d2a')
        sampled = tuple(SampledRealBinding(b.id,b.symbol,b.channel,module.span) for b in module.bridges if b.direction=='sampled_real')
        return MixedPartitions(analog, event, a2d, d2a, sampled, module.cross_events)
    if module.schema_version in {'1.10','1.11'}:
        from amsforge.ir.extended_validate import domain_views
        validate_ir(module)
        analog, event_plain = domain_views(module)
        event_names = {d.name for d in event_plain.declarations}
        # Preserve original provenance and extended statement payloads in the event view.
        event = replace(module, schema_version=event_plain.schema_version, ports=(), analog_processes=(), bridges=(),
                        declarations=tuple(replace(d,kind='variable',port_direction=None) if d.kind=='port' else d
                                           for d in module.declarations if d.name in event_names))
        validate_ir(event)
        a2d = tuple(A2DBinding(b.id,b.symbol,b.channel,module.span) for b in module.bridges if b.direction=='a2d')
        d2a = tuple(D2ABinding(b.id,b.symbol,b.channel,b.value_map,module.span) for b in module.bridges if b.direction=='d2a')
        sampled=tuple(SampledRealBinding(b.id,b.symbol,b.channel,module.span) for b in module.bridges if b.direction=="sampled_real")
        return MixedPartitions(analog,event,a2d,d2a,sampled)
    if module.schema_version != '1.8':
        raise IRValidationError('mixed partition requires schema 1.8', module.span)
    validate_ir(module)
    analog, event = _domain_views(module)
    a2d = tuple(A2DBinding(b.id, b.symbol, b.channel, module.span) for b in module.bridges if b.direction == 'a2d')
    d2a = tuple(D2ABinding(b.id, b.symbol, b.channel, b.value_map, module.span) for b in module.bridges if b.direction == 'd2a')
    return MixedPartitions(analog, event, a2d, d2a)
