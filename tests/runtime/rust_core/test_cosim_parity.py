# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Run existing semantic scenarios through both physical engines."""
from fractions import Fraction as F
import importlib
import inspect
from pathlib import Path
import pytest

pytestmark=pytest.mark.rust_native

CASES=[
    ('test_mixed_synchronization','test_mixed_earliest_boundary',(n,)) for n in (1,2,3)] + [
    ('test_mixed_synchronization','test_mixed_zero_time_oscillation_is_bounded',()),
    ('test_mixed_synchronization','test_cdr_tied_data_source_settles_before_clock_sampling',('posedge',0,1)),
    ('test_mixed_synchronization','test_cdr_tied_data_source_settles_before_clock_sampling',('negedge',1,0)),
    ('test_mixed_synchronization','test_requested_observation_grid_forces_physical_stops',()),
    ('test_cross_cosim','test_cross_only_arrival_and_inclusive_horizon_drain',()),
    ('test_cross_cosim','test_identical_callback_replay_during_reevaluation_is_consumed_once',()),
    ('test_cross_cosim','test_duplicate_batch_is_rejected_before_assignment',()),
    ('test_cross_cosim','test_cross_rejects_event_grouping_and_source_first_policy',()),
    ('test_cross_cosim','test_cross_d2a_uses_final_body_value',()),
    ('test_cross_cosim','test_source_order_and_existing_active_work_precede_nba',()),
    ('test_cross_cosim','test_same_time_source_cross_loop_has_bounded_source_diagnostic',()),
    ('test_cross_cosim','test_sampled_real_snapshot_is_committed_before_cross_body',()),
    ('test_sampled_voltage','test_sample_before_des_and_hold_across_reevaluation',()),
    ('test_sampled_voltage','test_missing_sampling_capability_fails',()),
]

@pytest.mark.parametrize('module_name,name,args',CASES)
def test_existing_coordinator_semantics_match_reference(monkeypatch,tmp_path,module_name,name,args):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    module=importlib.import_module('tests.runtime.'+module_name)
    original=module.CosimCoordinator
    results=[]
    for engine in ('python','rust'):
        captured=[]
        class Selected(original):
            def __init__(self,*a,**kw):
                super().__init__(*a,event_engine=engine,**kw)
            def run(self):
                try:
                    result=super().run();captured.append(result);return result
                except Exception as e:
                    captured.append((type(e).__name__,str(e),getattr(e,'span',None)));raise
        with monkeypatch.context() as context:
            context.setattr(module,'CosimCoordinator',Selected)
            function=getattr(module,name)
            kwargs={}
            if 'tmp_path' in inspect.signature(function).parameters:
                directory=tmp_path/engine;directory.mkdir();kwargs['tmp_path']=directory
            function(*args,**kwargs)
        results.append(captured)
    # Source paths are deliberately distinct per engine; canonical runtime records do not embed them.
    assert results[0]==results[1]

def test_observation_only_stop_does_not_consume_future_work():
    from amsforge.runtime.cosim import CosimCoordinator
    from amsforge.runtime.physical_time import CosimConfig
    from tests.runtime.cosim_helpers import ScriptedAnalogAdapter,event_module
    module=event_module('module m; integer clk,out,y; initial begin out=0; #2 out=1; end always @(posedge clk) y=1; endmodule')
    results=[]
    for engine in ('python','rust'):
        samples=[]
        c=CosimCoordinator(module,ScriptedAnalogAdapter(),CosimConfig(F(1),F(3)),a2d=(),d2a=(),event_engine=engine,
            requested_observation_times=iter((F(1,2),F(3,2),F(5,2))),on_requested_observation=lambda time:samples.append((time,c.session.state['out'])))
        result=c.run()
        assert samples==[(F(1,2),0),(F(3,2),0),(F(5,2),1)]
        results.append(result)
    assert results[0]==results[1]

def test_grouped_delays_and_nba_keep_reference_order():
    from amsforge.runtime.cosim import CosimCoordinator
    from amsforge.runtime.physical_time import CosimConfig
    from amsforge.runtime.cosim_contracts import A2DBinding,AnalogArrival,A2DNotification
    from tests.runtime.cosim_helpers import ScriptedAnalogAdapter,event_module
    module=event_module('module m; integer clk,x,y; initial begin #11 x=1; #0 x<=2; #1 x=3; end always @(posedge clk) y=1; endmodule')
    results=[]
    for engine in ('python','rust'):
        adapter=ScriptedAnalogAdapter((AnalogArrival(F(1),(A2DNotification('sense',1),)),))
        c=CosimCoordinator(module,adapter,CosimConfig(F(1,10),F(2),event_time_tolerance_seconds=F(1,4)),a2d=(A2DBinding('sense','clk','v'),),d2a=(),event_engine=engine)
        results.append(c.run())
        assert dict(results[-1].state)['x']==2
    assert results[0]==results[1]
