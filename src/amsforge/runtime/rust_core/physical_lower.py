# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Validated source-mapped instruction preparation for physical execution."""
import json
from .lower import _lower_eligible, LoweredProgram
from .physical_wire import encode_time
from .wire import encode_wire
from amsforge.runtime.event_values import EventExecutionError

def lower_physical(module, config, external_symbols):
    if module.schema_version not in {'1.7','1.10','1.11','1.12'}:
        raise EventExecutionError('co-simulation requires event IR schema 1.7',module.span)
    lowered=_lower_eligible(module,physical=True)
    data=json.loads(lowered.payload)
    spans=list(lowered.spans)
    def span(node):
        if node.span not in spans:spans.append(node.span)
        return spans.index(node.span)
    declarations={d.name:(i,d) for i,d in enumerate(module.declarations)}
    if type(external_symbols) is not tuple or len(set(external_symbols))!=len(external_symbols):
        raise EventExecutionError('external_symbols must be a unique tuple',module.span)
    for symbol in external_symbols:
        if symbol not in declarations:
            raise EventExecutionError(f'unregistered external input {symbol}',module.span)
        index,d=declarations[symbol]
        if d.kind!='variable' or d.value_type.value not in {'integer','real'} or (d.value_type.value=='real' and module.schema_version=='1.7'):
            raise EventExecutionError(f'external input {symbol} must be a mutable integer',d.span)
        if d.initializer is not None:
            raise EventExecutionError('external input cannot have an initializer',d.span)
        if any(row['target']==index for block in data['blocks'] for row in block):
            raise EventExecutionError(f'external input {symbol} has a source-process writer',d.span)
    data['physical']={'period':encode_time(config.tick_period_seconds),'horizon':encode_time(config.until_seconds),
        'tolerance':encode_time(config.event_time_tolerance_seconds),'limit':format(config.max_events_per_time,'x'),
        'external_symbols':list(external_symbols),
        'monitors':[dict(id=c.id,body_id=c.body_id,direction=c.direction,span=span(c),node=c.node.symbol,
            threshold=json.loads(encode_wire(c.threshold.literal_value)),origin=c.origin_id,aliases=list(c.source_aliases)) for c in module.cross_events],
        'owned':[dict(symbol=s.symbol,body_id=s.owner_body_id,initial=json.loads(encode_wire(s.initial_value)),span=span(s),origin=s.origin_id) for s in module.cross_states],
        'electrical':[dict(id=d.id,name=d.name,kind=d.kind,value_type=d.value_type.value,domain=d.domain.value,span=span(d),origin=d.origin_id) for d in module.cross_electrical]}
    data['spans']=len(spans)
    return LoweredProgram(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode(),tuple(spans))
