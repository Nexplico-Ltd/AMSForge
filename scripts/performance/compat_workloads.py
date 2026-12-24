# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Fixed repository measurement inputs and independent closed-form event oracles."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from amsforge.performance.codec import dumps,parse_config,require
from amsforge.performance.model import Scenario

PROFILES=('computed','captured','triggers','ownership')
IDS=tuple('event-compat-'+name for name in PROFILES)
TEMPLATES=Path(__file__).resolve().parents[2]/'benchmarks/performance'


def _profile(scenario: Scenario) -> str:
    parse_config(dumps(dict(schema_version='1.0',scenarios=[asdict(scenario)])))
    require(scenario.id in IDS,'registered event compatibility workload')
    require(asdict(scenario)==dict(id=scenario.id,family='event',horizon=20000,delay=10,probes=1),'frozen compatibility geometry')
    return scenario.id.removeprefix('event-compat-')


def materialize_compat(scenario: Scenario,destination: Path) -> dict[str,str]:
    profile=_profile(scenario)
    source=(TEMPLATES/f'event-compat-{profile}.vams.in').read_text()
    require(source.count('{{declarations}}')==1,'one declaration substitution')
    source=source.replace('{{declarations}}','\n'.join(f'integer x{i}=0;' for i in range(32)))
    destination.mkdir()
    (destination/'source.vams').write_text(source,encoding='utf-8')
    (destination/'project.json').write_bytes(dumps(dict(schema_version='1.0',top='top',sources=['source.vams'])))
    (destination/'scenario.json').write_bytes(dumps({**asdict(scenario),'compat_profile':profile,
        'density_basis':'recurring source activations per tick','tick_period_seconds':'0.000000001',
        'scalar_candidates':32,'additional_voltage_probes':0,'requested_sampling':False}))
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(destination.iterdir())}


def _oracle(profile,horizon,module):
    """Enumerate formulas for these four sources; never interpret executable IR."""
    origins={o.id:o for o in module.origins}
    symbols={origins[d.origin_id].original_symbol:d.name for d in module.declarations}
    names={v:k for k,v in symbols.items()}
    initial={f'x{i}':0 for i in range(32)}
    initial.update({name:0 for name in dict(computed=(),captured=('n',),triggers=('a','b'),ownership=('clk','shared'))[profile]})
    require(set(symbols)==set(initial),'complete fixed declaration inventory')
    processes=module.event_processes
    owners={}
    for i,process in enumerate(processes):
        for statement in process.statements:
            if hasattr(statement,'target'):
                owners[i,names[statement.target.symbol]]=statement.id
    events,assignments,observations=[],[],[(0,None,None,0)]
    state=initial.copy()
    def event(identifier,tick,sequence,delta=0,phase='active'):
        events.append(dict(tick=tick,delta=delta,phase=phase,insertion_sequence=sequence,event_id=identifier))
    def assign(process,target,value,tick,delta=0,phase='active'):
        assignments.append(dict(tick=tick,delta=delta,process_id=processes[process].id,
            statement_id=owners[process,target],target=symbols[target],value=value))
        state[target]=value
        if target=='x0':observations.append((tick,delta,phase,value))
    count=horizon//10+1
    if profile=='computed':
        for k in range(count):
            event(processes[0].id,10*k,k)
            assign(0,'x0',k+1,10*k)
    elif profile=='captured':
        schedule=[(10*k,0,k) for k in range(count)]+[(13+10*k,1,k) for k in range((horizon-13)//10+1)]
        for tick,kind,k in sorted(schedule):
            if kind==0:
                event(processes[0].id,tick,2*k)
                assign(0,'n',1-k%2,tick)
            else:
                event(f'captured:{k}',tick,2*k+1,phase='nonblocking-update')
                assign(0,'x0',1-k%2,tick,phase='nonblocking-update')
    elif profile=='ownership':
        event(processes[0].id,0,0)
        for k in range(1,count):
            tick=10*k
            event(processes[0].id,tick,2*k-1)
            assign(0,'clk',k%2,tick)
            process=1 if k%2 else 2
            event(processes[process].id,tick,2*k)
            assign(process,'shared',k%2,tick)
            if k%2:assign(1,'x0',((k+1)//2)%256,tick)
    else:
        # At common multiples of 30, the 15-tick continuation was inserted
        # before the 10-tick source continuation. Pending restarts use delta 1.
        schedule=[(10*k,0,1,'source',k) for k in range(count)]
        schedule += [(15*k,int(k>0),2,'start',k) for k in range(horizon//15+1)]
        schedule += [(15*k,0,0,'finish',k) for k in range(1,horizon//15+1)]
        sequences={('source',0):0}
        sequence=1
        for tick,delta,_,kind,k in sorted(schedule):
            event(processes[0 if kind=='source' else 1].id,tick,sequences[kind,k],delta)
            if kind=='source':
                assign(0,'a',1-k%2,tick);assign(0,'b',1-k%2,tick)
                if k==0:sequences['start',0]=sequence;sequence+=1
                sequences['source',k+1]=sequence;sequence+=1
            elif kind=='start':
                assign(1,'x0',k+1,tick,delta)
                sequences['finish',k+1]=sequence;sequence+=1
            else:
                sequences['start',k]=sequence;sequence+=1
    return events,assignments,state,observations,symbols


def check_compat_semantics(scenario: Scenario,run: Path) -> dict[str,object]:
    from amsforge.ir import parse_ir_json
    from amsforge.probes.recording import RecordingReader
    profile=_profile(scenario)
    require(json.loads((run/'manifest.json').read_bytes())['status']=='completed','completed compatibility run')
    module=parse_ir_json((run/'model.ir.json').read_text())
    require(module.schema_version==('1.11' if profile=='ownership' else '1.10'),'compatibility IR schema')
    events,assignments,state,observations,symbols=_oracle(profile,scenario.horizon,module)
    for name,expected in [('events.ndjson',events),('assignments.ndjson',assignments)]:
        with (run/name).open() as stream:
            for row in expected:
                line=stream.readline()
                require(bool(line) and json.loads(line)==row,f'compatibility {name} exact ordered records')
            require(stream.read()=='',f'compatibility {name} complete inventory')
    expected_state=dict(schema_version='1.0',module=module.name,tick=scenario.horizon,declarations=[
        dict(name=d.name,kind=d.kind,value_type=d.value_type.value,initialized=True,
             value=state[next(name for name,symbol in symbols.items() if symbol==d.name)]) for d in module.declarations])
    require(json.loads((run/'state.json').read_bytes())==expected_state,'compatibility final state and initialization')
    reader=RecordingReader(run)
    require(len(reader.metadata.signals)==1 and reader.metadata.signals[0].canonical_path==('top','x0'),'compatibility selected signal')
    rows=reader.iter_observations()
    for n,expected in enumerate(observations):
        row=next(rows,None)
        require(row is not None and row.sequence==n and row.initialized and row.value_type=='integer'
            and row.operation=='event_value' and row.signal_id==reader.metadata.signals[0].signal_id
            and row.acquisition==('initial' if n==0 else 'event_commit')
            and (row.tick,row.delta,row.phase,row.value)==expected,'compatibility complete observations')
    require(next(rows,None) is None,'compatibility observation inventory')
    return dict(status='passed',profile=profile,events=len(events),assignments=len(assignments),
                recurrences=scenario.horizon//scenario.delay+1,final_x0=state['x0'])
