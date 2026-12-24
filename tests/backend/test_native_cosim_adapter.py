# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Native adapter qualification compares actual callbacks with the reference adapter."""
import json
import os
from pathlib import Path
import struct
import subprocess
from fractions import Fraction as F
import pytest
from tests.backend.test_native_cosim_abi import pinned_native_environment


def test_native_adapter_matches_reference(pinned_native_environment,tmp_path):
    root=Path(__file__).resolve().parents[2]
    output=tmp_path/'native.json';env=dict(os.environ,AMSFORGE_NATIVE_ADAPTER_CAPTURE=str(output))
    result=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),
        '--locked','--offline','--test','ngspice_adapter'],env=env,text=True,capture_output=True,timeout=120)
    assert result.returncode==0,result.stdout+result.stderr
    actual=json.loads(output.read_bytes())
    from amsforge.prepared_mixed.payload import backend_from_data,unpack
    from amsforge.runtime.cosim_contracts import A2DBinding,D2ABinding,D2AUpdate
    from amsforge.backends.ngspice.supervised_adapter import SupervisedNgspiceAdapter
    from dataclasses import replace
    fixture=json.loads((root/'tests/backend/fixtures/native_cosim_adapter.json').read_bytes())
    policy=replace(backend_from_data(fixture['backend']),library_path=Path(os.environ.get('AMSFORGE_TEST_NGSPICE_LIBRARY','/opt/amsforge/tools/ngspice-storage/lib/libngspice.so')))
    deck=tmp_path/'rc.cir';deck.write_text(fixture['deck'])
    observed=[]
    def time_wire(t):return [format(t.numerator,'x'),format(t.denominator,'x')]
    class Reference(SupervisedNgspiceAdapter):
        def _on_data(self,native,vectors):
            before=self._last_time
            super()._on_data(native,vectors)
            if F.from_float(native)<before:return
            observed.append(dict(time=time_wire(self._last_time),native_hex=native.hex(),
                voltages=[[self._vector_name(k),struct.pack('>d',float(v)).hex()] for k,v in vectors.items()],sequence=format(len(observed),'x')))
    read,write=os.pipe();adapter=Reference(deck,policy,supervisor_fd=read,bounded_callbacks=True,observation_nodes=('out',))
    bindings=unpack(fixture['bindings']);a2d=tuple(A2DBinding(**b) for b in bindings['a2d']);d2a=tuple(D2ABinding(**b) for b in bindings['d2a'])
    arrivals=[]
    def collect(a):arrivals.append(dict(time=time_wire(a.time),notifications=[[n.bridge_id,n.value] for n in a.notifications]));return a.time
    try:
        collect(adapter.initialize(a2d,d2a));adapter.apply_updates(F(0),(D2AUpdate('stim','drive',1),));collect(adapter.reevaluate(F(0)))
        for limit,drive in ((F(1,10**9),0),(F(3,10**9),None)):
            for _ in range(8):
                if collect(adapter.advance(limit))==limit:break
            if drive is not None:adapter.apply_updates(limit,(D2AUpdate('stim','drive',drive),));collect(adapter.reevaluate(limit))
        expected=dict(arrivals=arrivals,observations=observed,voltage_bits=struct.pack('>d',adapter.voltage_at('out',F(3,10**9))).hex())
    finally:adapter.close();os.close(read);os.close(write)
    assert actual==expected


@pytest.mark.parametrize('case', ['smooth_both', 'smooth_rising', 'smooth_falling', 'plateau', 'model_output', 'feedback', 'fanout'])
def test_native_compiled_monitors_match_reference(pinned_native_environment, tmp_path, case):
    from .cdr_vco_probe import compile_probe
    from amsforge.prepared_mixed.payload import pack
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig, NgspiceA2DConfig, NgspiceD2AChannel
    from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
    from amsforge.backends.ngspice.supervised_adapter import SupervisedNgspiceAdapter
    from amsforge.runtime.cosim_contracts import A2DBinding,D2ABinding,D2AUpdate
    from amsforge.runtime.cross_events import CrossBinding
    from .test_ngspice_source_cross import settings
    root=Path(__file__).resolve().parents[2]
    expression=('p<0.1 ? 0.0 : p<0.2 ? p-0.1 : p<0.3 ? 0.3-p : '
                'p<0.4 ? 0.0 : p<0.5 ? p-0.4 : p<0.6 ? 0.6-p : p<0.7 ? 0.0 : 0.7-p'
                if case=='plateau' else '(p-0.25)*(p-0.75)')
    text=f'''module top(clk,phase_out); output clk,phase_out; electrical clk,phase_out; real p;
    analog begin p=idtmod(1e9,0.0,1.0); V(clk)<+0.9+({expression}); V(phase_out)<+p; end endmodule'''
    if case=='feedback':
        text=text.replace('top(clk,phase_out);','top(control,clk,phase_out); input control; electrical control;').replace('idtmod(1e9,','idtmod(1e9+1e8*V(control),')
    _,model=compile_probe(tmp_path,text)
    deck_text='Native compiled monitor\n.model af_instance af_model\nN1 clk phase_out af_instance\n.tran 1p 950p\n.end\n'
    if case=='feedback':deck_text=deck_text.replace('N1 clk phase_out','Vdrive ctl 0 dc 0 external\nN1 ctl clk phase_out')
    deck=tmp_path/'deck.cir';deck.write_text(deck_text)
    cross=() if case=='model_output' else settings(65 if case=='fanout' else 1,direction={'smooth_rising':1,'smooth_falling':-1}.get(case,0))
    a2d=(NgspiceA2DConfig('sense','clk',.9,observation='model_output'),) if case=='model_output' else ()
    cfg=NgspiceCosimConfig(a2d,(NgspiceD2AChannel('drive','Vdrive','voltage'),) if case=='feedback' else (),F(1,10**12),120.,Path(os.environ.get('AMSFORGE_NGSPICE_SHARED_LIBRARY','/opt/amsforge/tools/ngspice-storage/lib/libngspice.so')),model_output_nodes=('clk','phase_out'),cross=cross,solver_precision=NgspiceSolverPrecision(1e-9,1e-15,1e-12))
    from amsforge.prepared_mixed.payload import unpack
    fixture=unpack(json.loads((root/'tests/backend/fixtures/native_cosim_adapter.json').read_bytes())['bindings'])
    a_bindings=(A2DBinding('sense','clk','sense',fixture['a2d'][0]['span']),) if a2d else ()
    d_bindings=(D2ABinding('stim','value','drive',(),fixture['d2a'][0]['span']),) if case=='feedback' else ()
    c_bindings=tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cross)
    limits=(F(1,10**10),F(9,10**10),F(95,10**11))
    wire=lambda t:[format(t.numerator,'x'),format(t.denominator,'x')]
    bindings=dict(a2d=a_bindings,d2a=d_bindings,sampled_real=(),cross=c_bindings,settle_d2a_before_a2d=False)
    scenario=tmp_path/'scenario.json';scenario.write_text(json.dumps(dict(backend=pack(cfg),bindings=pack(bindings),deck=deck_text,feedback=case=='feedback',model_path=str(model),observation_nodes=['clk','phase_out'],limits=[wire(t) for t in limits])))
    output=tmp_path/'native.json'
    result=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','ngspice_adapter','externally_prepared_scenario','--','--ignored','--exact'],env=dict(os.environ,AMSFORGE_NATIVE_ADAPTER_SCENARIO=str(scenario),AMSFORGE_NATIVE_ADAPTER_CAPTURE=str(output)),text=True,capture_output=True,timeout=120)
    assert result.returncode==0,result.stdout+result.stderr
    actual=json.loads(output.read_bytes())
    observed=[]
    class Reference(SupervisedNgspiceAdapter):
        def _on_data(self,native,vectors):
            before=self._last_time
            super()._on_data(native,vectors)
            if self._last_time<before:return
            if F.from_float(native)<before and self._sync_limit!=self._last_time:return
            observed.append(dict(time=wire(self._last_time),native_hex=native.hex(),voltages=[[self._vector_name(k),struct.pack('>d',float(v)).hex()] for k,v in vectors.items()],sequence=format(len(observed),'x')))
    read,write=os.pipe();adapter=Reference(deck,cfg,supervisor_fd=read,model_path=model,bounded_callbacks=True,observation_nodes=('clk','phase_out'))
    adapter.configure_cross_events(c_bindings)
    def record(a):return dict(time=wire(a.time),notifications=[[n.bridge_id,n.value] for n in a.notifications],cross=[[n.monitor_id,n.direction,format(n.observation_id,'x')] for n in a.cross_notifications])
    try:
        arrivals=[record(adapter.initialize(a_bindings,d_bindings))]
        for index,limit in enumerate(limits):
            for _ in range(64):
                a=adapter.advance(limit);arrivals.append(record(a))
                if a.time==limit:break
            else:pytest.fail('reference did not reach bounded stop')
            if index==0 and case=='feedback':
                adapter.apply_updates(limit,(D2AUpdate('stim','drive',1),));arrivals.append(record(adapter.reevaluate(limit)))
        expected=dict(arrivals=arrivals,observations=observed,runtime_deck=adapter._runtime_deck_bytes.decode(),solver_readback=adapter._solver_readback_bytes.decode())
    finally:adapter.close();os.close(read);os.close(write)
    (tmp_path/'reference.json').write_text(json.dumps(expected))
    assert actual==expected
    from_wire=lambda pair:F(int(pair[0],16),int(pair[1],16))
    crossings=[(from_wire(a['time']),a) for a in actual['arrivals'] if a['cross'] or a['notifications'] and a['time']!=['0','1']]
    roots=([F(7,10**10)] if case=='plateau' else
           [F(13,55*10**9),F(38,55*10**9)] if case=='feedback' else
           [F(3,4*10**9)] if case=='smooth_rising' else
           [F(1,4*10**9)] if case=='smooth_falling' else [F(1,4*10**9),F(3,4*10**9)])
    assert len(crossings)==len(roots)
    assert all(abs(time-root)<=F(1,10**15) for (time,_),root in zip(crossings,roots))
    if case=='fanout':
        assert all(len(a['cross'])==65 and len({n[2] for n in a['cross']})==1 for _,a in crossings)
