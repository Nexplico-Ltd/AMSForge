# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Complete synthetic observations for orchestration-only unit tests."""
import hashlib
from pathlib import Path
from amsforge.backends.ngspice.inspection_evidence import load_inspection_policy
from amsforge.backends.ngspice.inspection_identity import inspect_identity


def payload(name,library=None,work=None):
    value=dict(probe_id=name,status='pass',code='observed',samples=[],events=[],apis=[],inputs=[])
    if library is None:
        rows=[dict(path='/fixture/'+n,sha256='a'*64) for n in ('libngspice.so','analog.cm','digital.cm')]
    else:
        identity=inspect_identity(library).identity
        rows=[identity['library']]+[r for r in identity['models'] if Path(r['path']).name in ('analog.cm','digital.cm')]
        if name=='osdi-composition':
            (work/'model.osdi').write_bytes(b'compiled fixture')
            rows+=identity['composition']+[dict(path='model.osdi',sha256=hashlib.sha256(b'compiled fixture').hexdigest())]
    value['inputs']=rows
    if name=='api':
        value['apis']=[dict(name=api['name'],present=True) for api in load_inspection_policy()['apis']]
        return value
    cases={'adc':[('below','input',.899,'0s'),('equal','input',.9,'0s'),('above','input',.901,'1s')],
           'dac':[('negative','out',-1.8,'1s')],'dff':[('clocked','input',1.8,'1s')],
           'lifecycle':[('first','out',.25,None),('second','out',.75,None)],
           'osdi-composition':[('composition','out',1.2,'1s')]}
    for label,node,voltage,state in cases['adc' if name=='adc-repeat' else name]:
        value['samples'] += [dict(circuit=label,time=t,values={node:voltage}) for t in (0.,3e-9)]
        if state: value['events'].append(dict(circuit=label,time=0.,value=state))
    return value
