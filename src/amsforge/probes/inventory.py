# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Elaboration-scoped discovery of supported semantic signal entities."""
from dataclasses import dataclass, field
from threading import Lock
from amsforge.elaboration import ElaboratedDesign
from amsforge.ir.model import IRModule
from amsforge.ir.extended_validate import domain_views
from amsforge.bridges.model import BridgeConfiguration
from amsforge.frontend.semantic import Domain,ValueType
from .canonical import semantic_digest
from .model import PortRef, SignalEntry, SignalInventory


@dataclass(frozen=True, slots=True)
class ProbeContext:
    design: ElaboratedDesign
    module: IRModule
    bridges: BridgeConfiguration | None = None
    _inventory: SignalInventory | None = field(default=None,init=False,repr=False,compare=False)
    _lock: object = field(default_factory=Lock,init=False,repr=False,compare=False)


def _build_inventory(context):
    if context.design.module is None or context.design.diagnostics:
        raise ValueError('inventory requires successful elaboration')
    representatives=dict(context.design.canonical_symbols)
    groups={}
    for alias in context.design.aliases:
        groups.setdefault(alias.symbol,[]).append(alias)
    signals=[]
    symbol_ids={}
    _, event = domain_views(context.module)
    event_names = {d.name for d in event.declarations if d.kind != 'parameter'}
    for declaration in context.module.declarations:
        if declaration.kind=='parameter': continue
        if declaration.domain is Domain.ANALOG and declaration.kind in ('electrical','port'):
            kind='electrical_node'
        elif declaration.name in event_names and declaration.value_type in (ValueType.INTEGER,ValueType.REAL):
            kind='event_variable'
        else: continue
        aliases=groups.get(declaration.name,[])
        if not aliases or declaration.name not in representatives:
            raise ValueError('missing canonical representative or alias mapping')
        if any(a.declaration_span is None for a in aliases):
            raise ValueError('missing original alias source location')
        paths=sorted({(*a.instance_path,a.original_symbol) for a in aliases})
        key=(kind,*representatives[declaration.name])
        sid='sig_'+semantic_digest('signal-identity',key)
        symbol_ids[declaration.name]=sid
        ports=tuple(sorted((PortRef((*a.instance_path,a.original_symbol),a.port_direction.value,a.declaration_span)
                            for a in aliases if a.port_direction is not None),key=lambda p:p.path))
        locations=tuple(a.declaration_span for a in sorted(aliases,key=lambda a:(a.instance_path,a.original_symbol)))
        signals.append(SignalEntry(sid,paths[0],tuple(paths[1:]),kind,key,ports,locations,
                                   (('value_type',declaration.value_type.value),)))
    if context.bridges is not None:
        for bridge in context.module.bridges:
            sid=symbol_ids.get(bridge.symbol)
            if sid is None: raise ValueError('bridge has no canonical event endpoint')
            key=('bridge_signal',context.module.name,bridge.id,bridge.direction,sid,bridge.channel)
            entry_id='sig_'+semantic_digest('signal-identity',key)
            source=next(s.source_locations for s in signals if s.id==sid)
            signals.append(SignalEntry(entry_id,(context.module.name,bridge.id),(),'bridge_signal',key,(),source,
                                       (('direction',bridge.direction),('channel',bridge.channel),('endpoint_id',sid))))
    paths={}; ids={}
    for entry in signals:
        if entry.id in ids and ids[entry.id]!=entry.entity_key: raise ValueError('signal identity hash collision')
        ids[entry.id]=entry.entity_key
        for path in (entry.canonical_path,*entry.aliases):
            if path in paths: raise ValueError('public signal path collision')
            paths[path]=entry.id
    return SignalInventory(tuple(sorted(signals,key=lambda s:s.canonical_path)))


def get_signal_inventory(context: ProbeContext) -> SignalInventory:
    with context._lock:
        if context._inventory is None:
            object.__setattr__(context,'_inventory',_build_inventory(context))
        return context._inventory
