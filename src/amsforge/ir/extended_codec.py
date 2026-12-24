# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Exact version 1.10 payloads without changing legacy canonical codecs."""
from dataclasses import asdict, fields
from enum import Enum
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.syntax import PortDirection
from amsforge.ir.extended import IROrigin, IRComputedDelay, IRDelayedUpdate
from amsforge.ir.cross import IRCrossEvent, IRCrossState
from amsforge.ir.model import (
    IRAnalogAssignment, IRBlockingAssignment, IRContribution, IRDeclaration, IRDelay, IREventCase,
    IREventCaseItem, IREventIf, IREventProcess, IREventTrigger, IRExpr, IRIf,
    IRModule, IRNonblockingAssignment, IRProcess,
)
from amsforge.ir.validate import IRValidationError

_KINDS = {
    IRAnalogAssignment: 'analog_assignment',
    IRBlockingAssignment: 'blocking_assignment', IRNonblockingAssignment: 'nonblocking_assignment',
    IRContribution: 'contribution', IRIf: 'if', IREventIf: 'if', IRDelay: 'delay',
    IREventCase: 'case', IRComputedDelay: 'computed_delay', IRDelayedUpdate: 'delayed_update',
}


def extended_to_data(module):
    from amsforge.ir.codec import _span_to_data

    def encode(value):
        if isinstance(value, tuple):
            return [encode(v) for v in value]
        if isinstance(value, SourceSpan):
            return _span_to_data(value)
        if isinstance(value, Enum):
            return value.value
        if type(value) in (str,int,float,bool) or value is None:
            return value
        if isinstance(value, IREventProcess) and value.trigger is not None:
            raise IRValidationError('schema 1.10 requires trigger lists',value.span)
        if isinstance(value, (IRModule, IRExpr, IRDeclaration, IRProcess, IREventProcess,
                              IREventTrigger, IREventCaseItem, IROrigin, IRCrossEvent, IRCrossState, *_KINDS)):
            data = {f.name: encode(getattr(value,f.name)) for f in fields(value)
                    if (not isinstance(value,IREventProcess) or f.name != 'trigger')
                    and (not isinstance(value,IRModule) or module.schema_version == '1.12' or f.name not in ('cross_events','cross_states','cross_electrical'))}
            if type(value) in _KINDS:
                data['kind'] = _KINDS[type(value)]
            return data
        from amsforge.bridges.model import BridgeSpec
        if isinstance(value,BridgeSpec):
            return {k: encode(v) for k,v in asdict(value).items()}
        raise IRValidationError('unsupported extended codec value')
    return encode(module)


def extended_from_data(raw):
    from amsforge.ir.codec import (_array,_bridge_from_data,_enum,_fields,
                                  _optional_string,_span_from_data,_string)

    def record(value, cls, extra=()):
        expected = {f.name for f in fields(cls)} | set(extra)
        if cls is IREventProcess:
            expected.remove('trigger')
        if cls is IRModule and raw.get('schema_version') != '1.12':
            expected -= {'cross_events', 'cross_states', 'cross_electrical'}
        return dict(_fields(value,expected,cls.__name__))

    def expression(value):
        data=record(value,IRExpr)
        data['value_type']=_enum(ValueType,data['value_type'],'value type')
        data['span']=_span_from_data(data['span'])
        data['operands']=tuple(expression(v) for v in _array(data['operands'],'operands'))
        for name in ('id','kind'):
            data[name]=_string(data[name],name)
        for name in ('origin_id','symbol','operator'):
            data[name]=_optional_string(data[name],name)
        if data['literal_value'] is not None and type(data['literal_value']) not in (int,float):
            raise IRValidationError('invalid numeric literal',data['span'])
        return IRExpr(**data)

    def node(value, domain):
        if not isinstance(value,dict):
            raise IRValidationError('invalid extended statement')
        choices={'if':IRIf,'contribution':IRContribution,'analog_assignment':IRAnalogAssignment} if domain=='analog' else {
            'if':IREventIf,'case':IREventCase,'delay':IRDelay,
            'blocking_assignment':IRBlockingAssignment,'nonblocking_assignment':IRNonblockingAssignment,
            'computed_delay':IRComputedDelay,'delayed_update':IRDelayedUpdate,
        }
        cls=choices.get(value.get('kind'))
        if cls is None:
            raise IRValidationError('unsupported extended statement kind')
        data=record(value,cls,('kind',))
        data.pop('kind')
        return construct(data,cls,domain)

    def construct(data,cls,domain):
        for name in ('id','origin_id'):
            if name in data:
                data[name]=_string(data[name],name)
        if 'span' in data:
            data['span']=_span_from_data(data['span'])
        for name in ('target','value','condition','selector','ticks_expr'):
            if name in data:
                data[name]=expression(data[name])
        for name in ('statements','then_statements','else_statements'):
            if name in data:
                data[name]=tuple(node(v,domain) for v in _array(data[name],name))
        if 'labels' in data and data['labels'] is not None:
            data['labels']=tuple(expression(v) for v in _array(data['labels'],'labels'))
        if 'items' in data:
            data['items']=tuple(construct(record(v,IREventCaseItem),IREventCaseItem,domain)
                                for v in _array(data['items'],'case items'))
        return cls(**data)

    def declaration(value):
        data=record(value,IRDeclaration)
        for name in ('id','name','kind','origin_id'):
            data[name]=_string(data[name],name)
        data['span']=_span_from_data(data['span'])
        data['value_type']=_enum(ValueType,data['value_type'],'value type')
        data['domain']=_enum(Domain,data['domain'],'domain')
        data['port_direction']=None if data['port_direction'] is None else _enum(PortDirection,data['port_direction'],'port direction')
        data['initializer']=None if data['initializer'] is None else expression(data['initializer'])
        return IRDeclaration(**data)

    def origin(value):
        data=record(value,IROrigin)
        for name in ('id','module_name'):
            data[name]=_string(data[name],name)
        data['instance_path']=tuple(_string(v,'instance path') for v in _array(data['instance_path'],'instance path'))
        data['original_symbol']=_optional_string(data['original_symbol'],'original symbol')
        for name in ('declaration_span','override_span'):
            data[name]=None if data[name] is None else _span_from_data(data[name])
        return IROrigin(**data)

    def process(value,domain):
        cls=IRProcess if domain=='analog' else IREventProcess
        data=record(value,cls)
        if cls is IREventProcess:
            data['kind']=_string(data['kind'],'process kind')
            terms=[]
            for raw_term in _array(data['triggers'],'triggers'):
                term=record(raw_term,IREventTrigger)
                terms.append(IREventTrigger(_string(term['edge'],'edge'),_string(term['symbol'],'symbol'),_span_from_data(term['span'])))
            data['triggers']=tuple(terms)
        return construct(data,cls,domain)

    data=record(raw,IRModule)
    for name in ('schema_version','name'):
        data[name]=_string(data[name],name)
    data['span']=_span_from_data(data['span'])
    data['ports']=tuple(_string(v,'port') for v in _array(data['ports'],'ports'))
    data['declarations']=tuple(declaration(v) for v in _array(data['declarations'],'declarations'))
    data['analog_processes']=tuple(process(v,'analog') for v in _array(data['analog_processes'],'analog processes'))
    data['event_processes']=tuple(process(v,'event') for v in _array(data['event_processes'],'event processes'))
    data['origins']=tuple(origin(v) for v in _array(data['origins'],'origins'))
    data['bridges']=tuple(_bridge_from_data(v) for v in _array(data['bridges'],'bridges'))
    if data['schema_version'] == '1.12':
        data['cross_electrical']=tuple(declaration(v) for v in _array(data['cross_electrical'],'cross electrical declarations'))
        monitors = []
        for value in _array(data['cross_events'], 'cross events'):
            item = record(value, IRCrossEvent)
            item['source_aliases']=tuple(_string(v,'source alias') for v in _array(item['source_aliases'],'source aliases'))
            item['node'] = expression(item['node'])
            item['threshold'] = expression(item['threshold'])
            item['span'] = _span_from_data(item['span'])
            monitors.append(IRCrossEvent(**item))
        states = []
        for value in _array(data['cross_states'], 'cross states'):
            item = record(value, IRCrossState)
            item['span'] = _span_from_data(item['span'])
            states.append(IRCrossState(**item))
        data['cross_events'] = tuple(monitors)
        data['cross_states'] = tuple(states)
    return IRModule(**data)
