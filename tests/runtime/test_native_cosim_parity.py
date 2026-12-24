# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compare the standalone typed coordinator with the existing Python algorithm."""
from fractions import Fraction as F
import json
import os
from pathlib import Path
import subprocess
import pytest
from tests.backend.test_native_cosim_abi import pinned_native_environment

CASES={
    'uninitialized_d2a_has_source_diagnostic':'module m; integer clk,out,q,z; initial z=0; always @(posedge clk) q=1; endmodule',
    'unmapped_d2a_has_source_diagnostic':'module m; integer clk,out,q; initial out=8; always @(posedge clk) q=1; endmodule',
    'source_first_tie_order_is_preserved':'module m; integer clk,out,q; initial begin out=0; #1 out=1; end always @(posedge clk) q=out; endmodule',

    'dispatch_limit_is_distinct_from_feedback_limit':'module m; integer clk,out,q; initial out=0; always @(posedge clk) q=1; endmodule',
    'binding_order_is_preserved':'module m; integer clk,clk2,out,q; initial begin out=0; #2 out=1; end always @(posedge clk) q=out; endmodule',
    'binding_reverse_order_is_preserved':'module m; integer clk,clk2,out,q; initial begin out=0; #2 out=1; end always @(posedge clk) q=out; endmodule',
    'arrival_first_matches_python':'module m; integer clk,out,q; initial begin out=0; #2 out=1; end always @(posedge clk) q=out; endmodule',
    'nba_edges_use_next_delta':'module m; integer clk,out,q; initial begin out=0; #1 out<=1; end always @(posedge clk) q<=out; endmodule',
    'grouped_nominal_order_is_preserved':'module m; integer clk,out,q; initial begin out=0; #11 out=1; #0 out<=2; #1 out=3; end always @(posedge clk) q=1; endmodule',
    'zero_time_feedback_is_bounded':'module m; integer clk,out,q; initial out=0; always @(posedge clk) q=1; endmodule',
    'invalid_late_a2d_batch_is_atomic':'module m; integer clk,out,q; initial out=0; always @(posedge clk) q=1; endmodule',
    'observation_stop_does_not_dispatch_future_work':'module m; integer clk,out; initial begin out=0; #2 out=1; end endmodule',
    'inclusive_horizon_drains_all_deltas':'module m; integer clk,out,q; initial begin out=0; #3 begin out<=1; #0 q<=2; end end endmodule',
}

for _mode in ('missing_baseline','duplicate_baseline','nonbinary_baseline','unchanged_same_time','reevaluate_time'):
    CASES[_mode]=CASES['arrival_first_matches_python']

@pytest.mark.parametrize('case',CASES)
def test_native_coordinator_matches_reference(pinned_native_environment,tmp_path,case):
    from tests.runtime.cosim_helpers import event_module,ScriptedAnalogAdapter
    from amsforge.runtime.cosim import CosimCoordinator
    from amsforge.runtime.cosim_contracts import A2DBinding,A2DNotification,AnalogArrival,D2ABinding
    from amsforge.runtime.physical_time import CosimConfig
    from amsforge.runtime.rust_core.physical_lower import lower_physical
    from amsforge.prepared_mixed.payload import pack
    from dataclasses import asdict
    source=CASES[case]
    if 'always' not in source:source=source.replace('module m;','module m; integer seen;').replace('endmodule','always @(posedge clk) seen=out; endmodule')
    module=event_module(source);span=module.span
    grouped=case=='grouped_nominal_order_is_preserved'
    cfg=CosimConfig(F(1,10) if grouped else F(1),F(2) if grouped else F(3),F(1,4) if grouped else F(0),max_same_time_iterations=4,max_events_per_time=1 if case=='dispatch_limit_is_distinct_from_feedback_limit' else 10000)
    a=(A2DBinding('sense','clk','clock',span),)
    d=(D2ABinding('drive','out','drive',tuple((i,float(i)) for i in range(4)),span),)
    crossings=(AnalogArrival(F(1),(A2DNotification('sense',1),)),)
    if case=='invalid_late_a2d_batch_is_atomic':crossings=(AnalogArrival(F(1),(A2DNotification('sense',1),A2DNotification('unknown',0))),)
    if case in ('observation_stop_does_not_dispatch_future_work','inclusive_horizon_drains_all_deltas'):crossings=()
    if case.startswith('binding_'):
        a+=(A2DBinding('aux','clk2','clock2',span),)
        d+=(D2ABinding('drive2','out','drive2',((0,0.0),(1,1.0)),span),)
        crossings=(AnalogArrival(F(1),(A2DNotification('aux',1),A2DNotification('sense',1))),)
        if case=='binding_reverse_order_is_preserved':a=tuple(reversed(a));d=tuple(reversed(d))
    commits=[];transfers=[];captures=[];events=[]
    class Adapter(ScriptedAnalogAdapter):
        def initialize(self,a2d,d2a):
            arrival=super().initialize(a2d,d2a)
            if case=='missing_baseline':return AnalogArrival(F(0),())
            if case=='duplicate_baseline':return AnalogArrival(F(0),arrival.notifications*2)
            if case=='nonbinary_baseline':return AnalogArrival(F(0),(A2DNotification('sense',2),))
            return arrival
        def advance(self,limit):
            if case=='unchanged_same_time':return AnalogArrival(F(0),(A2DNotification('sense',0),))
            return super().advance(limit)
        def reevaluate(self,time):
            super().reevaluate(time)
            if case=='reevaluate_time':return AnalogArrival(time+1,())
            if case in ('zero_time_feedback_is_bounded','dispatch_limit_is_distinct_from_feedback_limit'):
                self.bit=1-getattr(self,'bit',0);return AnalogArrival(time,(A2DNotification('sense',self.bit),))
            return AnalogArrival(time,())
    adapter=Adapter(crossings)
    requested=(F(1,2),F(3,2),F(5,2)) if case=='observation_stop_does_not_dispatch_future_work' else ()
    c=CosimCoordinator(module,adapter,cfg,a2d=a,d2a=d,settle_d2a_before_a2d=case=='source_first_tie_order_is_preserved',event_sink=events,on_commit=lambda v:commits.append(pack(v)),on_bridge_transfer=lambda v:transfers.append(pack(v)),requested_observation_times=iter(requested),on_requested_observation=lambda t:captures.append(dict(time=pack(t),state=pack(dict(c.session.state)))))
    failure=None
    try:result=c.run()
    except Exception as e:failure=dict(message=str(e),time=pack(getattr(e,'time',None)),iteration=pack(getattr(e,'iteration',None)),bridge_ids=list(getattr(e,'bridge_ids',())),span=asdict(e.span) if getattr(e,'span',None) else None);result=None
    # Typed records use wire encodings; no reference golden file is edited.
    expected=dict(state=pack(dict(c.session.state)),commits=commits,transfers=transfers,captures=captures,events=[{k:pack(F(**v)) if k in ('nominal_time','effective_time') else pack(v) for k,v in row.items()} for row in events],
        sync=[dict(row,time=pack(F(**row['time']))) for row in (json.loads(line) for line in c.trace_bytes().splitlines())],failed=failure is not None,error=failure)
    expected['sync']=[{k:pack(v) if k not in ('time','operation','bridge_id') else v for k,v in row.items()} for row in expected['sync']]
    program=lower_physical(module,cfg,tuple(b.target for b in a));bindings=dict(a2d=a,d2a=d,sampled_real=(),cross=(),settle_d2a_before_a2d=case=='source_first_tie_order_is_preserved')
    policy={**pack(cfg),**pack(bindings),'until_tick':format(int(cfg.until_seconds/cfg.tick_period_seconds),'x'),'required_capabilities':[]}
    scenario=tmp_path/'scenario.json';scenario.write_text(json.dumps(dict(mode=case,program=json.loads(program.payload),spans=[asdict(s) for s in program.spans],policy=policy,bindings=pack(bindings),crossings=[dict(time=pack(x.time),notifications=[[n.bridge_id,n.value] for n in x.notifications]) for x in crossings],feedback=case in ('zero_time_feedback_is_bounded','dispatch_limit_is_distinct_from_feedback_limit'),requested=[pack(t) for t in requested])))
    output=tmp_path/'native.json';root=Path(__file__).resolve().parents[2]
    run=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','coordinator','prepared_reference_scenario','--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_COORDINATOR_SCENARIO=str(scenario),AMSFORGE_NATIVE_COORDINATOR_CAPTURE=str(output)),capture_output=True,text=True,timeout=90)
    assert run.returncode==0,run.stdout+run.stderr
    actual=json.loads(output.read_bytes());(tmp_path/'reference.json').write_text(json.dumps(expected))
    assert actual==expected
