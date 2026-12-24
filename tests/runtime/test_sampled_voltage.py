# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import json
import pytest
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import A2DBinding, A2DNotification, AnalogArrival, CosimError
from amsforge.runtime.sampled_voltage import SampledRealBinding, SampledRealValue
from amsforge.runtime.physical_time import CosimConfig
from amsforge.runtime.event_values import EventExecutionError
from tests.ir.test_project_ir import build
from tests.runtime.test_computed_delays import variable
from tests.runtime.cosim_helpers import ScriptedAnalogAdapter


class SamplingAdapter(ScriptedAnalogAdapter):
    def __init__(self):
        super().__init__()
        self.voltage=0.5
        self.sample_times=[]
        self.edge_sent=False

    def configure_samples(self,bindings):
        self.bindings=bindings

    def sample_at(self,time):
        self.sample_times.append(time)
        return tuple(SampledRealValue(b.id,self.voltage) for b in self.bindings)

    def advance(self,limit):
        self.voltage=0.8 if limit==2 else 1.1
        return super().advance(limit)

    def reevaluate(self,time):
        self.voltage=1.1
        if time==2 and not self.edge_sent:
            self.edge_sent=True
            return AnalogArrival(time,(A2DNotification('clock',1),))
        return AnalogArrival(time,())


def setup(tmp_path,adapter=None,source=None):
    ir=build(tmp_path,source or '''module top; real sample,a,b,c,d; integer clk;
      initial begin a=sample; #2 b=sample; #0 c=sample; #1 a=sample; end
      always @(posedge clk) d=sample; endmodule''')
    binding=SampledRealBinding('control',variable(ir,'sample'),'control-node')
    coordinator=CosimCoordinator(ir,adapter or SamplingAdapter(),CosimConfig(Fraction(1),Fraction(3)),
      a2d=(A2DBinding('clock',variable(ir,'clk'),'clock-node'),),d2a=(),sampled_real=(binding,))
    return ir,coordinator


def test_sample_before_des_and_hold_across_reevaluation(tmp_path):
    adapter=SamplingAdapter()
    ir,coordinator=setup(tmp_path,adapter)
    run=coordinator.run()
    result=dict(run.state)
    assert [result[variable(ir,n)] for n in ('a','b','c','d')]==[1.1,0.8,0.8,0.8]
    assert adapter.sample_times==[Fraction(0),Fraction(2),Fraction(3)]
    records=list(map(json.loads,run.synchronization_ndjson.splitlines()))
    assert len([r for r in records if r['operation']=='sampled-real-commit'])==3
    assert [r['value'] for r in records if r['operation']=='sampled-real-commit']==[0.5,0.8,1.1]


def test_missing_sampling_capability_fails(tmp_path):
    with pytest.raises(CosimError,match='sampling capability'):
        setup(tmp_path,ScriptedAnalogAdapter())


@pytest.mark.parametrize('payload',[
    (), (SampledRealValue('unknown',0.1),),
    (SampledRealValue('control',0.1),SampledRealValue('control',0.2)),
    (SampledRealValue('control',1),), (SampledRealValue('control',True),),
    (SampledRealValue('control',float('nan')),), (SampledRealValue('control',float('inf')),),
])
def test_invalid_sample_batches_fail_before_dispatch(tmp_path,payload):
    class BadAdapter(SamplingAdapter):
        def sample_at(self,time):return payload
    _,coordinator=setup(tmp_path,BadAdapter())
    with pytest.raises(CosimError):coordinator.run()
    assert not coordinator.session.scheduler.trace()


@pytest.mark.parametrize('declaration,body',[
    ('real sample=0.0;','initial x=sample;'),
    ('real sample;','initial begin sample=1.0; x=sample; end'),
    ('integer sample;','initial x=sample;'),
])
def test_sample_target_requires_external_real_owner(tmp_path,declaration,body):
    source=f'module top; {declaration} real x; integer clk; {body} endmodule'
    with pytest.raises(EventExecutionError):setup(tmp_path,source=source)


def test_duplicate_cross_kind_id_and_target_fail(tmp_path):
    ir=build(tmp_path,'module top; real sample,x; integer clk; initial x=sample; endmodule')
    for binding in (SampledRealBinding('clock',variable(ir,'sample'),'sample'),
                    SampledRealBinding('control',variable(ir,'clk'),'sample')):
        with pytest.raises(EventExecutionError):
            CosimCoordinator(ir,SamplingAdapter(),CosimConfig(Fraction(1),Fraction(1)),
              a2d=(A2DBinding('clock',variable(ir,'clk'),'clock'),),d2a=(),sampled_real=(binding,))
