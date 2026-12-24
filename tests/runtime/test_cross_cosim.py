# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from dataclasses import replace
from fractions import Fraction
import json
import pytest
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import AnalogArrival,CosimError,D2ABinding
from amsforge.runtime.cross_events import CrossBinding,CrossNotification
from amsforge.runtime.physical_time import CosimConfig
from amsforge.ir.partition import partition_mixed_ir
from tests.ir.test_cross_ir import cross_ir
from tests.runtime.cosim_helpers import ScriptedAnalogAdapter


class CrossAdapter(ScriptedAnalogAdapter):
    def configure_cross_events(self,bindings):self.cross=bindings


def setup(arrivals=(),*,config=None,adapter=None):
    m=partition_mixed_ir(cross_ir()).event
    binding=CrossBinding('c0','pc',1,m.span)
    a=adapter or CrossAdapter(arrivals)
    c=CosimCoordinator(m,a,config or CosimConfig(Fraction(1),Fraction(3)),a2d=(),d2a=(),cross=(binding,))
    return c,a


def arrival(time,obs=1,direction=1):
    return AnalogArrival(Fraction(time),(),(CrossNotification('c0',direction,obs),))


def test_cross_only_arrival_and_inclusive_horizon_drain():
    c,a=setup((arrival(1),arrival(3,2)))
    r=c.run()
    assert dict(r.state)['count']==1 and r.final_time==3
    rows=[json.loads(line) for line in r.assignments_ndjson.splitlines()]
    assert [x['time'] for x in rows]==[dict(numerator=1,denominator=1),dict(numerator=3,denominator=1)]
    activations=[json.loads(line) for line in r.synchronization_ndjson.splitlines() if json.loads(line)['operation']=='cross-activate']
    assert [x['observation_id'] for x in activations]==[1,2]


@pytest.mark.parametrize('bad',[arrival(2,1),arrival(2,1,-1),arrival(2,2)])
def test_replayed_or_stale_observation_identity_cannot_invent_work(bad):
    c,_=setup((arrival(1,3),bad))
    with pytest.raises(CosimError):c.run()


def test_identical_callback_replay_during_reevaluation_is_consumed_once():
    class Replay(CrossAdapter):
        def reevaluate(self,time):
            return arrival(time) if time==1 else AnalogArrival(time,())
    c,_=setup((arrival(1),),adapter=Replay((arrival(1),)))
    r=c.run()
    assert len(r.assignments_ndjson.splitlines())==1


def test_duplicate_batch_is_rejected_before_assignment():
    c,_=setup((AnalogArrival(Fraction(1),(),(CrossNotification('c0',1,1),)*2),))
    with pytest.raises(CosimError):c.run()
    assert c.session.state['count']==0


def test_cross_rejects_event_grouping_and_source_first_policy():
    with pytest.raises(CosimError):setup(config=CosimConfig(Fraction(1),Fraction(3),event_time_tolerance_seconds=Fraction(1,100)))
    m=partition_mixed_ir(cross_ir()).event
    with pytest.raises(CosimError):CosimCoordinator(m,CrossAdapter(),CosimConfig(Fraction(1),Fraction(3)),a2d=(),d2a=(),cross=(CrossBinding('c0','pc',1,m.span),),settle_d2a_before_a2d=True)


def test_cross_d2a_uses_final_body_value():
    m=partition_mixed_ir(cross_ir()).event
    a=CrossAdapter((arrival(1),))
    c=CosimCoordinator(m,a,CosimConfig(Fraction(1),Fraction(3)),a2d=(),d2a=(D2ABinding('drive','count','out',((0,0.),(1,1.8))),),cross=(CrossBinding('c0','pc',1,m.span),))
    c.run()
    assert [(t,[u.value for u in updates]) for t,updates in a.updates]==[(Fraction(0),[0.]),(Fraction(1),[1.8])]


def test_source_order_and_existing_active_work_precede_nba(tmp_path):
    from tests.ir.test_project_ir import build
    src='''module top(clk); output clk; electrical clk; integer x,y,z,seen;
      analog begin V(clk)<+1.0;
      @(cross(V(clk)-.9,+1)) begin x=x+1; y=z; end
      @(cross(V(clk)-.9,+1)) seen=x;
      end
      initial begin z=0; #1 z<=7; end endmodule'''
    m=partition_mixed_ir(build(tmp_path,src,analysis_only=True)).event
    bindings=tuple(CrossBinding(c.id,c.body_id,c.direction,c.span) for c in m.cross_events)
    notifications=tuple(CrossNotification(c.id,1,1) for c in reversed(m.cross_events))
    c=CosimCoordinator(m,CrossAdapter((AnalogArrival(Fraction(1),(),notifications),)),CosimConfig(Fraction(1),Fraction(2)),a2d=(),d2a=(),cross=bindings)
    r=c.run();values=dict(r.state)
    states={s.symbol:s for s in m.cross_states}
    x=m.cross_states[0].symbol;y=m.cross_states[1].symbol;seen=m.cross_states[2].symbol
    assert values[x]==1 and values[y]==0 and values[seen]==1
    records=[json.loads(line) for line in r.assignments_ndjson.splitlines()]
    assert records[-1]['value']==7


def test_same_time_source_cross_loop_has_bounded_source_diagnostic():
    class Loop(CrossAdapter):
        def __init__(self):super().__init__((arrival(1),));self.identity=1
        def reevaluate(self,time):
            if time!=1:return AnalogArrival(time,())
            self.identity+=1
            return arrival(time,self.identity)
    c,_=setup(adapter=Loop(),config=CosimConfig(Fraction(1),Fraction(3),max_same_time_iterations=3))
    with pytest.raises(CosimError) as error:c.run()
    assert error.value.time==1 and 'c0' in error.value.bridge_ids
    assert error.value.span.path=='cross.vams'


def test_sampled_real_snapshot_is_committed_before_cross_body(tmp_path):
    from tests.ir.test_project_ir import build
    from amsforge.runtime.sampled_voltage import SampledRealBinding,SampledRealValue
    src='''module top(clk); output clk; electrical clk; real sample,held;
      analog begin V(clk)<+1.; @(cross(V(clk)-.9,+1)) held=sample; end endmodule'''
    m=partition_mixed_ir(build(tmp_path,src,analysis_only=True)).event
    held=m.cross_states[0].symbol
    sample=next(d.name for d in m.declarations if d.kind=='variable' and d.name!=held)
    class Snapshot(CrossAdapter):
        def configure_samples(self,bindings):pass
        def sample_at(self,time):return (SampledRealValue('sample',0.25 if time==0 else 1.25),)
    descriptor=m.cross_events[0]
    a=Snapshot((AnalogArrival(Fraction(1),(),(CrossNotification(descriptor.id,1,1),)),))
    c=CosimCoordinator(m,a,CosimConfig(Fraction(1),Fraction(2)),a2d=(),d2a=(),cross=(CrossBinding(descriptor.id,descriptor.body_id,1,descriptor.span),),sampled_real=(SampledRealBinding('sample',sample,'ctl'),))
    assert dict(c.run().state)[held]==1.25
