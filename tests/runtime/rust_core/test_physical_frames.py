# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Reject corrupt native frames at the consuming adapter boundary."""
import json
from fractions import Fraction as F
from types import SimpleNamespace
import pytest
from tests.runtime.rust_core.test_lower import build
from amsforge.runtime.physical_time import CosimConfig

pytestmark=pytest.mark.rust_native

@pytest.mark.parametrize('damage',['denominator','target','sequence','status','count','truncated','effective','assignment_nominal','assignment_delta','bridge_id','error_status','numeric_noncanonical','numeric_infinite','duplicate_integer','duplicate_real'])
def test_corrupt_frame_closes_session(damage):
    from amsforge.runtime.physical_session import create_physical_session
    from amsforge.runtime.rust_core.loader import RustEngineError
    source=('module m; integer clk,y; real x; initial x=1.0; always @(posedge clk) y=1; endmodule'
            if damage=='duplicate_real' else
            'module m; integer clk,x,y; initial x=1; always @(posedge clk) y=1; endmodule')
    m=build(source)
    events,assignments,commits=[],[],[]
    s=create_physical_session(m,CosimConfig(F(1),F(3)),(),event_engine='rust',
                              event_sink=events,assignment_sink=assignments,on_commit=commits.append)
    core=s._core
    class Corrupt:
        def __getattr__(self,key):return getattr(core,key)
        def drain_at(self,*args,**kwargs):
            batch=core.drain_at(*args,**kwargs);raw=bytes(batch.payload)
            n=int.from_bytes(raw[:4],'little');h=json.loads(raw[4:4+n]);body=raw[4+n:]
            if damage=='denominator':h['commits'][0]['time']=['0','0']
            elif damage=='target':h['commits'][0]['target']='missing'
            elif damage=='sequence':h['commits'][0]['sequence']='1'
            elif damage=='status':h['status']='unrecognized'
            elif damage=='count':h['commit_count']+=1
            elif damage=='effective':h['first_event'][1]=['1','1']
            elif damage=='assignment_nominal':h['commits'][0]['nominal_time']=['1','1']
            elif damage=='assignment_delta':h['commits'][0]['delta']='1'
            elif damage=='bridge_id':h['commits'][0]['bridge_id']='forged'
            elif damage=='error_status':h['status']='error'
            elif damage=='truncated':body=body[:-1]
            elif damage=='numeric_noncanonical':h['commits'][0]['value']={'$integer':'01'}
            elif damage=='numeric_infinite':h['commits'][0]['value']={'$real':'7ff0000000000000'}
            header=json.dumps(h).encode()
            if damage.startswith('duplicate_'):
                original=json.dumps(h['commits'][0]['value']).encode()
                pair=original[1:-1]
                header=header.replace(original,b'{'+pair+b', '+pair+b'}',1)
            return SimpleNamespace(payload=len(header).to_bytes(4,'little')+header+body,status=h['status'] if damage=='error_status' else batch.status,completed_dispatches=batch.completed_dispatches)
    s._core=Corrupt()
    with pytest.raises(RustEngineError):s.drain_at(F(0))
    assert s.terminal
    assert events==assignments==commits==[]


@pytest.mark.parametrize('value', [-0.0, float.fromhex('0x0.0000000000001p-1022')])
def test_sampled_real_commit_preserves_bits_through_adapter(value,tmp_path):
    import struct
    from amsforge.runtime.physical_session import create_physical_session
    from tests.runtime.rust_core.test_lower import _project
    module=_project(tmp_path,'module top; integer clk,x; real held; always @(posedge clk) x=1; endmodule')
    held=module.declarations[-1].name
    commits=[]
    session=create_physical_session(module,CosimConfig(F(1),F(3)),(held,),
                                    event_engine='rust',on_commit=commits.append)
    try:
        session.commit_sampled_real(((held,value,'sample',module.span),),time=F(0))
        assert len(commits)==1
        assert struct.pack('>d',commits[0].value)==struct.pack('>d',value)
        assert struct.pack('>d',session.state[held])==struct.pack('>d',value)
    finally:
        session.close()
