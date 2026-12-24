# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Required observation and consumed-input contracts for narrow M8.1 exercises."""
from pathlib import Path
from .inspection_evidence import load_inspection_policy

# Fixed capability-probe voltages, not source-semantic or waveform tolerances.
VOLTAGE_BUDGET=1e-12
STOP_SECONDS=3e-9


def validate_observations(value):
    if value['status']!='pass': return
    name=value['probe_id']
    policy=load_inspection_policy()
    if name not in policy['probes']: raise ValueError('unknown probe')
    inputs=value['inputs']
    paths=[row['path'] for row in inputs]
    if len(set(paths))!=len(paths): raise ValueError('duplicate consumed input')
    names=[Path(p).name for p in paths]
    expected_count=6 if name=='osdi-composition' else 3
    if len(paths)!=expected_count or not {'analog.cm','digital.cm'}<=set(names) or sum(n.startswith('libngspice.so') for n in names)!=1:
        raise ValueError('missing native input identity')
    if name=='osdi-composition' and not {'openvaf','gain.vams','model.osdi'}<=set(names):
        raise ValueError('missing composition input identity')
    if name=='api':
        rows={row['name']:row['present'] for row in value['apis']}
        if set(rows)!={api['name'] for api in policy['apis']} or any(api['required'] and not rows[api['name']] for api in policy['apis']):
            raise ValueError('incomplete API observation')
        return
    circuits={'adc':{'below','equal','above'},'adc-repeat':{'below','equal','above'},
              'dac':{'negative'},'dff':{'clocked'},'lifecycle':{'first','second'},
              'osdi-composition':{'composition'}}[name]
    if {row['circuit'] for row in value['samples']}!=circuits: raise ValueError('incomplete circuit observations')
    for circuit in sorted(circuits):
        rows=[row for row in value['samples'] if row['circuit']==circuit]
        times=[row['time'] for row in rows]
        if len(rows)<2 or times[0]!=0 or times!=sorted(times) or times[-1]+1e-18<STOP_SECONDS or times[-1]>4e-9:
            raise ValueError('transient did not reach required stop')
        expected={'below':('input',.899),'equal':('input',.9),'above':('input',.901),
                  'negative':('out',-1.8),'first':('out',.25),'second':('out',.75),
                  'composition':('out',1.2)}.get(circuit)
        if expected is not None:
            node,target=expected
            if any(node not in row['values'] or abs(row['values'][node]-target)>VOLTAGE_BUDGET for row in rows):
                raise ValueError('required voltage observation mismatch')
        if name!='lifecycle':
            events=[row for row in value['events'] if row['circuit']==circuit]
            required={'below':'0','above':'1','negative':'1','clocked':'1','composition':'1'}.get(circuit)
            if not events or required is not None and not any(row['value'].startswith(required) for row in events):
                raise ValueError('missing required model state')
            if any(row['time']<0 or row['time']>4e-9 or row['value'] not in ('0s','1s','Us') for row in events):
                raise ValueError('invalid model event observation')
    if name!='lifecycle' and {row['circuit'] for row in value['events']}!=circuits:
        raise ValueError('unexpected event circuit')


def validate_consumed_inputs(value, identity, generated_digest=None):
    expected={identity['library']['path']:identity['library']['sha256']}
    for row in identity['models']:
        if Path(row['path']).name in ('analog.cm','digital.cm'): expected[row['path']]=row['sha256']
    if value['probe_id']=='osdi-composition':
        for row in identity['composition']:
            if Path(row['path']).name in ('openvaf','gain.vams'): expected[row['path']]=row['sha256']
        if generated_digest is None: raise ValueError('generated OSDI identity missing')
        expected['model.osdi']=generated_digest
    actual={row['path']:row['sha256'] for row in value['inputs']}
    if actual!=expected: raise ValueError('loaded-input-identity-mismatch')
