# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import json
import pytest
from tests.ir.test_mixed_ir import build, SOURCE
from tests.runtime.cosim_helpers import ScriptedAnalogAdapter
from amsforge.ir.partition import partition_mixed_ir
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.physical_time import CosimConfig
from amsforge.runtime.cosim_contracts import AnalogArrival, A2DNotification, CosimError


@pytest.mark.parametrize('crossing_tick', [1, 2, 3])
def test_mixed_earliest_boundary(crossing_tick):
    source = SOURCE.replace('integer reacted;', 'integer reacted; integer scheduled; initial begin #2 scheduled = 7; end')
    parts = partition_mixed_ir(build(source))
    adapter = ScriptedAnalogAdapter((AnalogArrival(Fraction(crossing_tick), (A2DNotification('sense', 1),)),))
    run = CosimCoordinator(parts.event, adapter, CosimConfig(Fraction(1), Fraction(4)), a2d=parts.a2d, d2a=parts.d2a).run()
    assert dict(run.state)['scheduled'] == 7
    assert dict(run.state)['reacted'] == 1
    records = [json.loads(line) for line in run.assignments_ndjson.splitlines()]
    commits = {r['target']: r for r in records}
    assert commits['scheduled']['effective_time'] == {'numerator': 2, 'denominator': 1}
    assert commits['reacted']['effective_time'] == {'numerator': crossing_tick, 'denominator': 1}
    assert run.final_time == 4


class Oscillating(ScriptedAnalogAdapter):
    value = 0
    def reevaluate(self, time):
        self.value = 1 - self.value
        return AnalogArrival(time, (A2DNotification('sense', self.value),))


def test_mixed_zero_time_oscillation_is_bounded():
    parts = partition_mixed_ir(build())
    config = CosimConfig(Fraction(1), Fraction(1), max_same_time_iterations=3)
    with pytest.raises(CosimError) as caught:
        CosimCoordinator(parts.event, Oscillating(), config, a2d=parts.a2d, d2a=parts.d2a).run()
    assert caught.value.time == 0
    assert caught.value.iteration == 3


@pytest.mark.parametrize('edge,initial_clock,arrival_clock',[('posedge',0,1),('negedge',1,0)])
def test_cdr_tied_data_source_settles_before_clock_sampling(edge,initial_clock,arrival_clock):
    from amsforge.frontend.analyzer import analyze_text
    from amsforge.ir import build_event_ir
    from amsforge.runtime.cosim_contracts import A2DBinding,D2ABinding
    ir=build_event_ir(analyze_text(f'''module m; integer stimulus,sliced,clock,seen;
      initial begin stimulus=0; #1 stimulus=1; end
      always @({edge} clock) seen=sliced; endmodule''','tie.vams'))
    class DirectSource(ScriptedAnalogAdapter):
        value=0
        notified=0
        def initialize(self,a2d,d2a):
            return AnalogArrival(Fraction(0),(A2DNotification('data',0),A2DNotification('clock',initial_clock)))
        def apply_updates(self,time,updates):
            self.value=int(updates[-1].value)
        def reevaluate(self,time):
            if self.value!=self.notified:
                self.notified=self.value
                return AnalogArrival(time,(A2DNotification('data',self.value),))
            return AnalogArrival(time,())
    adapter=DirectSource((AnalogArrival(Fraction(1),(A2DNotification('clock',arrival_clock),)),))
    run=CosimCoordinator(ir,adapter,CosimConfig(Fraction(1),Fraction(2)),
        a2d=(A2DBinding('data','sliced','data'),A2DBinding('clock','clock','clock')),
        d2a=(D2ABinding('drive','stimulus','drive',((0,0.0),(1,1.0))),),
        settle_d2a_before_a2d=True).run()
    assert dict(run.state)['seen']==1


def test_requested_observation_grid_forces_physical_stops():
    parts=partition_mixed_ir(build())
    seen=[]
    adapter=ScriptedAnalogAdapter()
    run=CosimCoordinator(parts.event,adapter,CosimConfig(Fraction(1),Fraction(4)),
        a2d=parts.a2d,d2a=parts.d2a,
        observation_times=tuple(Fraction(i) for i in range(5)),on_observation=seen.append).run()
    assert seen==[Fraction(i) for i in range(5)]
    assert run.final_time==4
