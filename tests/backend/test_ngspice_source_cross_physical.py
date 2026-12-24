# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Known smooth roots and persistent strict-side native lifecycle."""
from fractions import Fraction
import os
from pathlib import Path
import pytest
from .cdr_vco_probe import compile_probe
from .test_ngspice_source_cross import settings
from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.runtime.cross_events import CrossBinding
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision

PRECISION=NgspiceSolverPrecision(1e-9,1e-15,1e-12)


def _smooth_roots(tmp_path,direction,step):
    text="""module top(clk,phase_out); output clk,phase_out; electrical clk,phase_out; real phase;
      analog begin phase=idtmod(1e9,0.0,1.0);
      V(clk)<+0.9+(phase-0.25)*(phase-0.75); V(phase_out)<+phase;
      end endmodule"""
    _,binary=compile_probe(tmp_path,text)
    deck=tmp_path/'smooth.cir'
    deck.write_text('Smooth roots\n.model af_instance af_model\nN1 clk phase_out af_instance\n.tran 1p 950p\n.end\n')
    cs=settings(direction=direction)
    config=NgspiceCosimConfig((),(),step,120.,Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']),model_output_nodes=('clk',),cross=cs,solver_precision=PRECISION)
    adapter=NgspiceAnalogAdapter(deck,config,model_path=binary)
    try:
        adapter.configure_cross_events(tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cs))
        assert not adapter.initialize((),()).cross_notifications
        expected=[(Fraction(1,4*10**9),-1),(Fraction(3,4*10**9),1)]
        event_times=[]
        for root,sense in expected:
            if direction not in (0,sense):continue
            arrival=adapter.advance(Fraction(9,10**10))
            assert [(n.monitor_id,n.direction) for n in arrival.cross_notifications]==[('m0',sense)]
            assert abs(arrival.time-root)<=Fraction(1,10**15)
            event_times.append(arrival.time)
        final=adapter.advance(Fraction(9,10**10))
        assert final.time==Fraction(9,10**10) and not final.cross_notifications
        for t,values in adapter.sample_history:
            assert abs(values['v(phase_out)']-float(t)*1e9)<1e-9
        times=[t for t,_ in adapter.sample_history]
        assert times==sorted(times)
        import json
        from amsforge.runtime.physical_time import time_record
        result=tuple(t for t in event_times)
        (tmp_path/'roots.json').write_text(json.dumps({'max_step':time_record(step),'precision':PRECISION.options(),'roots':[time_record(t) for t in result]},indent=2)+'\n')
        return result
    finally:adapter.close()


@pytest.mark.parametrize('step',[Fraction(1,10**12),Fraction(1,2*10**12)])
def test_initial_zero_touch_and_plateau_have_one_opposite_departure(tmp_path,step):
    text='''module top(clk); output clk; electrical clk; real p;
      analog begin p=idtmod(1e9,0.0,1.0);
      V(clk)<+0.9+(p<0.1 ? 0.0 : p<0.2 ? p-0.1 : p<0.3 ? 0.3-p : p<0.4 ? 0.0 : p<0.5 ? p-0.4 : p<0.6 ? 0.6-p : p<0.7 ? 0.0 : 0.7-p);
      end endmodule'''
    _,binary=compile_probe(tmp_path,text)
    deck=tmp_path/'plateau.cir';deck.write_text('Zero plateau\n.model af_instance af_model\nN1 clk af_instance\n.tran 1p 950p\n.end\n')
    cs=settings()
    config=NgspiceCosimConfig((),(),step,120.,Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']),model_output_nodes=('clk',),cross=cs,solver_precision=PRECISION)
    adapter=NgspiceAnalogAdapter(deck,config,model_path=binary)
    try:
        adapter.configure_cross_events(tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cs))
        adapter.initialize((),())
        a=adapter.advance(Fraction(9,10**10))
        assert len(a.cross_notifications)==1 and a.cross_notifications[0].direction==-1
        assert abs(a.time-Fraction(7,10**10))<=Fraction(1,10**15)
        a=adapter.advance(Fraction(9,10**10))
        assert a.time==Fraction(9,10**10) and not a.cross_notifications
    finally:adapter.close()


@pytest.mark.parametrize('offset_fs',[-50,0,50])
def test_cross_near_forced_boundary_with_a2d_and_source_fanout(tmp_path,offset_fs):
    from amsforge.backends.ngspice.cosim_config import NgspiceA2DConfig
    from amsforge.runtime.cosim_contracts import A2DBinding
    text='''module top(clk); output clk; electrical clk; real p;
      analog begin p=idtmod(1e9,0.0,1.0); V(clk)<+0.9+0.25-p; end endmodule'''
    _,binary=compile_probe(tmp_path,text)
    deck=tmp_path/'joint.cir';deck.write_text('Joint monitors\n.model af_instance af_model\nN1 clk af_instance\n.tran 1p 950p\n.end\n')
    cs=settings(65)
    cfg=NgspiceCosimConfig((NgspiceA2DConfig('a','clk',.9,observation='model_output'),),(),Fraction(1,10**12),120.,Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']),model_output_nodes=('clk',),cross=cs,solver_precision=PRECISION)
    adapter=NgspiceAnalogAdapter(deck,cfg,model_path=binary)
    root=Fraction(1,4*10**9);boundary=root+Fraction(offset_fs,10**15)
    try:
        adapter.configure_cross_events(tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cs))
        adapter.initialize((A2DBinding('a','a','a'),),())
        a=adapter.advance(boundary)
        if offset_fs<0:
            assert a.time==boundary and not a.cross_notifications
            a=adapter.advance(root+Fraction(50,10**15))
        elif offset_fs==0 and not a.cross_notifications:
            assert a.time==boundary
            a=adapter.advance(root+Fraction(50,10**15))
        assert len(a.cross_notifications)==65
        assert len({n.observation_id for n in a.cross_notifications})==1
        assert abs(a.time-root)<=Fraction(1,10**15)
        final=adapter.advance(Fraction(9,10**10))
        assert final.time==Fraction(9,10**10) and not final.cross_notifications
    finally:adapter.close()


def test_source_cross_survives_d2a_discontinuity(tmp_path):
    from amsforge.backends.ngspice.cosim_config import NgspiceD2AChannel
    from amsforge.runtime.cosim_contracts import D2ABinding,D2AUpdate
    text='''module top(control,clk,phase_out); input control; output clk,phase_out;
      electrical control,clk,phase_out; real p;
      analog begin p=idtmod(1e9+1e8*V(control),0.0,1.0);
      V(clk)<+0.9+0.25-p; V(phase_out)<+p; end endmodule'''
    _,binary=compile_probe(tmp_path,text)
    deck=tmp_path/'feedback.cir';deck.write_text('Feedback\n.model af_instance af_model\nVctl ctl 0 dc 0 external\nN1 ctl clk phase af_instance\n.tran 1p 950p\n.end\n')
    cs=settings()
    cfg=NgspiceCosimConfig((),(NgspiceD2AChannel('drive','Vctl','voltage'),),Fraction(1,10**12),120.,Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']),model_output_nodes=('clk','phase'),cross=cs,solver_precision=PRECISION)
    adapter=NgspiceAnalogAdapter(deck,cfg,model_path=binary)
    try:
        adapter.configure_cross_events(tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cs))
        adapter.initialize((),(D2ABinding('drive','out','drive',((0,0.),(1,1.))),))
        t=Fraction(1,10**10);assert adapter.advance(t).time==t
        adapter.apply_updates(t,(D2AUpdate('drive','drive',1.),))
        assert not adapter.reevaluate(t).cross_notifications
        arrival=adapter.advance(Fraction(9,10**10))
        assert len(arrival.cross_notifications)==1
        assert abs(arrival.time-Fraction(13,55*10**9))<=Fraction(1,10**15)
        for time,values in adapter.sample_history:
            expected=float(time)*1e9 if time<=t else .1+float(time-t)*1.1e9
            assert abs(values['v(phase)']-expected)<1e-9
    finally:adapter.close()


@pytest.mark.parametrize('direction',[-1,0,1])
@pytest.mark.parametrize('step',[Fraction(1,10**12),Fraction(1,2*10**12)])
def test_smooth_source_roots_and_rearming(tmp_path,direction,step):
    _smooth_roots(tmp_path,direction,step)


def test_halving_max_step_preserves_smooth_root_budget(tmp_path):
    full=tmp_path/'full';half=tmp_path/'half';full.mkdir();half.mkdir()
    a=_smooth_roots(full,0,Fraction(1,10**12))
    b=_smooth_roots(half,0,Fraction(1,2*10**12))
    assert len(a)==len(b)==2
    assert all(abs(x-y)<=Fraction(1,10**15) for x,y in zip(a,b))
