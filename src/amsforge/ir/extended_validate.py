# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent origin, domain, and ownership validation for project schemas 1.10 and 1.11."""
from dataclasses import fields, is_dataclass, replace
import re
from amsforge.bridges.model import BridgeSpec
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.ir.extended import IROrigin, IRDelayedUpdate
from amsforge.ir.model import IRAnalogAssignment, IRExpr, IREventProcess, IRDeclaration, IRBlockingAssignment, IRNonblockingAssignment
from amsforge.frontend.syntax import PortDirection
from amsforge.ir.validate import IRValidationError, _span, validate_ir


def walk_nodes(value):
    if isinstance(value, tuple):
        for item in value:
            yield from walk_nodes(item)
    elif is_dataclass(value) and hasattr(value, 'span'):
        yield value
        for field in fields(value):
            if field.name not in ('span', 'origins', 'bridges', 'trigger', 'triggers'):
                yield from walk_nodes(getattr(value, field.name))


def strip_metadata(value):
    if isinstance(value, tuple):
        return tuple(strip_metadata(v) for v in value)
    if is_dataclass(value) and hasattr(value, 'span'):
        updates = {f.name: strip_metadata(getattr(value, f.name)) for f in fields(value)
                   if f.name not in ('span', 'origins', 'bridges')}
        if hasattr(value, 'origin_id'):
            updates['origin_id'] = None
        if hasattr(value, 'origins'):
            updates['origins'] = ()
        if isinstance(value, IREventProcess):
            if not isinstance(value.triggers,tuple):
                raise IRValidationError('extended triggers must be immutable',value.span)
            if value.trigger is not None:
                raise IRValidationError('schema 1.10 uses trigger lists', value.span)
        return replace(value, **updates)
    return value


def domain_views(module):
    from amsforge.ir.partition import _domain_views
    plain = strip_metadata(module)
    analog, event = _domain_views(plain)
    analog_local_names = {
        node.target.symbol
        for node in walk_nodes(module.analog_processes)
        if isinstance(node, IRAnalogAssignment)
        and node.target.kind == 'reference'
        and node.target.symbol is not None
    }
    if analog_local_names:
        present = {d.name for d in analog.declarations}
        analog = replace(
            analog,
            declarations=analog.declarations + tuple(
                strip_metadata(d)
                for d in module.declarations
                if d.name in analog_local_names and d.name not in present
            ),
        )
    analog_names = {d.name for d in analog.declarations}
    analog = replace(analog, ports=tuple(p for p in module.ports if p in analog_names))
    event = replace(event, declarations=tuple(
        replace(d, kind='variable', port_direction=None) if d.kind=='port' else d
        for d in event.declarations if d.name not in analog_local_names))
    if any(isinstance(n, IRAnalogAssignment) or isinstance(n, IRExpr) and n.kind == 'idtmod'
           for n in walk_nodes(analog)):
        analog = replace(analog, schema_version='1.11')
    elif any(isinstance(n, IRExpr) and n.kind == 'ddt' for n in walk_nodes(analog)):
        analog = replace(analog, schema_version='1.9')
    return analog, replace(event,schema_version=module.schema_version)


def validate_extended_ir(module, *, allow_unbound=False):
    _span(module.span)
    if not isinstance(module.origins, tuple) or not module.origins:
        raise IRValidationError('schema 1.10 requires immutable origins', module.span)
    known = {}
    for origin in module.origins:
        if not isinstance(origin, IROrigin) or not isinstance(origin.id, str) or not origin.id or origin.id in known:
            raise IRValidationError('invalid or duplicate origin', module.span)
        if (not isinstance(origin.instance_path, tuple) or not origin.instance_path
                or any(not isinstance(s, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]*', s) for s in origin.instance_path)
                or not isinstance(origin.module_name, str) or not origin.module_name
                or origin.original_symbol is not None and not isinstance(origin.original_symbol, str)):
            raise IRValidationError('invalid origin identity', module.span)
        _span(origin.declaration_span)
        if origin.override_span is not None:
            _span(origin.override_span)
        known[origin.id] = origin
    ids = set()
    for node in walk_nodes(module):
        _span(node.span)
        if hasattr(node, 'id'):
            if not isinstance(node.id, str) or not node.id or node.id in ids:
                raise IRValidationError('duplicate or invalid extended node ID', node.span)
            ids.add(node.id)
        if hasattr(node, 'origin_id'):
            if not isinstance(node.origin_id,str):
                raise IRValidationError('node origin ID must be a string',node.span)
            origin = known.get(node.origin_id)
            if origin is None or origin.declaration_span.path != node.span.path:
                raise IRValidationError('missing or invalid node origin', node.span)
    if ids & known.keys():
        raise IRValidationError('origin ID collides with node ID', module.span)
    if not isinstance(module.bridges, tuple):
        raise IRValidationError('bridge records must be immutable', module.span)
    if not isinstance(module.declarations, tuple) or any(not isinstance(d,IRDeclaration) for d in module.declarations):
        raise IRValidationError('invalid project declarations',module.span)
    declarations = {d.name:d for d in module.declarations}
    if len(declarations)!=len(module.declarations) or any(d.domain not in (Domain.ANALOG,Domain.NONE) for d in module.declarations):
        raise IRValidationError('invalid project declaration names/domains',module.span)
    if not isinstance(module.ports,tuple) or len(set(module.ports))!=len(module.ports):
        raise IRValidationError('invalid project ports',module.span)
    for port in module.ports:
        declaration=declarations.get(port)
        if declaration is None or declaration.kind!='port' or not isinstance(declaration.port_direction,PortDirection):
            raise IRValidationError('invalid project port direction/declaration',module.span)
    for node in walk_nodes(module.event_processes):
        if isinstance(node,(IRBlockingAssignment,IRNonblockingAssignment)):
            target=declarations.get(node.target.symbol)
            if target is not None and target.port_direction is PortDirection.INPUT:
                raise IRValidationError('event input port cannot have a process writer',node.span)
    for b in module.bridges:
        if isinstance(b,BridgeSpec) and (b.id in ids or b.id in known):
            raise IRValidationError('bridge ID collides with IR/origin ID',module.span)
    analog_locals = {
        node.target.symbol for node in walk_nodes(module.analog_processes)
        if isinstance(node, IRAnalogAssignment) and node.target.kind == 'reference'
    }
    for node in walk_nodes(module):
        if isinstance(node, IRAnalogAssignment) or isinstance(node, IRExpr) and node.kind == 'idtmod':
            if module.schema_version != '1.11':
                raise IRValidationError('analog state requires schema 1.11', node.span)
    for node in walk_nodes(module.event_processes):
        if isinstance(node, IRExpr) and node.kind == 'reference' and node.symbol in analog_locals:
            raise IRValidationError('event expressions cannot access analog local state', node.span)
    analog, event = domain_views(module)
    if module.analog_processes:
        validate_ir(analog)
    if module.event_processes:
        from amsforge.ir.validate import _validate_plain_ir
        _validate_plain_ir(event,extended=True)
    if not module.analog_processes and not module.event_processes:
        raise IRValidationError('project IR requires executable processes', module.span)
    if module.bridges:
        if not module.analog_processes or not module.event_processes:
            raise IRValidationError('bridges require both domains', module.span)
        validate_bridges(module, event)
    elif module.analog_processes and module.event_processes and not allow_unbound:
        raise IRValidationError('mixed project requires explicit bridges', module.span)
    # Domain projection may not erase forbidden cross-domain dependencies.
    declarations = {d.name: d for d in module.declarations}
    analog_local_names = {
        node.target.symbol
        for node in walk_nodes(module.analog_processes)
        if isinstance(node, IRAnalogAssignment)
        and node.target.kind == 'reference'
        and node.target.symbol is not None
    }
    for node in walk_nodes(module.analog_processes):
        if isinstance(node, IRExpr) and node.kind == 'reference':
            declaration = declarations.get(node.symbol)
            if (declaration is not None and declaration.kind == 'variable'
                    and node.symbol not in analog_local_names):
                raise IRValidationError('analog expressions cannot read event variables', node.span)


def validate_bridges(module, event):
    from amsforge.runtime.cosim_contracts import A2DBinding, D2ABinding, validate_bindings
    from amsforge.runtime.event_values import EventExecutionError
    import math
    ids, channels, a2d, d2a, sampled = set(), set(), [], [], []
    for b in module.bridges:
        if not isinstance(b, BridgeSpec):
            raise IRValidationError('invalid bridge record', module.span)
        if any(not isinstance(v, str) or not v for v in (b.id,b.symbol,b.channel,b.config_path,b.pointer)) or b.id in ids:
            raise IRValidationError('invalid or duplicate bridge ID/string', module.span)
        ids.add(b.id)
        if b.channel in channels:
            raise IRValidationError('duplicate bridge channel', module.span)
        channels.add(b.channel)
        if b.direction == 'a2d':
            if (b.quantity != 'voltage' or b.edge_direction not in ('rising','falling','both')
                    or type(b.threshold) not in (int,float) or type(b.hysteresis) not in (int,float)
                    or not math.isfinite(b.threshold) or not math.isfinite(b.hysteresis)
                    or b.hysteresis < 0 or b.value_map):
                raise IRValidationError('invalid A2D bridge semantics', module.span)
            a2d.append(A2DBinding(b.id,b.symbol,b.channel,module.span))
        elif b.direction == 'd2a':
            if (b.quantity not in ('voltage','current') or b.threshold is not None or b.hysteresis != 0
                    or b.edge_direction != 'both' or not isinstance(b.value_map,tuple)
                    or any(not isinstance(pair,tuple) for pair in b.value_map)):
                raise IRValidationError('invalid D2A bridge semantics', module.span)
            d2a.append(D2ABinding(b.id,b.symbol,b.channel,b.value_map,module.span))
        elif b.direction=='sampled_real':
            from amsforge.runtime.sampled_voltage import SampledRealBinding
            if b.quantity!='voltage' or b.threshold is not None or b.hysteresis!=0 or b.edge_direction!='both' or b.value_map:
                raise IRValidationError('invalid sampled-real semantics',module.span)
            sampled.append(SampledRealBinding(b.id,b.symbol,b.channel,module.span))
        else:
            raise IRValidationError('unsupported bridge direction' ,module.span)
    try:
        validate_bindings(event,tuple(a2d),tuple(d2a),tuple(sampled))
    except (EventExecutionError, OverflowError) as error:
        raise IRValidationError(str(error),getattr(error,'span',None) or module.span) from error
