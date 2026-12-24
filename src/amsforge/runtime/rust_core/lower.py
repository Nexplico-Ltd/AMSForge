# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Deterministic source-mapped lowering of the optional core's supported subset."""
from dataclasses import dataclass
import json
from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import (IRModule, IRBlockingAssignment, IRNonblockingAssignment,
                              IRDelay, IREventIf, IREventCase)
from amsforge.ir.extended import IRComputedDelay, IRDelayedUpdate
from amsforge.ir.validate import validate_ir
from amsforge.runtime.event_values import EventExecutionError
from .wire import encode_wire


@dataclass(frozen=True)
class LoweredProgram:
    payload: bytes
    spans: tuple[SourceSpan, ...]


def lower_eligible(module: IRModule) -> LoweredProgram:
    return _lower_eligible(module)


def _lower_eligible(module: IRModule, *, physical=False) -> LoweredProgram:
    validate_ir(module)
    def unsupported(node, detail):
        raise EventExecutionError('Rust event engine does not support '+detail, node.span)
    if module.cross_events and not physical:
        unsupported(module.cross_events[0], 'source cross events')
    if module.cross_states and not physical:
        unsupported(module.cross_states[0], 'source cross events')
    if module.analog_processes or module.bridges or module.cross_electrical and not physical:
        unsupported(module, 'analog or bridge execution')
    spans = [module.span]
    span_ids = {module.span: 0}
    def span(node):
        if node.span not in span_ids:
            span_ids[node.span] = len(spans)
            spans.append(node.span)
        return span_ids[node.span]
    symbols = {d.name: i for i, d in enumerate(module.declarations)}
    expressions, blocks = [], []
    def expression(node):
        allowed = (node.kind in {'literal','reference'} or
                   node.kind == 'unary' and node.operator in {'+','-','!'} or
                   node.kind == 'binary' and node.operator in {'+','-','*','==','!=','<','<=','>','>=','&&','||'} or
                   module.schema_version in {'1.10','1.11','1.12'} and (node.kind == 'ceil' or node.kind == 'binary' and node.operator == '/') or
                   module.schema_version in {'1.11','1.12'} and node.kind == 'binary' and node.operator in {'&','|','^','<<','>>'})
        if not allowed: unsupported(node, 'expression '+str(node.operator or node.kind))
        operands = [expression(v) for v in node.operands]
        index = len(expressions)
        expressions.append(dict(id=node.id, kind=node.kind, value_type=node.value_type.value,
                                span=span(node), operands=operands,
                                literal=json.loads(encode_wire(node.literal_value)) if node.kind=='literal' else None,
                                symbol=symbols[node.symbol] if node.kind=='reference' else None,
                                operator=node.operator, origin=node.origin_id))
        return index
    def block(statements):
        index = len(blocks)
        blocks.append([])
        for node in statements:
            row = dict(id=node.id,span=span(node),origin=node.origin_id,target=None,value=None,
                       ticks=None,ticks_expr=None,then_block=None,else_block=None,items=None)
            if type(node) in (IRBlockingAssignment, IRNonblockingAssignment):
                row.update(op='nba' if type(node) is IRNonblockingAssignment else 'assign',
                           target=symbols[node.target.symbol],value=expression(node.value))
            elif type(node) is IRDelayedUpdate:
                row.update(op='delayed_update',target=symbols[node.target.symbol],
                           value=expression(node.value),ticks_expr=expression(node.ticks_expr))
            elif type(node) is IRDelay: row.update(op='delay',ticks=format(node.ticks,'x'))
            elif type(node) is IRComputedDelay: row.update(op='computed_delay',ticks_expr=expression(node.ticks_expr))
            elif type(node) is IREventIf:
                row.update(op='if',value=expression(node.condition),then_block=block(node.then_statements),
                           else_block=block(node.else_statements))
            elif type(node) is IREventCase:
                row.update(op='case',value=expression(node.selector),items=[
                    dict(labels=None if item.labels is None else [expression(v) for v in item.labels],
                         block=block(item.statements),span=span(item)) for item in node.items])
            else: unsupported(node, 'statement '+type(node).__name__)
            blocks[index].append(row)
        return index
    declarations = []
    for node in module.declarations:
        if node.kind not in {'variable','parameter'} or node.value_type.value not in {'integer','real'}:
            unsupported(node, 'declaration '+node.kind)
        declarations.append(dict(id=node.id,name=node.name,kind=node.kind,value_type=node.value_type.value,
                                 span=span(node),origin=node.origin_id,
                                 initializer=expression(node.initializer) if node.initializer is not None else None))
    processes = []
    for node in module.event_processes:
        triggers = node.triggers or (() if node.trigger is None else (node.trigger,))
        if node.kind not in ({'initial','always','cross'} if physical else {'initial','always'}): unsupported(node, 'process trigger')
        for t in triggers:
            if t.edge not in {'posedge','negedge','change'}: unsupported(t, 'sensitivity '+str(t.edge))
        processes.append(dict(id=node.id,kind=node.kind,span=span(node),origin=node.origin_id,
                              block=block(node.statements),triggers=[
                              dict(edge=t.edge,symbol=symbols[t.symbol],span=span(t)) for t in triggers]))
    if module.schema_version not in ({'1.2','1.3','1.4','1.5','1.6','1.7','1.10','1.11','1.12'} if physical else {'1.2','1.3','1.4','1.5','1.6','1.7','1.10','1.11'}):
        unsupported(module, 'IR schema '+module.schema_version)
    payload = dict(protocol=4,schema=module.schema_version,name=module.name,declarations=declarations,
                   expressions=expressions,blocks=blocks,processes=processes,spans=len(spans))
    return LoweredProgram(json.dumps(payload,sort_keys=True,ensure_ascii=False,allow_nan=False,
                                    separators=(',',':')).encode(),tuple(spans))
