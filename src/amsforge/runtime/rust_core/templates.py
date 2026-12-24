# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Derive trace line templates from the real sink encoders.

A template is the encoder output for one record shape with distinctive integer sentinels,
split at the sentinels. The native core only fills the numbers, so key order, escaping,
separators and mapper behavior are those of the Python encoder by construction.
"""
import json
import re
from .loader import RustEngineError

_SENTINEL={'delta':1000000000039,'insertion_sequence':1000000000061,'tick':1000000000063,'value':1000000000099,'captured_sequence':1000000000121}
EVENT_FIELDS=('delta','insertion_sequence','tick')
ASSIGNMENT_FIELDS=('delta','tick','value')


def statement_owners(data:dict)->list[tuple[str,dict]]:
    """Process id and statement row for every assignment-like statement, in source order."""
    blocks=data['blocks'];out=[]
    def walk(index,process_id):
        for s in blocks[index]:
            if s['op'] in ('assign','nba','delayed_update'):out.append((process_id,s))
            for child in (s['then_block'],s['else_block']):
                if child is not None:walk(child,process_id)
            for item in s['items'] or ():walk(item['block'],process_id)
    for p in data['processes']:walk(p['block'],p['id'])
    return out


def split_line(line:str,fields:tuple)->tuple[list[str],list[str]]:
    # Consume whole JSON strings so digits in identifiers and mapped paths stay literal.
    tokens=re.finditer(r'"(?:[^"\\]|\\.)*"|(?P<number>-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)',line)
    numeric={str(_SENTINEL[name]):[] for name in fields}
    previous = None
    for token in tokens:
        number=token.group('number')
        if number in numeric:numeric[number].append(token.start())
        elif 'captured_sequence' in fields and previous == '"event_id"' and token.group(0) == json.dumps('captured:'+str(_SENTINEL['captured_sequence'])):
            numeric[str(_SENTINEL['captured_sequence'])].append(token.start()+len('"captured:'))
        previous = token.group(0)
    positions=[]
    for name in fields:
        matches=numeric[str(_SENTINEL[name])]
        if len(matches)!=1:raise RustEngineError('Trace line template sentinel is not unique.')
        positions.append((matches[0],name))
    positions.sort()
    segments,order,cursor=[],[],0
    for position,name in positions:
        segments.append(line[cursor:position]);order.append(name)
        cursor=position+len(str(_SENTINEL[name]))
    segments.append(line[cursor:])
    rebuilt=segments[0]+''.join(str(_SENTINEL[n])+segments[i+1] for i,n in enumerate(order))
    if rebuilt!=line:raise RustEngineError('Trace line template does not reproduce the encoder output.')
    return segments,order


def derive_templates(data:dict,render_event,render_assignment,declarations:list[dict])->bytes:
    """`render_*` map a record dict to its line text (without the newline)."""
    names=[d['name'] for d in declarations]
    events,assignments=[],[]
    captured=None
    def event(identifier,phase):
        line=render_event({'tick':_SENTINEL['tick'],'delta':_SENTINEL['delta'],'phase':phase,
                           'insertion_sequence':_SENTINEL['insertion_sequence'],'event_id':identifier})
        segments,order=split_line(line,EVENT_FIELDS)
        events.append(dict(id=identifier,phase=phase,segments=segments,fields=order))
    for p in data['processes']:event(p['id'],'active')
    for process_id,s in statement_owners(data):
        if s['op']=='nba':event(s['id'],'nonblocking-update')
        if s['op']=='delayed_update' and captured is None:
            line=render_event(dict(tick=_SENTINEL['tick'],delta=_SENTINEL['delta'],phase='nonblocking-update',
                                   insertion_sequence=_SENTINEL['insertion_sequence'],event_id='captured:'+str(_SENTINEL['captured_sequence'])))
            segments,order=split_line(line,EVENT_FIELDS+('captured_sequence',))
            captured=dict(segments=segments,fields=order)
        line=render_assignment({'tick':_SENTINEL['tick'],'delta':_SENTINEL['delta'],'process_id':process_id,
                                'statement_id':s['id'],'target':names[s['target']],'value':_SENTINEL['value']})
        segments,order=split_line(line,ASSIGNMENT_FIELDS)
        assignments.append(dict(process_id=process_id,statement_id=s['id'],target=names[s['target']],segments=segments,fields=order))
    return json.dumps(dict(events=events,assignments=assignments,captured_event=captured),ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
