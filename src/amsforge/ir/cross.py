# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Source-context cross descriptors and independently validated projections."""
from dataclasses import dataclass, replace
import math
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.ir.model import IRExpr, IRModule, IRBlockingAssignment, IREventIf, IREventCase


@dataclass(frozen=True, slots=True)
class IRCrossEvent:
    id: str
    node: IRExpr
    threshold: IRExpr
    direction: int
    body_id: str
    span: SourceSpan
    origin_id: str | None = None
    source_aliases: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class IRCrossState:
    symbol: str
    owner_body_id: str
    initial_value: int | float
    span: SourceSpan
    origin_id: str | None = None


def _base(module):
    return replace(module, schema_version='1.11', cross_events=(), cross_states=(),cross_electrical=(),
                   event_processes=tuple(replace(p, kind='initial') if p.kind=='cross' else p for p in module.event_processes))


def cross_domain_views(module):
    from amsforge.ir.extended_validate import domain_views
    analog, event = domain_views(_base(module))
    names = {s.symbol for s in module.cross_states}
    analog = replace(analog, declarations=tuple(d for d in analog.declarations if d.name not in names))
    event_names = {d.name for d in event.declarations}
    runtime = replace(module, ports=(), analog_processes=(), bridges=(),
                      cross_electrical=module.cross_electrical or tuple(d for d in module.declarations if d.name in {c.node.symbol for c in module.cross_events}),
                      declarations=tuple(replace(d, kind='variable', port_direction=None) if d.kind=='port' else d
                                         for d in module.declarations if d.name in event_names))
    return analog, runtime


def validate_cross_ir(module: IRModule, *, runtime_projection: bool = False) -> None:
    from amsforge.ir.validate import IRValidationError, _span
    from amsforge.ir.extended_validate import walk_nodes, validate_extended_ir
    def fail(message, span=None):
        raise IRValidationError(message, span or module.span)
    if module.schema_version != '1.12' or not module.origins:
        fail('source cross requires schema 1.12 with origins')
    if not isinstance(module.cross_events, tuple) or not isinstance(module.cross_states, tuple):
        fail('cross metadata must be immutable')
    if not module.cross_events:
        fail('schema 1.12 requires source cross descriptors')
    bodies = {p.id:p for p in module.event_processes if p.kind=='cross'}
    declarations = {d.name:d for d in module.declarations}
    origins = {o.id:o for o in module.origins}
    ids = {n.id for n in walk_nodes(_base(module)) if hasattr(n,'id')} | set(origins)
    seen_bodies = set()
    alias_symbols={}
    known_aliases={'.'.join((*o.instance_path,o.original_symbol)) for o in module.origins if o.original_symbol is not None}
    if type(module.cross_electrical) is not tuple:fail('cross electrical proof must be immutable')
    from amsforge.ir.model import IRDeclaration
    proof={}
    for d in module.cross_electrical:
        if not isinstance(d,IRDeclaration) or d.name in declarations or d.name in proof:
            fail('invalid or duplicate cross electrical proof')
        proof[d.name]=d
    def metadata(node):
        _span(node.span)
        if not isinstance(node.origin_id,str) or node.origin_id not in origins or origins[node.origin_id].declaration_span.path != node.span.path:
            fail('invalid cross source origin', node.span)
        if hasattr(node,'id'):
            if not isinstance(node.id,str) or not node.id or node.id in ids:
                fail('duplicate or invalid cross node ID',node.span)
            ids.add(node.id)
    for d in proof.values():
        metadata(d)
        if d.domain is not Domain.ANALOG or d.value_type is not ValueType.REAL or d.kind not in ('port','electrical') or d.initializer is not None:
            fail('cross proof must describe electrical state',d.span)
    if proof:
        from amsforge.ir.extended_validate import strip_metadata
        from amsforge.ir.validate import _validate_plain_ir
        _validate_plain_ir(strip_metadata(replace(_base(module),schema_version='1.1',
            declarations=tuple(proof.values()),ports=tuple(d.name for d in proof.values() if d.kind=='port'),
            analog_processes=(),event_processes=(),bridges=())))
    for c in module.cross_events:
        if not isinstance(c, IRCrossEvent): fail('invalid cross descriptor')
        metadata(c)
        if type(c.direction) is not int or c.direction not in (-1,0,1): fail('invalid cross direction',c.span)
        if c.body_id not in bodies or c.body_id in seen_bodies: fail('missing or duplicate cross body',c.span)
        seen_bodies.add(c.body_id)
        body = bodies[c.body_id]
        if body.trigger is not None or body.triggers or not body.statements: fail('invalid cross body trigger',body.span)
        if not isinstance(c.node,IRExpr) or c.node.kind!='reference' or c.node.value_type is not ValueType.REAL or c.node.operands or c.node.operator is not None or c.node.literal_value is not None:
            fail('cross node must be an electrical reference',c.span)
        metadata(c.node)
        if not isinstance(c.node.symbol,str) or not c.node.symbol: fail('invalid cross electrical symbol',c.span)
        if type(c.source_aliases) is not tuple or any(type(a) is not str for a in c.source_aliases) or len(set(c.source_aliases))!=len(c.source_aliases):
            fail('invalid cross source aliases',c.span)
        for alias in c.source_aliases:
            if type(alias) is not str or alias not in known_aliases or alias_symbols.get(alias,c.node.symbol)!=c.node.symbol:
                fail('invalid or inconsistent cross electrical alias',c.span)
            alias_symbols[alias]=c.node.symbol
        declaration=declarations.get(c.node.symbol) or proof.get(c.node.symbol)
        if declaration is None or declaration.domain is not Domain.ANALOG or declaration.value_type is not ValueType.REAL or declaration.kind not in ('port','electrical'):
            fail('cross node must resolve to electrical state',c.node.span)
        if not isinstance(c.threshold,IRExpr) or c.threshold.kind!='literal' or c.threshold.operands or c.threshold.operator is not None or c.threshold.symbol is not None or c.threshold.value_type not in (ValueType.INTEGER,ValueType.REAL) or type(c.threshold.literal_value) not in (int,float) or not math.isfinite(c.threshold.literal_value):
            fail('cross threshold must be a specialized finite numeric literal',c.span)
        metadata(c.threshold)
    if set(bodies) != seen_bodies: fail('cross body lacks a monitor')
    if set(proof)-{c.node.symbol for c in module.cross_events}:fail('unused cross electrical proof')
    owners={}
    for s in module.cross_states:
        if not isinstance(s,IRCrossState): fail('invalid cross state')
        metadata(s)
        d=declarations.get(s.symbol)
        if s.symbol in owners or s.owner_body_id not in bodies or d is None or d.kind!='variable' or d.value_type not in (ValueType.INTEGER,ValueType.REAL): fail('invalid or duplicate cross state owner',s.span)
        if type(s.initial_value) is not (int if d.value_type is ValueType.INTEGER else float) or not math.isfinite(s.initial_value): fail('invalid typed cross initial value',s.span)
        if d.value_type is ValueType.INTEGER and not -(1<<31)<=s.initial_value<(1<<31): fail('cross integer initial value out of range',s.span)
        owners[s.symbol]=s.owner_body_id
    for p in module.event_processes:
        for n in walk_nodes(p.statements):
            if p.kind=='cross' and not isinstance(n,(IRExpr,IRBlockingAssignment,IREventIf,IREventCase)) and type(n).__name__!='IREventCaseItem': fail('unsupported cross body statement',n.span)
            if hasattr(n,'target') and isinstance(n.target,IRExpr) and n.target.kind=='reference':
                owner=owners.get(n.target.symbol)
                if p.kind=='cross' and owner!=p.id or p.kind!='cross' and owner is not None: fail('cross state requires one source owner',n.span)
            if p.kind=='cross' and isinstance(n,IRExpr) and n.kind in ('probe_v','probe_i','ddt','idtmod','transition'): fail('cross body cannot probe analog values',n.span)
    for n in walk_nodes(module.analog_processes):
        if isinstance(n,IRExpr) and n.kind=='reference' and n.symbol in owners: fail('analog expressions cannot read cross state',n.span)
    validate_extended_ir(_base(module), allow_unbound=True)

    from amsforge.runtime.event_values import initialize_state, EventExecutionError
    try:
        initialized = initialize_state(_base(module))
    except EventExecutionError as error:
        fail(str(error), error.span)
    for cross_state in module.cross_states:
        declaration=declarations[cross_state.symbol]
        expected = initialized[cross_state.symbol] if declaration.initializer is not None else (0 if declaration.value_type is ValueType.INTEGER else 0.0)
        if cross_state.initial_value != expected:
            fail('cross baseline differs from source initialization', cross_state.span)
