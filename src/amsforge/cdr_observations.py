# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict source-mapped CDR observation publication without correlation."""
from fractions import Fraction
import json
import math
from pathlib import Path
from amsforge.ir import parse_ir_json
from amsforge.ir.model import IRBlockingAssignment, IRNonblockingAssignment
from amsforge.ir.extended_validate import walk_nodes
from amsforge.ir.partition import partition_mixed_ir
from amsforge.runtime.event_values import initialize_state
from amsforge.runtime.physical_time import time_record

SIGNALS={'stimulus_bit':'input_data','sliced_bit':'sliced_data',
         'recovered_data':'recovered_data','recovered_clock':'recovered_clock',
         'up':'up','dn':'dn'}


def exact_time(value):
    if (not isinstance(value,dict) or set(value)!={'numerator','denominator'}
            or type(value['numerator']) is not int or type(value['denominator']) is not int
            or value['denominator']<=0):
        raise ValueError('invalid exact observation time')
    result=Fraction(value['numerator'],value['denominator'])
    if result<0:
        raise ValueError('negative observation time')
    return result


def rows(path):
    with Path(path).open() as stream:
        for line in stream:
            value=json.loads(line)
            if not isinstance(value,dict):
                raise ValueError('observation record must be an object')
            yield value


def encoded(records):
    return ''.join(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n'
                   for r in records).encode()


def render_cdr_observations(run_dir: Path, *, horizon: Fraction, ui: Fraction, origins: dict) -> dict[str,bytes]:
    run_dir=Path(run_dir)
    if not isinstance(horizon,Fraction) or not isinstance(ui,Fraction) or ui<=0 or horizon<=0 or horizon%ui:
        raise ValueError('CDR horizon must be a positive integer number of UIs')
    raw=json.loads((run_dir/'model.ir.json').read_text())
    module=parse_ir_json(json.dumps(raw))
    if module.name!='cdr_top' or origins.get('origins')!=raw['origins']:
        raise ValueError('corrupt CDR origin mapping')
    aliases={}
    for row in origins.get('symbols',[]):
        if row['qualified'] in aliases:
            raise ValueError('duplicate origin alias')
        aliases[row['qualified']]=row['symbol']
    symbols={aliases['cdr_top.'+key]:name for key,name in SIGNALS.items()}
    if len(symbols)!=6:
        raise ValueError('CDR signals must have distinct state owners')
    declarations={d.name:d for d in module.declarations}
    known={o.id:o for o in module.origins}
    for key in SIGNALS:
        target=aliases['cdr_top.'+key]
        declaration=declarations.get(target)
        origin=known.get(declaration.origin_id) if declaration else None
        if origin is None or origin.instance_path!=(module.name,) or origin.original_symbol!=key:
            raise ValueError('corrupt CDR signal alias')
    statements={n.id:n for n in walk_nodes(module.event_processes) if isinstance(n,(IRBlockingAssignment,IRNonblockingAssignment))}
    bridge_ids={b.id for b in module.bridges}
    states={}; events=[]
    def record(target,value,time,origin_id,operation):
        if target not in declarations or origin_id not in known:
            raise ValueError('missing observation source origin')
        o=known[origin_id]
        return dict(signal=symbols[target],time=time_record(time),value=value,
                    origin_id=origin_id,instance_path=list(o.instance_path),
                    source_path=o.declaration_span.path,operation=operation)
    initial=initialize_state(partition_mixed_ir(module).event)
    for target,name in symbols.items():
        value=initial.get(target)
        if value is not None:
            if type(value) is not int or value not in (0,1):
                raise ValueError('nonbinary CDR initializer')
            states[name]=value
            events.append(record(target,value,Fraction(0),declarations[target].origin_id,'initializer'))
    last=Fraction(0); seen=set(); rises=[]; decisions=[]; clock_time=None
    for row in rows(run_dir/'assignments.ndjson'):
        time=exact_time(row.get('effective_time',row['time']))
        if time<last or time>horizon:
            raise ValueError('out-of-order CDR assignment time')
        last=time
        target=row.get('target')
        if target not in symbols:
            continue
        name=symbols[target];value=row.get('value')
        if type(value) is not int or value not in (0,1):
            raise ValueError('nonbinary CDR signal')
        seen.add(name)
        if name=='recovered_clock':
            clock_time=time
            if value==1:rises.append(time)
        elif name=='recovered_data':decisions.append(time)
        elif name in ('input_data','sliced_data') and time>0 and time==clock_time and states.get(name)!=value:
            raise ValueError('data update followed a simultaneous clock edge')
        statement=statements.get(row.get('statement_id'))
        if statement is None:
            if row.get('bridge_id') not in bridge_ids:
                raise ValueError('unknown CDR assignment origin')
            oid=declarations[target].origin_id
        else:
            oid=statement.origin_id
        if name=='recovered_clock' and states.get(name)==value:
            raise ValueError('duplicate recovered-clock level')
        if states.get(name)!=value or name=='recovered_data':
            events.append(record(target,value,time,oid,'assignment'))
        states[name]=value
    if set(states)!=set(SIGNALS.values()) or not {'recovered_clock','recovered_data'}<=seen:
        raise ValueError('missing CDR physical signal records')
    if rises!=decisions:
        raise ValueError('missing or duplicate recovered-data decision at a clock rise')
    if sum(r['signal']=='recovered_clock' for r in events)<3:
        raise ValueError('CDR physical clock did not toggle')
    grid=[]
    for i,row in enumerate(rows(run_dir/'cdr-grid-raw.ndjson')):
        time=exact_time(row['time']);value=row.get('voltage')
        if time!=i*ui or time>horizon or type(value) not in (int,float) or not math.isfinite(value):
            raise ValueError('missing, duplicate, or invalid Vctrl grid point')
        grid.append(dict(time=time_record(time),vctrl_volts=float(value)))
    if len(grid)!=int(horizon/ui)+1:
        raise ValueError('missing Vctrl grid endpoint')
    return {'cdr-events.ndjson':encoded(events),'cdr-vctrl.ndjson':encoded(grid)}
