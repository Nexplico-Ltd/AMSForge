# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from fractions import Fraction as F
import pytest
from amsforge.runtime.physical_time import CosimConfig
from tests.runtime.rust_core.physical_reference import capture_physical
from tests.runtime.rust_core.test_lower import _project,build

pytestmark=pytest.mark.rust_native

@pytest.mark.parametrize('limits',[None,{'max_records':2,'max_dispatches':1}])
def test_external_delay_nba_and_samples_match_reference(tmp_path,limits):
    m=_project(tmp_path,'module top; integer clk,q=0,out; real held; initial begin out=0; #1 out=1; #0 out<=2; #1 out=3; end always @(posedge clk) begin q<=q+1; #0; end endmodule')
    clk,q,out,held=[d.name for d in m.declarations]
    cfg=CosimConfig(F(1,3),F(2,3))
    ops=[('initialize_external',dict(symbol=clk,value=0,bridge_id='sense')),
         ('commit_sampled_real',dict(updates=((held,0.5,'sample',m.span),),time=F(0))),
         ('drain_at',dict(time=F(0))),
         ('commit_external_batch',dict(updates=((clk,1,'sense',m.span),),time=F(1,3))),
         ('drain_at',dict(time=F(1,3))),('drain_at',dict(time=F(2,3)))]
    expected=capture_physical(m,cfg,ops,engine='python',external_symbols=(clk,held))
    actual=capture_physical(m,cfg,ops,engine='rust',external_symbols=(clk,held),limits=limits)
    assert actual==expected
    assert actual['state']=={clk:1,q:1,out:3,held:0.5}

def test_cross_activation_and_owned_state_match_reference():
    from tests.ir.test_cross_ir import cross_ir
    from amsforge.ir.partition import partition_mixed_ir
    m=partition_mixed_ir(cross_ir()).event
    cfg=CosimConfig(F(1),F(3))
    ops=[('drain_at',dict(time=F(0))),('activate_cross',dict(body_id='pc',time=F(1),monitor_id='c0',observation_id=1)),('drain_at',dict(time=F(1))),('activate_cross',dict(body_id='pc',time=F(3),monitor_id='c0',observation_id=2)),('drain_at',dict(time=F(3)))]
    assert capture_physical(m,cfg,ops,engine='rust')==capture_physical(m,cfg,ops,engine='python')

def test_invalid_external_batch_preserves_state_and_span():
    m=build('module m; integer clk,q; always @(posedge clk) q=1; endmodule')
    cfg=CosimConfig(F(1),F(3))
    ops=[('initialize_external',dict(symbol='clk',value=0,bridge_id='b')),('commit_external_batch',dict(updates=(('clk',1,'b',m.span),('clk',2,'b',m.span)),time=F(1)))]
    assert capture_physical(m,cfg,ops,engine='rust',external_symbols=('clk',))==capture_physical(m,cfg,ops,engine='python',external_symbols=('clk',))

def test_callback_failure_closes_native_session():
    from amsforge.runtime.physical_session import create_physical_session
    m=build('module m; integer clk,x,y; initial x=1; always @(posedge clk) y=1; endmodule')
    def fail(commit):raise RuntimeError('sink failed')
    s=create_physical_session(m,CosimConfig(F(1),F(3)),(),event_engine='rust',on_commit=fail)
    with pytest.raises(RuntimeError,match='sink failed'):s.drain_at(F(0))
    assert s.terminal
    with pytest.raises(Exception,match='terminal'):s.drain_at(F(1))

def test_state_view_is_read_only():
    from amsforge.runtime.physical_session import create_physical_session
    m=build('module m; integer clk,x; always @(posedge clk) x=1; endmodule')
    s=create_physical_session(m,CosimConfig(F(1),F(3)),('clk',),event_engine='rust')
    with pytest.raises(TypeError):s.state['clk']=1


def test_external_callbacks_observe_the_committed_boundary():
    from amsforge.runtime.physical_session import create_physical_session
    m=build('module m; integer clk,q; always @(posedge clk) q=1; endmodule')
    seen=[]
    s=create_physical_session(m,CosimConfig(F(1),F(3)),('clk',),event_engine='rust',on_commit=lambda c:seen.append((s.current_time,c.time,s.state['clk'])))
    s.initialize_external('clk',0,bridge_id='sense')
    s.commit_external_batch((('clk',1,'sense',m.span),),time=F(1))
    assert seen==[(F(0),F(0),0),(F(1),F(1),1)]


@pytest.mark.parametrize('damage',['boolean','outside','backwards'])
def test_cross_validation_preserves_descriptor_span(damage):
    from dataclasses import replace
    from amsforge.frontend.source import SourceSpan,SourcePosition
    from tests.ir.test_cross_ir import cross_ir
    from amsforge.ir.partition import partition_mixed_ir
    module=partition_mixed_ir(cross_ir()).event
    where=SourceSpan('cross.vams',SourcePosition(3,1,4),SourcePosition(5,1,6))
    module=replace(module,cross_events=(replace(module.cross_events[0],span=where),))
    time=F(4) if damage=='outside' else F(1)
    operations=[]
    if damage=='backwards':operations.append(('drain_at',dict(time=F(2))))
    operations.append(('activate_cross',dict(body_id='pc',time=time,monitor_id='c0',observation_id=True if damage=='boolean' else 1)))
    expected=capture_physical(module,CosimConfig(F(1),F(3)),operations,engine='python')
    actual=capture_physical(module,CosimConfig(F(1),F(3)),operations,engine='rust')
    assert expected['error'][2]==where
    assert actual==expected


def test_schema_112_retains_edge_notifications_while_process_is_delayed(tmp_path):
    from tests.cross_helpers import SOURCE,cross_project
    from amsforge.project import load_project
    from amsforge.project_commands import compile_project
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.ir.partition import partition_mixed_ir
    source=SOURCE.replace('analog begin','integer a=0,n=0; initial begin #1 a=1; #1 a=0; #1 a=1; end always @(posedge a) begin n=n+1; #5; end analog begin')
    project,config,_=cross_project(tmp_path,source=source)
    module=partition_mixed_ir(compile_project(load_project(project),parse_bridge_config(config.read_text(),str(config)))).event
    operations=[('drain_at',dict(time=F(t))) for t in (0,1,2,3,6,11,12)]
    expected=capture_physical(module,CosimConfig(F(1),F(12)),operations,engine='python')
    assert 2 in expected['state'].values()
    assert capture_physical(module,CosimConfig(F(1),F(12)),operations,engine='rust')==expected


def test_large_exact_time_frames_split_without_exceeding_payload_limit():
    module=build('module m; integer clk,x,y; initial begin #1 begin '+'x=1; '*200+'end end always @(posedge clk) y=1; endmodule')
    boundary=F(1,10**2000+1)
    config=CosimConfig(boundary,boundary)
    operations=[('drain_at',dict(time=F(0))),('drain_at',dict(time=boundary))]
    expected=capture_physical(module,config,operations,engine='python')
    assert expected['error'] is None
    assert capture_physical(module,config,operations,engine='rust')==expected
